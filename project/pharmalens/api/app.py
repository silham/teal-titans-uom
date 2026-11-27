"""Application factory and lifespan."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from ..config import Settings, get_settings
from ..graph.build import build_graph
from ..graph.nodes import Runtime
from ..graph.runner import GraphRunner
from ..kb.loader import load_kb
from ..monitoring.engine import run_forever as run_monitoring
from ..notify import Notifier, get_email_sender, get_push_sender
from ..store import repo
from ..store.db import Database
from ..store.seed import seed
from .routers import admin, auth, consent, erx, me, monitoring, organisations, prescriptions, records, scanner, scanning

log = logging.getLogger("pharmalens")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        kb = load_kb(settings.data_dir)  # fails fast on inconsistent reference data
        db = Database(settings.database_url)
        await db.open()
        applied = await db.migrate()
        if applied:
            log.info("applied migrations %s", ", ".join(applied))
        await seed(db, kb, settings)
        notifier = Notifier(get_email_sender(settings), get_push_sender(settings))

        checkpointer = AsyncPostgresSaver(db.pool)  # type: ignore[arg-type]
        await checkpointer.setup()
        runtime = Runtime(db=db, kb=kb, settings=settings, notifier=notifier)
        runner = GraphRunner(build_graph(runtime, checkpointer), runtime)

        app.state.settings, app.state.kb, app.state.db, app.state.runner = settings, kb, db, runner
        app.state.notifier = notifier
        app.state.ready = True

        # Runs that were mid-step when the API stopped continue from their last checkpoint.
        for row in await repo.list_unfinished(db):
            log.info("continuing interrupted run %s", row["prescription_id"])
            runner.continue_interrupted(row["prescription_id"])
        monitor = asyncio.create_task(run_monitoring(db, settings, notifier)) \
            if settings.monitor_interval_minutes > 0 else None
        log.info("PharmaLens ready: knowledge base %s, extractor %s", kb.version, settings.extractor_provider)
        try:
            yield
        finally:
            app.state.ready = False
            if monitor is not None:  # stop before the database closes
                monitor.cancel()
                try:
                    await monitor
                except asyncio.CancelledError:
                    pass
            await runner.shutdown()
            await notifier.drain()
            await db.close()

    app = FastAPI(
        title="PharmaLens API",
        description="Pharmacist-in-the-loop prescription safety assistant. Prototype; synthetic data only.",
        version="0.5.0",
        lifespan=lifespan,
    )
    app.state.ready = False
    for module in (auth, prescriptions, consent, organisations, admin, monitoring, me, records, scanning, scanner, erx):
        app.include_router(module.router)

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, object]:
        if not app.state.ready:
            return {"status": "starting"}
        await app.state.db.fetch_one("SELECT 1 AS ok")
        return {"status": "ok", "kb_version": app.state.kb.version}

    return app
