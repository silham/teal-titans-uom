"""Failed sign-ins, counted in the database so every worker sees the same numbers."""

from __future__ import annotations

from .. import security
from .db import Database

WINDOW_MINUTES = 15


class LoginLimiter:
    """Failed sign-ins per key within a window. Keys are stored only as keyed hashes, so the table holds no
    email address or IP address."""

    def __init__(self, db: Database, secret: str) -> None:
        self._db, self._secret = db, secret

    def _hash(self, key: str) -> str:
        return security.keyed_hash(self._secret, "login:" + key)

    async def count(self, key: str) -> int:
        row = await self._db.fetch_one(
            "SELECT count(*) AS n FROM login_failures WHERE key_hash = %s AND at > now() - make_interval(mins => %s)",
            (self._hash(key), WINDOW_MINUTES))
        return row["n"] if row else 0

    async def blocked(self, key: str, limit: int) -> bool:
        return await self.count(key) >= limit

    async def fail(self, *keys: str) -> None:
        for key in keys:
            await self._db.execute("INSERT INTO login_failures (key_hash) VALUES (%s)", (self._hash(key),))
        # Old rows are no use to anyone; trim a little on each failure instead of running a job.
        await self._db.execute(
            "DELETE FROM login_failures WHERE id IN (SELECT id FROM login_failures "
            "WHERE at < now() - make_interval(mins => %s) LIMIT 200)", (WINDOW_MINUTES * 2,))

    async def clear(self, key: str) -> None:
        await self._db.execute("DELETE FROM login_failures WHERE key_hash = %s", (self._hash(key),))
