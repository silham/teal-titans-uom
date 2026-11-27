"""Connection pool and schema migrations."""

from __future__ import annotations

import re
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "db" / "migrations"
_MIGRATION_NAME = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")
_LOCK_KEY = 4_215_731  # any constant; serialises migrations between processes


def migration_files() -> list[tuple[str, Path]]:
    found = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        match = _MIGRATION_NAME.match(path.name)
        if not match:
            raise RuntimeError(f"migration file name not understood: {path.name}")
        found.append((match.group(1), path))
    versions = [v for v, _ in found]
    if len(set(versions)) != len(versions):
        raise RuntimeError("two migrations share a number")
    return found


class Database:
    def __init__(self, url: str, pool_max: int = 10) -> None:
        self.url = url
        # autocommit + dict rows + prepare_threshold=0 are what LangGraph's Postgres
        # checkpointer needs; the same pool serves it and our repositories.
        self.pool = AsyncConnectionPool(
            url,
            open=False,
            min_size=1,
            max_size=pool_max,
            kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0},
        )

    async def open(self) -> None:
        await self.pool.open(wait=True, timeout=30)

    async def close(self) -> None:
        await self.pool.close()

    async def migrate(self) -> list[str]:
        """Apply every migration not yet recorded, each in its own transaction. Returns the versions applied."""
        applied_now: list[str] = []
        async with await psycopg.AsyncConnection.connect(self.url, autocommit=True) as conn:
            await conn.execute("SELECT pg_advisory_lock(%s)", (_LOCK_KEY,))
            try:
                await conn.execute(
                    """CREATE TABLE IF NOT EXISTS schema_migrations (
                           version     TEXT PRIMARY KEY,
                           name        TEXT NOT NULL,
                           applied_at  TIMESTAMPTZ NOT NULL DEFAULT now())"""
                )
                cursor = await conn.execute("SELECT version FROM schema_migrations")
                done = {row[0] for row in await cursor.fetchall()}
                for version, path in migration_files():
                    if version in done:
                        continue
                    async with conn.transaction():
                        await conn.execute(path.read_text(encoding="utf-8"))  # type: ignore[arg-type]
                        await conn.execute(
                            "INSERT INTO schema_migrations (version, name) VALUES (%s, %s)", (version, path.name)
                        )
                    applied_now.append(version)
            finally:
                await conn.execute("SELECT pg_advisory_unlock(%s)", (_LOCK_KEY,))
        return applied_now

    async def pending_migrations(self) -> list[str]:
        """Versions on disk that the database has not recorded (empty when it is current)."""
        try:
            rows = await self.fetch_all("SELECT version FROM schema_migrations")
        except psycopg.errors.UndefinedTable:
            rows = []
        done = {row["version"] for row in rows}
        return [version for version, _ in migration_files() if version not in done]

    async def fetch_all(self, query: str, params: tuple | dict = ()) -> list[dict]:
        async with self.pool.connection() as conn:
            cursor = await conn.execute(query, params)  # type: ignore[arg-type]
            return list(await cursor.fetchall())

    async def fetch_one(self, query: str, params: tuple | dict = ()) -> dict | None:
        async with self.pool.connection() as conn:
            cursor = await conn.execute(query, params)  # type: ignore[arg-type]
            return await cursor.fetchone()

    async def execute(self, query: str, params: tuple | dict = ()) -> int:
        async with self.pool.connection() as conn:
            cursor = await conn.execute(query, params)  # type: ignore[arg-type]
            return cursor.rowcount
