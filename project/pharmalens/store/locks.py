"""Cross-worker locks and the setup lock.

Each worker holds ONE dedicated connection (outside the pool) for Postgres advisory locks, so a run that waits
on the prescription reader costs no pooled connection. Locks are session-level: they vanish when the worker's
connection drops, so a crashed worker never leaves a prescription claimed. They are taken with `try` and never
block. The key is a pair of integers: a namespace for the kind of lock, then a hash of the name.
"""

from __future__ import annotations

import asyncio
import logging

import psycopg

log = logging.getLogger("pharmalens.locks")

NS_RUN = 8_101      # one live run (or decision) per prescription
NS_SETUP = 8_102    # seed and checkpointer setup at start-up
# Migrations (4_215_731) and monitoring (5_310_442) use their own single-integer keys.


class RunLocks:
    def __init__(self, url: str) -> None:
        self._url = url
        self._conn: psycopg.AsyncConnection | None = None
        self._guard = asyncio.Lock()   # one statement at a time on the connection
        self._held: set[str] = set()   # session locks are re-entrant: this keeps same-worker duplicates out

    async def _connection(self) -> psycopg.AsyncConnection:
        if self._conn is None or self._conn.closed:
            if self._conn is not None:
                # The old session's locks are gone with it; runs in progress here keep going unprotected
                # until they finish, and new claims are made on the new connection.
                log.warning("lock connection was lost; reconnecting")
            self._conn = await psycopg.AsyncConnection.connect(self._url, autocommit=True)
        return self._conn

    async def try_lock(self, name: str) -> bool:
        async with self._guard:  # the check and the claim are one step: session locks are re-entrant
            if name in self._held:
                return False
            try:
                conn = await self._connection()
                cursor = await conn.execute("SELECT pg_try_advisory_lock(%s, hashtext(%s)) AS ok", (NS_RUN, name))
                got = bool((await cursor.fetchone())[0])
            except psycopg.Error:
                self._conn = None
                raise
            if got:
                self._held.add(name)
            return got

    async def acquire(self, name: str, wait: float = 3.0, step: float = 0.05) -> bool:
        """Try for up to `wait` seconds: a resume can arrive just before the segment before it has let go."""
        deadline = asyncio.get_running_loop().time() + wait
        while True:
            if await self.try_lock(name):
                return True
            if asyncio.get_running_loop().time() >= deadline:
                return False
            await asyncio.sleep(step)

    async def unlock(self, name: str) -> None:
        async with self._guard:
            if name not in self._held:
                return
            self._held.discard(name)
            try:
                conn = await self._connection()
                await conn.execute("SELECT pg_advisory_unlock(%s, hashtext(%s))", (NS_RUN, name))
            except psycopg.Error:
                self._conn = None  # the session's locks went with it

    async def close(self) -> None:
        if self._conn is not None and not self._conn.closed:
            await self._conn.close()


class SetupLock:
    """Waits until it holds the lock; for work that must not run in two workers at once (seed, checkpointer
    setup). A separate short-lived connection, so it cannot deadlock with the migration lock.

    It polls with `try` instead of blocking in `pg_advisory_lock`: the checkpointer's setup runs
    `CREATE INDEX CONCURRENTLY`, which waits for every other running statement to finish, so a worker sitting
    in a blocking lock call would deadlock with the worker holding the lock (seen on a fresh database)."""

    def __init__(self, url: str, poll_seconds: float = 0.2, timeout_seconds: float = 300.0) -> None:
        self._url, self._poll, self._timeout = url, poll_seconds, timeout_seconds
        self._conn: psycopg.AsyncConnection | None = None

    async def __aenter__(self) -> "SetupLock":
        self._conn = await psycopg.AsyncConnection.connect(self._url, autocommit=True)
        deadline = asyncio.get_running_loop().time() + self._timeout
        while True:
            cursor = await self._conn.execute("SELECT pg_try_advisory_lock(%s, 1)", (NS_SETUP,))
            if (await cursor.fetchone())[0]:
                return self
            if asyncio.get_running_loop().time() >= deadline:
                await self._conn.close()
                raise TimeoutError("another worker has held the start-up lock for over five minutes")
            await asyncio.sleep(self._poll)

    async def __aexit__(self, *exc) -> None:
        assert self._conn is not None
        try:
            await self._conn.execute("SELECT pg_advisory_unlock(%s, 1)", (NS_SETUP,))
        finally:
            await self._conn.close()
