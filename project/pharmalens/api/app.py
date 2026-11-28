"""Application factory and lifespan."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from ..config import Settings, get_settings
from .. import observability
from ..events import EventBus
from ..graph.build import build_graph
from ..graph.nodes import Runtime
from ..graph.runner import GraphRunner
from ..kb.loader import KnowledgeBase, build_kb, read_base
from ..knowledge import review as kb_review
from ..knowledge.reload import KbWatcher
from ..knowledge.sources import DatabaseCache, SourceClient
from ..knowledge.verify import VerificationService
from ..monitoring.engine import run_forever as run_monitoring
from ..observability import RequestLogMiddleware, configure_logging
from ..notify import Notifier, get_email_sender, get_push_sender
from ..store import repo
from ..store.db import Database
from ..store.locks import RunLocks, SetupLock
from ..store.seed import seed
from .routers import (admin, auth, consent, erx, knowledge, me, monitoring, organisations, prescriptions, records,
                      scanner, scanning)

log = logging.getLogger("pharmalens")


async def _recover_runs(app: FastAPI, min_age_seconds: int) -> None:
    """Continue runs that were mid-step when a worker stopped. A run another worker is still executing holds its
    lock, so it is skipped; one whose worker died has lost the lock and is picked up here."""
    for row in await repo.list_unfinished(app.state.db, min_age_seconds):
        if await app.state.runner.continue_interrupted(row["prescription_id"]):
            log.info("continuing interrupted run %s", row["prescription_id"])


async def _recovery_loop(app: FastAPI) -> None:
    while True:
        await asyncio.sleep(30)
        try:
            await _recover_runs(app, 60)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("run recovery failed")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        problems = settings.startup_problems()
        if problems:
            raise RuntimeError(f"Refusing to start in {settings.pharmalens_env}:\n - " + "\n - ".join(problems))
        configure_logging(settings)
        base = read_base(settings.data_dir)
        build_kb(base)  # fails fast on inconsistent reference data
        db = Database(settings.database_url, settings.db_pool_max)
        await db.open()
        applied = await db.migrate()  # under its own lock: workers starting together apply each migration once
        if applied:
            log.info("applied migrations %s", ", ".join(applied))
        notifier = Notifier(get_email_sender(settings), get_push_sender(settings))

        checkpointer = AsyncPostgresSaver(db.pool)  # type: ignore[arg-type]
        runtime: Runtime | None = None

        def use_kb(kb: KnowledgeBase) -> None:
            app.state.kb = kb
            if runtime is not None:
                runtime.kb = kb

        # The curated files plus the approved entries, rebuilt whenever an administrator changes them.
        watcher = KbWatcher(settings.database_url, db, base, use_kb, settings.kb_poll_seconds)
        await watcher.start()
        async with SetupLock(settings.database_url):  # seed and checkpointer tables: one worker at a time
            await seed(db, app.state.kb, settings)
            await checkpointer.setup()
        runtime = Runtime(db=db, kb=app.state.kb, settings=settings, notifier=notifier)
        bus = EventBus(settings.database_url, db)
        await bus.start()
        locks = RunLocks(settings.database_url)
        runner = GraphRunner(build_graph(runtime, checkpointer), runtime, bus, locks)

        app.state.settings, app.state.db, app.state.runner = settings, db, runner
        app.state.notifier, app.state.bus, app.state.knowledge = notifier, bus, watcher
        verification = VerificationService(db, settings, SourceClient(settings, DatabaseCache(db)), watcher)
        app.state.verification = verification
        app.state.ready = True

        await _recover_runs(app, 10)
        background = [asyncio.create_task(_recovery_loop(app))]
        if settings.monitor_interval_minutes > 0:
            background.append(asyncio.create_task(run_monitoring(db, settings, notifier)))
        if settings.kb_job_interval_minutes > 0:
            background.append(asyncio.create_task(kb_review.run_forever(db, settings, notifier, verification)))
        log.info("PharmaLens ready: knowledge base %s, extractor %s, environment %s", app.state.kb.version,
                 settings.extractor_provider, settings.environment)
        try:
            yield
        finally:
            app.state.ready = False
            for task in background:  # stop before the database closes
                task.cancel()
            await asyncio.gather(*background, return_exceptions=True)
            await runner.shutdown()
            await verification.close()
            await watcher.stop()
            await bus.stop()
            await locks.close()
            await notifier.drain()
            await db.close()

    app = FastAPI(
        title="PharmaLens API",
        description="Pharmacist-in-the-loop prescription safety assistant. Prototype; synthetic data only.",
        version="0.7.0",
        lifespan=lifespan,
    )
    app.state.ready = False
    app.add_middleware(RequestLogMiddleware)
    for module in (auth, prescriptions, consent, organisations, admin, monitoring, me, records, scanning, scanner, erx,
                   knowledge):
        app.include_router(module.router)
    app.include_router(observability.router)

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, object]:
        """Liveness: the process answers and the database does. See /readyz for readiness."""
        if not app.state.ready:
            return {"status": "starting"}
        await app.state.db.fetch_one("SELECT 1 AS ok")
        return {"status": "ok", "kb_version": app.state.kb.version}

    return app
