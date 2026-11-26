"""Runs graph threads in the background and publishes their progress.

One thread per prescription (thread_id = prescription_id). Progress goes to an
in-process queue per subscriber, which is why the API must run as a single
worker; clients also poll the prescription status as a fallback.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Any

from langgraph.types import Command

from ..contracts.audit import AuditEvent
from ..store import repo
from .nodes import Runtime

log = logging.getLogger("pharmalens.runner")


class GraphRunner:
    def __init__(self, graph: Any, rt: Runtime) -> None:
        self._graph = graph
        self._rt = rt
        self._tasks: dict[str, asyncio.Task] = {}
        self._subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)

    # --- pub/sub ----------------------------------------------------------------
    def subscribe(self, prescription_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers[prescription_id].add(queue)
        return queue

    def unsubscribe(self, prescription_id: str, queue: asyncio.Queue) -> None:
        self._subscribers[prescription_id].discard(queue)
        if not self._subscribers[prescription_id]:
            self._subscribers.pop(prescription_id, None)

    def _publish(self, prescription_id: str, event: dict[str, Any]) -> None:
        for queue in list(self._subscribers.get(prescription_id, ())):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass  # a slow client falls back to polling

    # --- running ----------------------------------------------------------------
    def start(self, prescription_id: str, initial_state: dict[str, Any]) -> None:
        self._spawn(prescription_id, initial_state)

    def resume(self, prescription_id: str, value: dict[str, Any]) -> None:
        self._spawn(prescription_id, Command(resume=value))

    def continue_interrupted(self, prescription_id: str) -> None:
        """Pick a run back up from its last checkpoint after an API restart."""
        self._spawn(prescription_id, None)

    def is_running(self, prescription_id: str) -> bool:
        task = self._tasks.get(prescription_id)
        return task is not None and not task.done()

    def _spawn(self, prescription_id: str, graph_input: Any) -> None:
        previous = self._tasks.get(prescription_id)
        task = asyncio.create_task(self._run(prescription_id, graph_input, previous))
        self._tasks[prescription_id] = task

    async def _run(self, prescription_id: str, graph_input: Any, previous: asyncio.Task | None) -> None:
        # A resume can arrive a moment before the earlier segment has reached its pause.
        if previous is not None and not previous.done():
            await asyncio.wait([previous])
        config = {"configurable": {"thread_id": prescription_id}}
        try:
            async for mode, chunk in self._graph.astream(graph_input, config, stream_mode=["updates", "custom"]):
                if mode == "custom":
                    self._publish(prescription_id, chunk)
                elif "__interrupt__" in chunk:
                    kind = chunk["__interrupt__"][0].value.get("kind")
                    self._publish(prescription_id, {"type": "waiting", "for": kind})
                else:
                    for node in chunk:
                        self._publish(prescription_id, {"type": "node", "node": node})
            self._publish(prescription_id, {"type": "idle"})
        except Exception as exc:  # the run must never die silently
            log.exception("run failed for %s", prescription_id)
            message = f"{type(exc).__name__}: {exc}"
            try:
                await repo.update_prescription(self._rt.db, prescription_id, status="failed", error=message[:500])
                await repo.audit(
                    self._rt.db,
                    AuditEvent(actor_id="system", actor_role="system", action="run.failed",
                               prescription_id=prescription_id, note=message[:500],
                               kb_version=self._rt.kb.version),
                )
            except Exception:
                log.exception("could not record the failure for %s", prescription_id)
            self._publish(prescription_id, {"type": "failed", "error": message[:200]})

    async def wait(self, prescription_id: str) -> None:
        """Wait until the current segment pauses or finishes (used by tests and the eval)."""
        task = self._tasks.get(prescription_id)
        if task is not None:
            await asyncio.wait([task])

    async def shutdown(self) -> None:
        for task in self._tasks.values():
            task.cancel()
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)
