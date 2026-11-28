"""Keeping every worker's knowledge base current.

An approved change writes its overlay row, bumps `kb_revision` and notifies channel `pl_kb` in one transaction.
Each worker listens, rebuilds from the curated files plus the overlay and swaps the result in. Notifications can
be missed (a dropped connection), so the revision is also polled."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Callable

import psycopg

from ..kb.loader import BaseRows, KnowledgeBase, OverlayEntry, build_tolerant
from ..store import knowledge as store
from ..store import repo
from ..store.db import Database

log = logging.getLogger("pharmalens.kb")


@dataclass(frozen=True)
class Snapshot:
    kb: KnowledgeBase
    entries: list[OverlayEntry]  # the overlay entries in `kb`
    revision: int


class KbWatcher:
    def __init__(self, url: str, db: Database, base: BaseRows, on_change: Callable[[KnowledgeBase], None],
                 poll_seconds: float = 60) -> None:
        self._url, self._db, self.base = url, db, base
        self._on_change, self._poll_seconds = on_change, poll_seconds
        self._lock = asyncio.Lock()
        self._wake = asyncio.Event()
        self._tasks: list[asyncio.Task] = []
        self.listening = asyncio.Event()
        self.snapshot: Snapshot

    async def start(self) -> None:
        """Listen first, then load, so a change made while loading is not missed."""
        self._tasks = [asyncio.create_task(self._listen())]
        await asyncio.wait_for(self.listening.wait(), timeout=15)
        await self.refresh(force=True)
        self._tasks.append(asyncio.create_task(self._follow()))

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def refresh(self, *, force: bool = False) -> bool:
        """Rebuild if the overlay has moved on. True if the knowledge base was replaced."""
        async with self._lock:
            number = await store.revision(self._db)  # read before the entries: a later change reloads again
            if not force and number == self.snapshot.revision:
                return False
            overlay = await store.live_entries(self._db)
            kb, used, left_out = await asyncio.to_thread(build_tolerant, self.base, overlay)
            new = await store.replace_problems(self._db, [(e.entry_id, why) for e, why in left_out])
            for entry, why in left_out:
                if entry.entry_id in new:
                    log.error("knowledge base entry %s (%s %s) was left out: %s", entry.entry_id, entry.kind,
                              entry.key, why)
            await repo.sync_drugs(self._db, kb)
            self.snapshot = Snapshot(kb, used, number)
            self._on_change(kb)
            if not force:
                log.info("knowledge base reloaded: version %s (revision %s)", kb.version, number)
            return True

    async def _follow(self) -> None:
        while True:
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=self._poll_seconds)
            except TimeoutError:
                pass
            self._wake.clear()
            try:
                await self.refresh()
            except asyncio.CancelledError:
                raise
            except Exception:  # the previous knowledge base stays in use; the next poll tries again
                log.exception("could not reload the knowledge base")

    async def _listen(self) -> None:
        delay = 1.0
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(self._url, autocommit=True) as conn:
                    await conn.execute(f"LISTEN {store.CHANNEL}")
                    self.listening.set()
                    self._wake.set()  # anything sent while disconnected
                    delay = 1.0
                    async for _ in conn.notifies():
                        self._wake.set()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.warning("knowledge base listener lost its connection; retrying in %.0fs", delay, exc_info=True)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)
