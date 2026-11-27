"""Platform administration: registrations, accounts, the full audit log, and (with a stated reason)
a patient's clinical record. Every action here is itself audited."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ... import access, security
from ...store import identity, repo
from ..auth import Principal, require_admin
from ..common import Email, app_state, audit, issue_code

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/overview")
async def overview(request: Request, admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    row = await app_state(request).db.fetch_one(
        """SELECT
             (SELECT count(*) FROM organisations WHERE status = 'pending') AS organisations_pending,
             (SELECT count(*) FROM professional_licences WHERE status = 'pending') AS licences_pending,
             (SELECT count(*) FROM organisations WHERE status = 'verified') AS organisations_verified,
             (SELECT count(*) FROM organisations WHERE status = 'suspended') AS organisations_suspended,
             (SELECT count(*) FROM accounts WHERE kind = 'patient') AS patients_registered,
             (SELECT count(*) FROM accounts WHERE kind = 'professional') AS professionals,
             (SELECT count(*) FROM accounts WHERE status = 'suspended') AS accounts_suspended,
             (SELECT count(*) FROM prescriptions WHERE created_at > now() - interval '7 days') AS prescriptions_7d,
             (SELECT count(*) FROM consent_requests WHERE created_at > now() - interval '7 days') AS consent_requests_7d,
             (SELECT count(*) FROM consent_grants WHERE revoked_at IS NULL AND expires_at > now()) AS grants_live,
             (SELECT count(*) FROM audit_log WHERE action = 'patient.admin_opened'
                  AND at > now() - interval '30 days') AS admin_record_opens_30d,
             (SELECT count(*) FROM monitor_alerts WHERE status = 'open') AS alerts_open,
             (SELECT count(*) FROM monitor_alerts WHERE status = 'open' AND severity = 'high') AS alerts_high_open,
             (SELECT count(*) FROM access_pauses WHERE lifted_at IS NULL) AS pauses_live"""
    )
    return dict(row or {})


@router.get("/registrations")
async def registrations(request: Request, admin: Principal = Depends(require_admin)) -> dict[str, list[dict]]:
    return await identity.pending_registrations(app_state(request).db)


@router.get("/organisations")
async def organisations(request: Request, status_filter: str | None = Query(None, alias="status"),
                        admin: Principal = Depends(require_admin)) -> list[dict]:
    return await identity.list_organisations(app_state(request).db, status_filter)


class Review(BaseModel):
    action: Literal["approve", "reject", "suspend", "reinstate"]
    reason: str | None = Field(default=None, max_length=500)


_ORG_TRANSITIONS = {"approve": ({"pending", "rejected"}, "verified"), "reject": ({"pending"}, "rejected"),
                    "suspend": ({"verified", "pending"}, "suspended"), "reinstate": ({"suspended"}, "verified")}


@router.post("/organisations/{organisation_id}/review")
async def review_organisation(organisation_id: str, body: Review, request: Request,
                              admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    state = app_state(request)
    organisation = await identity.get_organisation(state.db, organisation_id)
    if organisation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
    allowed_from, new_status = _ORG_TRANSITIONS[body.action]
    if organisation["status"] not in allowed_from:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A {organisation['status']} organisation cannot be "
                                                      f"{'approved' if body.action == 'approve' else body.action + 'ed'}.")
    if body.action in ("reject", "suspend") and not (body.reason or "").strip():
        raise HTTPException(422, "Give a reason; the organisation is told it.")
    await identity.set_organisation_status(state.db, organisation_id, new_status, admin.account_id, body.reason)
    await audit(request, admin, f"admin.organisation_{body.action}", organisation_id=organisation_id,
                before={"status": organisation["status"]}, after={"status": new_status}, note=body.reason)
    for member in await identity.members_of(state.db, organisation_id):
        if "owner" in member["roles"]:
            state.notifier.email(member["email"], f"{organisation['name']}: registration {new_status}",
                                 f"Your organisation's status on PharmaLens is now: {new_status}."
                                 + (f"\nReason: {body.reason}" if body.reason else ""))
    return {"organisation_id": organisation_id, "status": new_status}


class LicenceReview(BaseModel):
    action: Literal["approve", "reject"]
    reason: str | None = Field(default=None, max_length=500)


@router.post("/licences/{licence_id}/review")
async def review_licence(licence_id: str, body: LicenceReview, request: Request,
                         admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    state = app_state(request)
    licence = await identity.get_licence(state.db, licence_id)
    if licence is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Licence not found.")
    if body.action == "reject" and not (body.reason or "").strip():
        raise HTTPException(422, "Give a reason; the professional is told it.")
    new_status = "verified" if body.action == "approve" else "rejected"
    await identity.set_licence_status(state.db, licence_id, new_status, admin.account_id, body.reason)
    await audit(request, admin, f"admin.licence_{body.action}", entity=f"licence:{licence_id}",
                before={"status": licence["status"]}, after={"status": new_status, "account_id": licence["account_id"]},
                note=body.reason)
    return {"licence_id": licence_id, "status": new_status}


@router.get("/licences/{licence_id}/document")
async def licence_document(licence_id: str, request: Request, admin: Principal = Depends(require_admin)) -> FileResponse:
    licence = await identity.get_licence(app_state(request).db, licence_id)
    if licence is None or not licence["document_path"] or not Path(licence["document_path"]).is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No document uploaded.")
    await audit(request, admin, "admin.licence_document_viewed", entity=f"licence:{licence_id}")
    return FileResponse(licence["document_path"], media_type=licence["document_type"],
                        headers={"Cache-Control": "no-store"})


@router.get("/accounts")
async def accounts(request: Request, q: str = Query("", max_length=120),
                   kind: Literal["patient", "professional", "admin"] | None = None,
                   admin: Principal = Depends(require_admin)) -> list[dict]:
    return await identity.search_accounts(app_state(request).db, q, kind)


class AccountAction(BaseModel):
    action: Literal["suspend", "reinstate"]
    reason: str | None = Field(default=None, max_length=500)


@router.post("/accounts/{account_id}/status")
async def account_status(account_id: str, body: AccountAction, request: Request,
                         admin: Principal = Depends(require_admin)) -> dict[str, str]:
    db = app_state(request).db
    account = await identity.get_account(db, account_id)
    if account is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found.")
    if account_id == admin.account_id:
        raise HTTPException(422, "You cannot change your own account's status.")
    if body.action == "suspend":
        if not (body.reason or "").strip():
            raise HTTPException(422, "Give a reason for the suspension.")
        await identity.set_account_status(db, account_id, "suspended", body.reason)
        await identity.revoke_refresh_tokens_of(db, account_id)
    else:
        if account["status"] != "suspended":
            raise HTTPException(status.HTTP_409_CONFLICT, "This account is not suspended.")
        restored = "active" if account["email_verified_at"] else "pending_email"
        await identity.set_account_status(db, account_id, restored, None)
    await audit(request, admin, f"admin.account_{body.action}", entity=f"account:{account_id}",
                before={"status": account["status"]}, note=body.reason)
    return {"account_id": account_id, "status": "suspended" if body.action == "suspend" else "restored"}


@router.get("/audit")
async def audit_log(request: Request, organisation_id: str | None = None, patient_id: str | None = None,
                    actor_id: str | None = None, action: str | None = Query(None, max_length=60),
                    limit: int = Query(300, ge=1, le=2000), admin: Principal = Depends(require_admin)) -> list[dict]:
    return await repo.list_audit(app_state(request).db, None, limit, organisation_id=organisation_id,
                                 patient_id=patient_id, actor_id=actor_id, action_prefix=action)


class OpenRecord(BaseModel):
    reason: str = Field(max_length=1000)


@router.post("/patients/{patient_id}/open")
async def open_record(patient_id: str, body: OpenRecord, request: Request,
                      admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    """An administrator opening a clinical record. Needs a reason; audited; the patient is told."""
    state = app_state(request)
    try:
        record = await access.admin_open_record(state.db, admin.actor, patient_id, body.reason)
    except access.AccessDenied as exc:
        raise HTTPException(422 if "reason" in str(exc) else 404, str(exc)) from exc
    identity_row = await repo.get_patient_identity(state.db, patient_id)
    if identity_row and identity_row["email"]:
        state.notifier.email(identity_row["email"], "A PharmaLens administrator opened your record",
                             f"{admin.display_name} opened your health record. Reason given: {body.reason.strip()}\n"
                             "You can see this in the PharmaLens app under Access. If you have concerns, reply to "
                             "this email.")
    return {"record": record.model_dump()}


class NewAdmin(BaseModel):
    email: Email
    display_name: str = Field(min_length=2, max_length=120)


@router.post("/admins", status_code=status.HTTP_201_CREATED)
async def add_admin(body: NewAdmin, request: Request, admin: Principal = Depends(require_admin)) -> dict[str, str]:
    state = app_state(request)
    if await identity.find_account_by_email(state.db, body.email) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
    account_id = security.new_id("adm")
    await identity.create_account(state.db, account_id=account_id, email=body.email, display_name=body.display_name,
                                  kind="admin", status="invited", password_hash=None)
    _, code = await issue_code(request, "invite", account_id, minutes=60 * 24)
    state.notifier.email(body.email, "You have been made a PharmaLens administrator",
                         f"{admin.display_name} added you as an administrator. Set your password with this code and "
                         f"your email address: {code}. The code is valid for 24 hours.")
    await audit(request, admin, "admin.admin_added", entity=f"account:{account_id}")
    return {"account_id": account_id, "status": "invited"}
