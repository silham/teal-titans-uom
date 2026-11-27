"""Run progress across workers, over Postgres LISTEN/NOTIFY.

Every event is sent with NOTIFY and delivered to subscribers by each worker's single LISTEN connection, the
sending worker included, so a subscriber hears each event once whichever worker made it. A notification
carries only the prescription id and a small event (a node name, "waiting", "idle", "failed" with a short
message); one that would be too large is replaced by a "changed" hint. Delivery is best effort: if the
listener reconnects, subscribers get a "changed" hint, and clients poll as well.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from typing import Any

import psycopg

log = logging.getLogger("pharmalens.events")

CHANNEL = "pl_run"
MAX_PAYLOAD = 6000  # Postgres allows just under 8000 bytes


class EventBus:
    def __init__(self, url: str, db) -> None:
        self._url, self._db = url, db
        self._subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._outbox: asyncio.Queue[tuple[str, dict[str, Any]]] = asyncio.Queue()
        self._tasks: list[asyncio.Task] = []
        self.listening = asyncio.Event()

    async def start(self) -> None:
        self._tasks = [asyncio.create_task(self._listen()), asyncio.create_task(self._send())]
        await asyncio.wait_for(self.listening.wait(), timeout=15)

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    # --- subscribers ---------------------------------------------------------------
    def subscribe(self, prescription_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers[prescription_id].add(queue)
        return queue

    def unsubscribe(self, prescription_id: str, queue: asyncio.Queue) -> None:
        self._subscribers[prescription_id].discard(queue)
        if not self._subscribers[prescription_id]:
            self._subscribers.pop(prescription_id, None)

    def _deliver(self, prescription_id: str, event: dict[str, Any]) -> None:
        for queue in list(self._subscribers.get(prescription_id, ())):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass  # a slow client falls back to polling

    # --- publishing ----------------------------------------------------------------
    def publish(self, prescription_id: str, event: dict[str, Any]) -> None:
        self._outbox.put_nowait((prescription_id, event))  # in order, from one sender task

    async def _send(self) -> None:
        while True:
            prescription_id, event = await self._outbox.get()
            payload = json.dumps({"p": prescription_id, "e": event}, separators=(",", ":"))
            if len(payload.encode()) > MAX_PAYLOAD:
                payload = json.dumps({"p": prescription_id, "e": {"type": "changed"}}, separators=(",", ":"))
            try:
                await self._db.execute("SELECT pg_notify(%s, %s)", (CHANNEL, payload))
            except Exception:  # a lost progress event is never fatal: clients poll
                log.warning("could not publish a progress event", exc_info=True)

    # --- listening -----------------------------------------------------------------
    async def _listen(self) -> None:
        delay, first = 1.0, True
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(self._url, autocommit=True) as conn:
                    await conn.execute(f"LISTEN {CHANNEL}")
                    self.listening.set()
                    delay = 1.0
                    if not first:  # events may have been missed while disconnected
                        for prescription_id in list(self._subscribers):
                            self._deliver(prescription_id, {"type": "changed"})
                    first = False
                    async for note in conn.notifies():
                        try:
                            message = json.loads(note.payload)
                            self._deliver(message["p"], message["e"])
                        except (ValueError, KeyError, TypeError):
                            log.warning("ignored a malformed progress event")
            except asyncio.CancelledError:
                raise
            except Exception:
                self.listening.clear()
                log.warning("progress listener lost its connection; retrying in %.0fs", delay, exc_info=True)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)
