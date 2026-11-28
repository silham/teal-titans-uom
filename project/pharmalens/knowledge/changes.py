"""Applying an approved change to the overlay: the one path for both approved suggestions and direct
administrator changes."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import security
from ..kb.loader import KnowledgeBase, build_tolerant
from ..store import knowledge as store
from ..store.db import Database
from . import overlay
from .reload import KbWatcher


class InvalidChange(ValueError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


class ImpactNotAcknowledged(Exception):
    def __init__(self, impact: dict[str, Any]) -> None:
        super().__init__("The screening impact has not been acknowledged.")
        self.impact = impact


class Superseded(Exception):
    """The suggestion or flag was decided by someone else meanwhile."""


@dataclass(frozen=True)
class Applied:
    entry_id: str
    key: str
    op: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    version_before: str
    version_after: str
    impact: dict[str, Any] | None


async def apply_change(db: Database, watcher: KbWatcher, data_dir: Path, *, kind: str, action: str,
                       key: str | None, body: dict[str, Any] | None, origin: str, actor_id: str, reason: str,
                       impact_acknowledged: bool, proposal: dict | None = None,
                       admin_edits: dict | None = None, flag_id: str | None = None,
                       restore: bool = False) -> Applied:
    """Check the change against the knowledge base as it is now and, if it holds, make it live.

    Everything happens in one transaction holding the revision lock, so two changes cannot be checked against the
    same starting point. Raises InvalidChange, ImpactNotAcknowledged or Superseded without changing anything.
    Only with `restore` may a change bring back a removed entry: a suggestion made before the removal must not
    undo it."""
    known = await store.known_keys(db, kind) if restore else frozenset()
    async with db.pool.connection() as conn, conn.transaction():
        await store.lock_revision(conn)
        entries = await store.live_entries_in(conn)
        current: KnowledgeBase
        current, used, _ = await asyncio.to_thread(build_tolerant, watcher.base, entries)
        if action == "add":
            key = body["name"] if kind == "allergy_class" else await store.next_key(conn, kind)  # type: ignore[index]
        entry_id = security.new_id("kbe")
        result = await asyncio.to_thread(
            lambda: overlay.preview(watcher.base, current, used, data_dir, kind=kind, action=action, key=key,
                                    body=body, origin=origin, entry_id=entry_id, known_keys=known))
        if not result.ok:
            raise InvalidChange(result.problems)
        if result.changes_cases and not impact_acknowledged:
            raise ImpactNotAcknowledged(result.impact or {})
        assert key is not None and result.kb is not None
        entry = overlay.candidate_entry(current, watcher.base, kind, action, key, body, entry_id=entry_id,
                                        origin=origin)
        before = overlay.current_body(current, used, kind, key)
        if proposal is not None:
            if not await store.decide(conn, proposal["proposal_id"], status="approved",
                                      from_statuses=("awaiting_admin", "peer_declined"), decided_by=actor_id,
                                      reason=reason or None, admin_edits=admin_edits):
                raise Superseded()
            await store.set_target_key(conn, proposal["proposal_id"], key)
        if flag_id and not await store.close_flag(conn, flag_id, status="resolved", resolved_by=actor_id,
                                                  resolution=reason):
            raise Superseded()
        await store.write_entry(conn, entry=entry, proposal_id=proposal["proposal_id"] if proposal else None,
                                reason=reason or "Approved suggestion", created_by=actor_id)
        await store.bump_revision(conn, result.kb.version)
    await watcher.refresh()  # this worker serves the new version from the reply onwards
    return Applied(entry_id=entry_id, key=key, op=entry.op, before=before,
                   after=None if action == "retire" else entry.body, version_before=current.version,
                   version_after=result.kb.version, impact=result.impact)
