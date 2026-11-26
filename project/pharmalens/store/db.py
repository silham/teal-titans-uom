"""Connection pool and schema management."""

from __future__ import annotations

from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "db" / "schema.sql"


class Database:
    def __init__(self, url: str) -> None:
        self.url = url
        # autocommit + dict rows + prepare_threshold=0 are what LangGraph's Postgres
        # checkpointer needs; the same pool serves it and our repositories.
        self.pool = AsyncConnectionPool(
            url,
            open=False,
            min_size=1,
            max_size=10,
            kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0},
        )

    async def open(self) -> None:
        await self.pool.open(wait=True, timeout=30)

    async def close(self) -> None:
        await self.pool.close()

    async def apply_schema(self) -> None:
        """Apply db/schema.sql. Idempotent; uses its own connection for the multi-statement script."""
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        async with await psycopg.AsyncConnection.connect(self.url, autocommit=True) as conn:
            await conn.execute(sql)  # type: ignore[arg-type]

    async def fetch_all(self, query: str, params: tuple | dict = ()) -> list[dict]:
        async with self.pool.connection() as conn:
            cursor = await conn.execute(query, params)  # type: ignore[arg-type]
            return list(await cursor.fetchall())

    async def fetch_one(self, query: str, params: tuple | dict = ()) -> dict | None:
        async with self.pool.connection() as conn:
            cursor = await conn.execute(query, params)  # type: ignore[arg-type]
            return await cursor.fetchone()

    async def execute(self, query: str, params: tuple | dict = ()) -> None:
        async with self.pool.connection() as conn:
            await conn.execute(query, params)  # type: ignore[arg-type]
