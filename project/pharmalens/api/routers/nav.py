"""The counts shown beside the web app's navigation: how much is waiting for this person. Numbers only."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ...store import identity
from ...store import knowledge as knowledge_store
from ..auth import Principal, current_principal
from ..common import app_state

router = APIRouter(prefix="/api/nav", tags=["navigation"])


@router.get("/counts")
async def counts(request: Request, principal: Principal = Depends(current_principal)) -> dict[str, int]:
    """Only the keys that apply to the caller are present."""
    db = app_state(request).db
    out: dict[str, int] = {}
    if principal.kind == "admin":
        if principal.account_status != "active":
            return out
        row = await db.fetch_one(
            """SELECT
                 (SELECT count(*) FROM organisations WHERE status = 'pending')
                   + (SELECT count(*) FROM professional_licences WHERE status = 'pending') AS registrations,
                 (SELECT count(*) FROM kb_proposals WHERE status = 'awaiting_admin')
                   + (SELECT count(*) FROM kb_flags WHERE status = 'open') AS kb_decide""")
        return dict(row or {})
    if not principal.can_work:
        return out
    if principal.organisation_kind == "pharmacy":
        waiting = [status for role, status in (("staff", "awaiting_confirmation"), ("pharmacist", "awaiting_decision"))
                   if role in principal.roles]
        if waiting:
            row = await db.fetch_one(
                "SELECT count(*) AS n FROM prescriptions WHERE organisation_id = %s AND status = ANY(%s)",
                (principal.organisation_id, waiting))
            out["queue"] = row["n"] if row else 0
    if principal.licensed_for("doctor"):
        organisations = [m["organisation_id"] for m in await identity.memberships_of(db, principal.account_id)]
        out["kb_review"] = len(await knowledge_store.to_review(db, principal.account_id, organisations))
    return out
