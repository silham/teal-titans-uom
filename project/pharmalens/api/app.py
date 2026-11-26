"""Application factory and lifespan."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from ..config import Settings, get_settings
from ..graph.build import build_graph
from ..graph.nodes import Runtime
from ..graph.runner import GraphRunner
from ..kb.loader import load_kb
from ..store import repo
from ..store.db import Database
from ..store.seed import seed
from .routes import router

log = logging.getLogger("pharmalens")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        kb = load_kb(settings.data_dir)  # fails fast on inconsistent reference data
        db = Database(settings.database_url)
        await db.open()
        await db.apply_schema()
        await seed(db, kb, settings)

        checkpointer = AsyncPostgresSaver(db.pool)  # type: ignore[arg-type]
        await checkpointer.setup()
        runtime = Runtime(db=db, kb=kb, settings=settings)
        runner = GraphRunner(build_graph(runtime, checkpointer), runtime)

        app.state.settings, app.state.kb, app.state.db, app.state.runner = settings, kb, db, runner
        app.state.ready = True

        # Runs that were mid-step when the API stopped continue from their last checkpoint.
        for row in await repo.list_unfinished(db):
            log.info("continuing interrupted run %s", row["prescription_id"])
            runner.continue_interrupted(row["prescription_id"])
        log.info("PharmaLens ready: knowledge base %s, extractor %s", kb.version, settings.extractor_provider)
        try:
            yield
        finally:
            app.state.ready = False
            await runner.shutdown()
            await db.close()

    app = FastAPI(
        title="PharmaLens API",
        description="Pharmacist-in-the-loop prescription safety assistant. Prototype; synthetic data only.",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.ready = False
    app.include_router(router)

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, object]:
        if not app.state.ready:
            return {"status": "starting"}
        await app.state.db.fetch_one("SELECT 1 AS ok")
        return {"status": "ok", "kb_version": app.state.kb.version}

    return app
