"""Misuse monitoring for platform administrators: alerts raised by the rules, access pauses, and running the
checks on demand. Every action here is audited."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from ...monitoring.engine import run_checks
from ...monitoring.rules import RULES, Limits
from ...store import monitoring as store
from ..auth import Principal, require_admin
from ..common import app_state, audit

router = APIRouter(prefix="/api/admin/monitoring", tags=["admin"])

NOTE_MIN = 10


@router.get("/rules")
async def rules(request: Request, admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    limits = Limits.from_settings(app_state(request).settings)
    return {"rules": [{"code": r.code, "title": r.title, "subject_kind": r.subject_kind,
                       "window_hours": int(r.window.total_seconds() // 3600), "describe": r.describe,
                       "can_pause": r.can_pause} for r in RULES],
            "limits": {k: (v.total_seconds() / 3600 if hasattr(v, "total_seconds") else v)
                       for k, v in asdict(limits).items()},
            "triage_provider": app_state(request).settings.monitor_triage_provider}


@router.get("/alerts")
async def alerts(request: Request, status_filter: Literal["open", "dismissed", "confirmed", "all"] = Query(
                     "open", alias="status"), admin: Principal = Depends(require_admin)) -> list[dict]:
    return await store.list_alerts(app_state(request).db, None if status_filter == "all" else status_filter)


def _subject_events_query(alert: dict) -> tuple[str, tuple]:
    kind = alert["subject_kind"]
    if kind == "member":
        return "l.actor_id = %s AND l.organisation_id = %s", (alert["account_id"], alert["organisation_id"])
    if kind == "organisation":
        return "l.organisation_id = %s", (alert["organisation_id"],)
    if kind == "patient":
        return "l.patient_id = %s AND l.organisation_id IS NOT NULL", (alert["patient_id"],)
    return "l.actor_id = %s", (alert["account_id"],)


@router.get("/alerts/{alert_id}")
async def alert_detail(alert_id: str, request: Request, admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    """The alert and the audit events behind it (metadata, as in the audit log)."""
    db = app_state(request).db
    alert = await store.get_alert(db, alert_id)
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alert not found.")
    where, params = _subject_events_query(alert)
    events = await db.fetch_all(
        f"""SELECT l.id, l.at, l.actor_id, l.actor_role, l.action, l.organisation_id, l.patient_id,
                   l.prescription_id, l.entity, o.name AS organisation_name, a.display_name AS actor_name
            FROM audit_log l
            LEFT JOIN organisations o ON o.organisation_id = l.organisation_id
            LEFT JOIN accounts a ON a.account_id = l.actor_id
            WHERE {where} AND l.at > %s AND l.at <= %s
            ORDER BY l.id DESC LIMIT 200""",
        (*params, alert["window_start"], alert["window_end"]))
    await audit(request, admin, "admin.alert_viewed", entity=f"alert:{alert_id}")
    return {"alert": alert, "events": events}


class AlertReview(BaseModel):
    action: Literal["dismiss", "confirm"]
    note: str = Field(max_length=1000)


@router.post("/alerts/{alert_id}/review")
async def review_alert(alert_id: str, body: AlertReview, request: Request,
                       admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    """Dismiss (no misuse; any pause it started is lifted) or confirm (misuse or still under investigation; any
    pause stays until lifted). Either way the rule counts only later events for this subject."""
    state = app_state(request)
    alert = await store.get_alert(state.db, alert_id)
    if alert is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alert not found.")
    if alert["status"] != "open":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This alert was already {alert['status']}.")
    if alert["account_id"] == admin.account_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Another administrator must review an alert about you.")
    note = body.note.strip()
    if len(note) < NOTE_MIN:
        raise HTTPException(422, f"Write what you found (at least {NOTE_MIN} characters).")
    new_status = "dismissed" if body.action == "dismiss" else "confirmed"
    if not await store.review_alert(state.db, alert_id, status=new_status, by=admin.account_id, note=note):
        raise HTTPException(status.HTTP_409_CONFLICT, "This alert was reviewed by someone else just now.")
    await audit(request, admin, f"admin.alert_{new_status}", entity=f"alert:{alert_id}",
                after={"rule": alert["rule"], "severity": alert["severity"]}, note=note)
    lifted = None
    pause = alert.get("pause")
    if body.action == "dismiss" and pause and pause.get("lifted_at") is None:
        lifted = await _lift(request, admin, pause["pause_id"], f"Alert dismissed: {note}")
    return {"alert_id": alert_id, "status": new_status, "pause_lifted": bool(lifted)}


@router.get("/pauses")
async def pauses(request: Request, admin: Principal = Depends(require_admin)) -> list[dict]:
    return await store.live_pauses(app_state(request).db)


class LiftPause(BaseModel):
    note: str = Field(max_length=1000)


async def _lift(request: Request, admin: Principal, pause_id: str, note: str) -> dict | None:
    state = app_state(request)
    pause = await store.get_pause(state.db, pause_id)
    if pause is None or not await store.lift_pause(state.db, pause_id, by=admin.account_id, note=note):
        return None
    await audit(request, admin, "admin.pause_lifted", entity=f"account:{pause['account_id']}",
                after={"pause_id": pause_id, "organisation_id": pause["organisation_id"]}, note=note)
    member = await state.db.fetch_one("SELECT email FROM accounts WHERE account_id = %s", (pause["account_id"],))
    if member:
        state.notifier.email(member["email"], "Your access to patient records on PharmaLens is restored",
                             "An administrator reviewed the recent activity and lifted the pause on your access "
                             "to patient records.")
    return pause


@router.post("/pauses/{pause_id}/lift")
async def lift_pause(pause_id: str, body: LiftPause, request: Request,
                     admin: Principal = Depends(require_admin)) -> dict[str, str]:
    note = body.note.strip()
    if len(note) < NOTE_MIN:
        raise HTTPException(422, f"Say why the pause is lifted (at least {NOTE_MIN} characters).")
    pause = await store.get_pause(app_state(request).db, pause_id)
    if pause is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pause not found.")
    if pause["account_id"] == admin.account_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Another administrator must lift a pause on you.")
    if await _lift(request, admin, pause_id, note) is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This pause was already lifted.")
    return {"pause_id": pause_id, "status": "lifted"}


@router.post("/run")
async def run_now(request: Request, admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    state = app_state(request)
    summary = await run_checks(state.db, state.settings, state.notifier)
    await audit(request, admin, "admin.monitoring_run", after=asdict(summary))
    return asdict(summary)

