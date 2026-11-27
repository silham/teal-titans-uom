"""Runs graph threads in the background and publishes their progress.

One thread per prescription (thread_id = prescription_id). With several API workers, a thread may be started
or resumed by any of them, so each run holds a cross-worker lock on its prescription (`store.locks`) for as
long as it runs: callers claim it first, check the prescription's state under the claim, then hand it to the
run, which releases it when the segment ends. Progress is published over Postgres LISTEN/NOTIFY
(`pharmalens.events`); clients also poll the prescription status as a fallback.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from langgraph.types import Command

from ..contracts.audit import AuditEvent
from ..events import EventBus
from ..store import repo
from ..store.locks import RunLocks
from .nodes import Runtime

log = logging.getLogger("pharmalens.runner")


class GraphRunner:
    def __init__(self, graph: Any, rt: Runtime, bus: EventBus, locks: RunLocks) -> None:
        self._graph = graph
        self._rt = rt
        self._bus = bus
        self._locks = locks
        self._tasks: dict[str, asyncio.Task] = {}

    # --- progress ---------------------------------------------------------------
    def subscribe(self, prescription_id: str) -> asyncio.Queue:
        return self._bus.subscribe(prescription_id)

    def unsubscribe(self, prescription_id: str, queue: asyncio.Queue) -> None:
        self._bus.unsubscribe(prescription_id, queue)

    def _publish(self, prescription_id: str, event: dict[str, Any]) -> None:
        self._bus.publish(prescription_id, event)

    # --- claims -----------------------------------------------------------------
    async def claim(self, prescription_id: str, wait: float = 3.0) -> bool:
        """Take the right to run or resume this prescription, on any worker. The caller must then either hand
        it to `start`/`resume` (claimed=True) or `release` it."""
        return await self._locks.acquire(prescription_id, wait=wait)

    async def release(self, prescription_id: str) -> None:
        await self._locks.unlock(prescription_id)

    # --- running ----------------------------------------------------------------
    async def start(self, prescription_id: str, initial_state: dict[str, Any]) -> None:
        if not await self.claim(prescription_id):
            raise RuntimeError(f"{prescription_id} is already running")
        self._spawn(prescription_id, initial_state)

    def resume(self, prescription_id: str, value: dict[str, Any]) -> None:
        """Resume a pause. The caller holds the claim; the run releases it."""
        self._spawn(prescription_id, Command(resume=value))

    async def continue_interrupted(self, prescription_id: str) -> bool:
        """Pick a run back up from its last checkpoint after a restart, unless another worker is running it."""
        if not await self._locks.try_lock(prescription_id):
            return False
        self._spawn(prescription_id, None)
        return True

    def _spawn(self, prescription_id: str, graph_input: Any) -> None:
        self._tasks[prescription_id] = asyncio.create_task(self._run(prescription_id, graph_input))

    async def _run(self, prescription_id: str, graph_input: Any) -> None:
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
        finally:
            await self._locks.unlock(prescription_id)

    async def wait(self, prescription_id: str) -> None:
        """Wait until this worker's current segment pauses or finishes (used by tests, the eval and the
        decision endpoint, which started the segment itself)."""
        task = self._tasks.get(prescription_id)
        if task is not None:
            await asyncio.wait([task])

    async def shutdown(self) -> None:
        for task in self._tasks.values():
            task.cancel()
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)
