"""The patient's own record, consent approvals and access history (used by the patient app)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from ... import access, security
from ...store import consent as consent_store
from ...store import repo
from ..auth import Principal, require_patient
from ..common import app_state, audit
from .consent import grant_from_request

router = APIRouter(prefix="/api/me", tags=["patient"])

ACCESS_ACTIONS = ("patient.read", "patient.read_refused", "patient.admin_opened", "consent.", "patient.allergies_recorded",
                  "patient.medications_recorded")


@router.get("/profile")
async def profile(request: Request, principal: Principal = Depends(require_patient)) -> dict[str, Any]:
    state = app_state(request)
    record = await access.read_own_record(state.db, principal.patient_id)
    identity_row = await repo.get_patient_identity(state.db, principal.patient_id)
    nic = security.FieldCipher(state.settings.data_encryption_key).decrypt(identity_row["nic_encrypted"]) \
        if identity_row and identity_row["nic_encrypted"] else None
    return {"record": record.model_dump() if record else None,
            "nic_masked": security.mask_nic(nic) if nic else None,
            "account": principal.public()}


class VitalsUpdate(BaseModel):
    weight_kg: float | None = Field(default=None, gt=0, lt=500)
    height_cm: float | None = Field(default=None, gt=20, lt=260)
    blood_type: Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"] | None = None


@router.patch("/profile")
async def update_profile(body: VitalsUpdate, request: Request,
                         principal: Principal = Depends(require_patient)) -> dict[str, Any]:
    changes = body.model_dump(exclude_unset=True)
    await repo.update_patient_vitals(app_state(request).db, principal.patient_id, **changes)
    await audit(request, principal, "patient.vitals_updated", patient_id=principal.patient_id, after=changes)
    return await profile(request, principal)


@router.get("/consent/requests")
async def pending_requests(request: Request, principal: Principal = Depends(require_patient)) -> list[dict]:
    await consent_store.expire_stale_requests(app_state(request).db)
    return await consent_store.pending_for_patient(app_state(request).db, principal.patient_id)


class Approval(BaseModel):
    scope: list[str] | None = None  # may narrow what was asked for, never widen it
    duration_hours: int | None = Field(default=None, ge=1)


async def _pending_for_me(request: Request, principal: Principal, request_id: str) -> dict:
    db = app_state(request).db
    await consent_store.expire_stale_requests(db)
    row = await consent_store.get_request(db, request_id)
    if row is None or row["patient_id"] != principal.patient_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found.")
    if row["status"] != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This request is {row['status']}.")
    return row


@router.post("/consent/requests/{request_id}/approve")
async def approve(request_id: str, body: Approval, request: Request,
                  principal: Principal = Depends(require_patient)) -> dict[str, Any]:
    row = await _pending_for_me(request, principal, request_id)
    scope = body.scope or list(row["scope"])
    if not set(scope) <= set(row["scope"]):
        raise HTTPException(422, "You can share less than was asked for, but not more.")
    hours = min(body.duration_hours or row["duration_hours"], row["duration_hours"])
    grant_id = await grant_from_request(request, row, method="app", scope=scope, hours=hours)
    await audit(request, principal, "consent.granted", patient_id=principal.patient_id, consent_grant_id=grant_id,
                organisation_id=row["organisation_id"],
                after={"request_id": request_id, "via": "app", "scope": scope, "hours": hours})
    return {"grant_id": grant_id, "scope": scope, "duration_hours": hours}


@router.post("/consent/requests/{request_id}/deny")
async def deny(request_id: str, request: Request, principal: Principal = Depends(require_patient)) -> dict[str, str]:
    row = await _pending_for_me(request, principal, request_id)
    await consent_store.set_request_outcome(app_state(request).db, request_id, "denied", via="app")
    await audit(request, principal, "consent.denied", patient_id=principal.patient_id,
                organisation_id=row["organisation_id"], after={"request_id": request_id})
    return {"status": "denied"}


@router.get("/consent/grants")
async def grants(request: Request, principal: Principal = Depends(require_patient)) -> list[dict]:
    return await consent_store.grants_for_patient(app_state(request).db, principal.patient_id)


@router.post("/consent/grants/{grant_id}/revoke")
async def revoke(grant_id: str, request: Request, principal: Principal = Depends(require_patient)) -> dict[str, str]:
    db = app_state(request).db
    grant = await consent_store.get_grant(db, grant_id)
    if grant is None or grant["patient_id"] != principal.patient_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Access not found.")
    if await consent_store.revoke_grant(db, grant_id, principal.patient_id, principal.account_id):
        await audit(request, principal, "consent.revoked", patient_id=principal.patient_id,
                    organisation_id=grant["organisation_id"], consent_grant_id=grant_id)
    return {"status": "revoked"}


@router.get("/access-log")
async def access_log(request: Request, principal: Principal = Depends(require_patient)) -> list[dict]:
    """Who looked at or asked for this patient's record, newest first."""
    db = app_state(request).db
    rows = await db.fetch_all(
        """SELECT l.at, l.action, l.note, l.consent_grant_id, l.prescription_id,
                  o.name AS organisation_name, a.display_name AS actor_name, l.actor_role
           FROM audit_log l
           LEFT JOIN organisations o ON o.organisation_id = l.organisation_id
           LEFT JOIN accounts a ON a.account_id = l.actor_id
           WHERE l.patient_id = %s AND l.actor_id <> %s
           ORDER BY l.id DESC LIMIT 300""",
        (principal.patient_id, principal.account_id),
    )
    return [r for r in rows if r["action"].startswith(ACCESS_ACTIONS)]
