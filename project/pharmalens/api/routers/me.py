"""The patient's own record, consent approvals and access history (used by the patient app)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from ... import access, security
from ...store import consent as consent_store
from ...store import erx as erx_store
from ...store import devices as device_store
from ...store import scanner as scanner_store
from ...store import repo
from .. import schemas
from ..auth import Principal, require_patient
from ..common import app_state, audit
from .consent import grant_from_request
from .erx import QR_PREFIX, display_code, new_code, patient_view

router = APIRouter(prefix="/api/me", tags=["patient"])

# What appears in the patient's "who looked at or changed my record" list.
ACCESS_ACTIONS = ("patient.read", "patient.read_refused", "patient.admin_opened", "consent.", "record.",
                  "dispense.recorded", "patient.allergies_recorded", "patient.medications_recorded",
                  "erx.issued", "erx.redeemed", "erx.cancelled")


@router.get("/profile", response_model=schemas.Profile)
async def profile(request: Request, principal: Principal = Depends(require_patient)) -> dict[str, Any]:
    state = app_state(request)
    record = await access.read_own_record(state.db, principal.patient_id)
    identity_row = await repo.get_patient_identity(state.db, principal.patient_id)
    nic = security.FieldCipher(state.settings.data_encryption_key).decrypt(identity_row["nic_encrypted"]) \
        if identity_row and identity_row["nic_encrypted"] else None
    return {"record": record.model_dump() if record else None,
            **await access.own_record_view(state.db, principal.patient_id),
            "nic_masked": security.mask_nic(nic) if nic else None,
            "account": principal.public()}


class VitalsUpdate(BaseModel):
    weight_kg: float | None = Field(default=None, gt=0, lt=500)
    height_cm: float | None = Field(default=None, gt=20, lt=260)
    blood_type: Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"] | None = None


@router.patch("/profile", response_model=schemas.Profile)
async def update_profile(body: VitalsUpdate, request: Request,
                         principal: Principal = Depends(require_patient)) -> dict[str, Any]:
    """Weight, height and blood type, each kept as a new measurement entry (the latest one counts)."""
    for measure, value in body.model_dump(exclude_none=True).items():
        await access.patient_add_entry(app_state(request).db, principal.actor, principal.patient_id, "vital",
                                       {"measure": measure, "value": value})
    return await profile(request, principal)


class NewEntry(BaseModel):
    kind: Literal["allergy", "medication", "condition", "vital", "no_known_allergies", "no_current_medications"]
    body: dict[str, Any] = Field(default_factory=dict)


def entry_error(exc: Exception) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(status.HTTP_404_NOT_FOUND, "Entry not found.")
    if isinstance(exc, access.AlreadyRecorded):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, access.Contradiction):
        return HTTPException(status.HTTP_409_CONFLICT, "The record lists entries of this kind. End them first.")
    if isinstance(exc, access.AccessDenied):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    return HTTPException(422, str(exc))


@router.post("/entries", status_code=status.HTTP_201_CREATED, response_model=schemas.EntryCreated)
async def add_entry(body: NewEntry, request: Request, principal: Principal = Depends(require_patient)) -> dict:
    try:
        entry_id = await access.patient_add_entry(app_state(request).db, principal.actor, principal.patient_id,
                                                  body.kind, body.body)
    except (ValueError, access.Contradiction, access.AccessDenied, access.AlreadyRecorded) as exc:
        raise entry_error(exc) from exc
    return {"entry_id": entry_id}


class EndEntry(BaseModel):
    reason: str = Field(default="", max_length=300)
    entered_in_error: bool = False


@router.post("/entries/{entry_id}/end", response_model=schemas.StatusReply)
async def end_entry(entry_id: str, body: EndEntry, request: Request,
                    principal: Principal = Depends(require_patient)) -> dict[str, str]:
    try:
        await access.patient_end_entry(app_state(request).db, principal.actor, principal.patient_id, entry_id,
                                       body.reason, entered_in_error=body.entered_in_error)
    except (LookupError, access.AccessDenied) as exc:
        raise entry_error(exc) from exc
    return {"status": "entered_in_error" if body.entered_in_error else "ended"}


class Dispute(BaseModel):
    note: str = Field(max_length=300)


@router.post("/entries/{entry_id}/dispute", response_model=schemas.StatusReply)
async def dispute_entry(entry_id: str, body: Dispute, request: Request,
                        principal: Principal = Depends(require_patient)) -> dict[str, str]:
    try:
        await access.patient_dispute_entry(app_state(request).db, principal.actor, principal.patient_id, entry_id,
                                           body.note)
    except (LookupError, access.AccessDenied) as exc:
        raise entry_error(exc) from exc
    return {"status": "disputed"}


@router.get("/consent/requests", response_model=list[schemas.PendingRequest])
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


@router.post("/consent/requests/{request_id}/approve", response_model=schemas.ApprovalReply)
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


@router.post("/consent/requests/{request_id}/deny", response_model=schemas.StatusReply)
async def deny(request_id: str, request: Request, principal: Principal = Depends(require_patient)) -> dict[str, str]:
    row = await _pending_for_me(request, principal, request_id)
    await consent_store.set_request_outcome(app_state(request).db, request_id, "denied", via="app")
    await audit(request, principal, "consent.denied", patient_id=principal.patient_id,
                organisation_id=row["organisation_id"], after={"request_id": request_id})
    return {"status": "denied"}


@router.post("/consent/share-code", response_model=schemas.ShareCode)
async def share_code(request: Request, principal: Principal = Depends(require_patient)) -> dict[str, Any]:
    """A one-time code to show at the pharmacy instead of saying your NIC. The pharmacy's scan only asks for
    access; you still allow or decline it here. A new code ends the previous one."""
    state = app_state(request)
    code = security.new_token()
    await scanner_store.create_share_code(state.db, code_hash=security.token_hash(code), patient_id=principal.patient_id,
                                          minutes=state.settings.share_code_minutes)
    await audit(request, principal, "consent.share_code_created", patient_id=principal.patient_id)
    return {"code": code, "qr": f"pharmalens:consent:{code}",
            "expires_at": datetime.now(timezone.utc) + timedelta(minutes=state.settings.share_code_minutes)}


@router.get("/prescriptions", response_model=list[schemas.PatientEPrescription])
async def prescriptions(request: Request, principal: Principal = Depends(require_patient)) -> list[dict]:
    """E-prescriptions doctors wrote for you, newest first."""
    return [patient_view(row) for row in await erx_store.for_patient(app_state(request).db, principal.patient_id)]


@router.post("/prescriptions/{erx_id}/code", response_model=schemas.EPrescriptionCode)
async def prescription_code(erx_id: str, request: Request, principal: Principal = Depends(require_patient)) -> dict:
    """A one-time code to show at the pharmacy for this prescription. It works once, for a few minutes; a new
    code ends the previous one. The pharmacy that uses it can fill the prescription, and is asked to request
    your consent before it sees your record."""
    state = app_state(request)
    row = await erx_store.get(state.db, erx_id)
    if row is None or row["patient_id"] != principal.patient_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Prescription not found.")
    if row["state"] != "issued":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This prescription is {row['state']}; it cannot be filled.")
    code = new_code()
    await erx_store.create_code(state.db, code_hash=security.token_hash(code), e_prescription_id=erx_id,
                                minutes=state.settings.erx_code_minutes)
    await audit(request, principal, "erx.code_created", patient_id=principal.patient_id, entity=f"erx:{erx_id}")
    return {"code": code, "display": display_code(code), "qr": f"{QR_PREFIX}{code}",
            "expires_at": datetime.now(timezone.utc) + timedelta(minutes=state.settings.erx_code_minutes)}


@router.get("/consent/grants", response_model=list[schemas.Grant])
async def grants(request: Request, principal: Principal = Depends(require_patient)) -> list[dict]:
    return await consent_store.grants_for_patient(app_state(request).db, principal.patient_id)


@router.post("/consent/grants/{grant_id}/revoke", response_model=schemas.StatusReply)
async def revoke(grant_id: str, request: Request, principal: Principal = Depends(require_patient)) -> dict[str, str]:
    db = app_state(request).db
    grant = await consent_store.get_grant(db, grant_id)
    if grant is None or grant["patient_id"] != principal.patient_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Access not found.")
    if await consent_store.revoke_grant(db, grant_id, principal.patient_id, principal.account_id):
        await audit(request, principal, "consent.revoked", patient_id=principal.patient_id,
                    organisation_id=grant["organisation_id"], consent_grant_id=grant_id)
    return {"status": "revoked"}


@router.get("/access-log", response_model=list[schemas.AccessLogEntry])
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
    # A read refused because the member is paused for review read nothing; it is not shown, so a patient is not
    # told about a review of someone else's activity.
    return [r for r in rows if r["action"].startswith(ACCESS_ACTIONS) and r["action"] != "patient.read_paused"]


# --- this phone ------------------------------------------------------------------------

class DeviceRegistration(BaseModel):
    device_id: str = Field(pattern=r"^[A-Za-z0-9-]{16,64}$", description="An id the app makes once per install")
    platform: Literal["ios", "android"]
    push_token: str | None = Field(default=None, max_length=4096)
    label: str | None = Field(default=None, max_length=80)


@router.post("/devices", response_model=schemas.Device)
async def register_device(body: DeviceRegistration, request: Request,
                          principal: Principal = Depends(require_patient)) -> dict:
    """Register this install for push notifications (call again whenever the push token changes)."""
    try:
        return await device_store.register(app_state(request).db, device_id=body.device_id,
                                           account_id=principal.account_id, app="patient", platform=body.platform,
                                           push_token=body.push_token, label=body.label)
    except LookupError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.get("/devices", response_model=list[schemas.Device])
async def list_devices(request: Request, principal: Principal = Depends(require_patient)) -> list[dict]:
    return await device_store.for_account(app_state(request).db, principal.account_id)


@router.delete("/devices/{device_id}", response_model=schemas.StatusReply)
async def remove_device(device_id: str, request: Request,
                        principal: Principal = Depends(require_patient)) -> dict[str, str]:
    """Stop notifications to this install (the app calls it when signing out)."""
    await device_store.revoke(app_state(request).db, device_id, principal.account_id)
    return {"status": "removed"}
