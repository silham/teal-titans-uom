"""Consent requests from pharmacies and clinics.

Staff enter the patient's NIC. The reply never says whether the NIC belongs to a
registered patient: a request that matched nobody looks pending until it expires,
and a code entered against it is simply wrong. The patient approves in the app or
reads back the code sent to their email.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from ... import access, security
from ...store import consent as consent_store
from ...store import identity, repo
from ..auth import Principal, require_member
from ..common import app_state, attempts_left, audit, check_code, code_error, ensure_not_paused, issue_code

router = APIRouter(prefix="/api/consent", tags=["consent"])

requester = require_member("staff", "pharmacist", "doctor")

PURPOSE_LABEL = {"dispense": "checking and dispensing a prescription", "consult": "a consultation"}
SCOPE_LABEL = {"allergies": "allergies", "active_medications": "current medicines", "vitals": "weight, height and blood type",
               "history": "medical history", "past_prescriptions": "past prescriptions"}


def describe_scope(scope: list[str]) -> str:
    names = [SCOPE_LABEL[s] for s in scope if s in SCOPE_LABEL]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


class ConsentRequestBody(BaseModel):
    nic: str = Field(max_length=20)
    purpose: Literal["dispense", "consult"] = "dispense"
    scope: list[str] | None = None
    duration_hours: int | None = Field(default=None, ge=1)


def _public(row: dict, max_attempts: int, challenge: dict | None = None) -> dict[str, Any]:
    out = {"request_id": row["request_id"], "status": row["status"], "purpose": row["purpose"],
           "scope": row["scope"], "duration_hours": row["duration_hours"], "expires_at": row["expires_at"],
           "created_at": row["created_at"], "decided_via": row["decided_via"]}
    if row["status"] == "pending":
        out["code_attempts_left"] = attempts_left(challenge, max_attempts)
    return out


async def _own_request(request: Request, principal: Principal, request_id: str) -> dict:
    db = app_state(request).db
    await consent_store.expire_stale_requests(db)
    row = await consent_store.get_request(db, request_id)
    if row is None or row["organisation_id"] != principal.organisation_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Consent request not found.")
    return row


async def _approved_reply(request: Request, row: dict) -> dict[str, Any]:
    state = app_state(request)
    grant = await consent_store.get_grant(state.db, row["grant_id"]) if row["grant_id"] else None
    patient = await repo.get_patient_identity(state.db, row["patient_id"]) if row["patient_id"] else None
    return {**_public(row, state.settings.otp_max_attempts),
            "grant": {"grant_id": grant["grant_id"], "expires_at": grant["expires_at"], "scope": grant["scope"]}
            if grant else None,
            "patient": {"patient_id": patient["patient_id"], "name": patient["name"]} if patient else None}


def check_requester(principal: Principal, purpose: str) -> None:
    """Who may ask: a doctor for a consultation; a pharmacy to dispense; clinicians need a verified registration."""
    if purpose == "consult" and "doctor" not in principal.roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a doctor can ask for access for a consultation.")
    clinical_roles = {"pharmacist", "doctor"} & set(principal.roles)
    clinician_only = bool(clinical_roles) and "staff" not in principal.roles
    needs = {"doctor"} if purpose == "consult" else (clinical_roles if clinician_only else set())
    if needs and not any(principal.licensed_for(role) for role in needs):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your professional registration has not been verified yet, "
                                                       "so you cannot ask for access to patient records.")
    if purpose == "dispense" and principal.organisation_kind != "pharmacy":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a pharmacy can ask for access to dispense.")


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_request(body: ConsentRequestBody, request: Request,
                         principal: Principal = Depends(requester)) -> dict[str, Any]:
    state, settings = app_state(request), app_state(request).settings
    try:
        nic_hash = security.nic_hash(settings.nic_hash_key, body.nic)
    except security.InvalidNic as exc:
        raise HTTPException(422, str(exc)) from exc
    check_requester(principal, body.purpose)
    await ensure_not_paused(request, principal)
    scope = body.scope or access.DISPENSE_SCOPE
    if not scope or not set(scope) <= set(access.SCOPES):
        raise HTTPException(422, f"Scope must be a selection of: {', '.join(access.SCOPES)}.")
    limit = settings.dispense_grant_hours * 3 if body.purpose == "dispense" else settings.consult_grant_hours_max
    hours = body.duration_hours or (settings.dispense_grant_hours if body.purpose == "dispense" else 24 * 30)
    if hours > limit:
        raise HTTPException(422, f"Access for {body.purpose} can last at most {limit} hours.")
    patient = await repo.find_patient_by_nic_hash(state.db, nic_hash)
    return await open_consent_request(request, principal, nic_hash=nic_hash, patient=patient, purpose=body.purpose,
                                      scope=scope, hours=hours)


async def open_consent_request(request: Request, principal: Principal, *, nic_hash: str, patient: dict | None,
                               purpose: str, scope: list[str], hours: int, started_via: str = "nic") -> dict[str, Any]:
    """Rate limits, the request, its code, and asking the patient. Shared by a typed NIC and a scanned patient code."""
    state, settings = app_state(request), app_state(request).settings
    if await consent_store.count_recent_requests(state.db, requested_by=principal.account_id) \
            >= settings.consent_requests_per_member_hour or \
            await consent_store.count_recent_requests(state.db, organisation_id=principal.organisation_id) \
            >= settings.consent_requests_per_org_hour:
        await audit(request, principal, "consent.rate_limited")
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many access requests. Try again later.")
    # Requests per NIC count per organisation, so one organisation cannot flood a patient with emails or lock
    # out others. (Wrong codes are capped per NIC at code entry; a request can still be approved in the app.)
    # Both apply the same way whether or not the NIC belongs to anyone.
    if await consent_store.count_recent_requests(state.db, nic_hash=nic_hash, organisation_id=principal.organisation_id,
                                                 minutes=24 * 60) >= settings.consent_requests_per_nic_day:
        await audit(request, principal, "consent.rate_limited", after={"per": "nic"})
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many access requests for this NIC today. Try again tomorrow, or continue "
                            "without the patient's record.")

    patient_id = patient["patient_id"] if patient else None
    request_id = security.new_id("cr")
    # Every request gets a code, matched or not, so both paths do the same work.
    challenge_id, code = await issue_code(request, "consent", request_id, minutes=settings.consent_request_minutes)
    await consent_store.create_request(
        state.db, request_id=request_id, organisation_id=principal.organisation_id, requested_by=principal.account_id,
        patient_id=patient_id, nic_hash=nic_hash, purpose=purpose, scope=scope, duration_hours=hours,
        otp_challenge_id=challenge_id, minutes=settings.consent_request_minutes, started_via=started_via)
    await audit(request, principal, "consent.requested", patient_id=patient_id,
                after={"request_id": request_id, "purpose": purpose, "scope": scope, "hours": hours,
                       "matched": patient_id is not None, "via": started_via})

    if patient_id is not None:
        existing = await consent_store.live_grant(state.db, patient_id, principal.organisation_id, purpose)
        if existing is not None and set(scope) <= set(existing["scope"]):
            # Consent already in force (e.g. a standing grant): nothing to ask.
            await consent_store.set_request_outcome(state.db, request_id, "approved", via="existing_grant",
                                                    grant_id=existing["grant_id"])
            return await _approved_reply(request, await consent_store.get_request(state.db, request_id))
        if patient["account_id"] and patient["account_status"] == "active":
            state.notifier.push(state.db, patient["account_id"], f"{principal.organisation_name} is asking to see your record",
                                "Open PharmaLens to allow or decline.",
                                {"type": "consent_request", "request_id": request_id})
        if patient["email"] and patient["account_status"] == "active":
            state.notifier.email(
                patient["email"], f"{principal.organisation_name} is asking to see your health record",
                f"{principal.organisation_name} ({principal.display_name}) is asking to see your "
                f"{describe_scope(scope)} for {PURPOSE_LABEL[purpose]}, for {hours} hours.\n\n"
                f"If you agree, tell them this code: {code}\n"
                f"Or approve it in the PharmaLens app. The code expires in {settings.consent_request_minutes} minutes.\n\n"
                "If you are not at this pharmacy or clinic right now, do not share the code, and tell us.")

    row = await consent_store.get_request(state.db, request_id)
    return {**_public(row, settings.otp_max_attempts, await identity.get_challenge(state.db, challenge_id)),
            "message": "If this person is registered with PharmaLens, they have been asked to approve. "
                       "Ask them for the code from their email, or wait for them to approve in the app."}


@router.get("/{request_id}")
async def get_request(request_id: str, request: Request, principal: Principal = Depends(requester)) -> dict[str, Any]:
    row = await _own_request(request, principal, request_id)
    if row["status"] == "approved":
        return await _approved_reply(request, row)
    challenge = await identity.get_challenge(app_state(request).db, row["otp_challenge_id"])
    return _public(row, app_state(request).settings.otp_max_attempts, challenge)


class CodeBody(BaseModel):
    code: str = Field(max_length=12)


@router.post("/{request_id}/otp")
async def submit_code(request_id: str, body: CodeBody, request: Request,
                      principal: Principal = Depends(requester)) -> dict[str, Any]:
    state = app_state(request)
    await ensure_not_paused(request, principal)
    row = await _own_request(request, principal, request_id)
    if row["status"] != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"This request is {row['status']}.")
    if await consent_store.failed_codes_for_nic(state.db, row["nic_hash"]) >= state.settings.consent_code_failures_per_nic_day:
        # Too many wrong codes for this NIC today, across all organisations: codes are refused, but the
        # request stays open for the patient to approve in the app.
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many wrong codes have been entered for this NIC today. Ask the patient to "
                            "approve in the PharmaLens app, or continue without their record.")
    challenge = await identity.get_challenge(state.db, row["otp_challenge_id"])
    outcome = await check_code(request, challenge, body.code)
    if outcome != "ok" or row["patient_id"] is None:
        if outcome == "locked":
            await consent_store.set_request_outcome(state.db, request_id, "locked")
        await audit(request, principal, "consent.code_rejected", patient_id=row["patient_id"],
                    after={"request_id": request_id, "outcome": outcome if row["patient_id"] else "wrong"})
        raise code_error(outcome if outcome != "ok" else "wrong")
    grant_id = await grant_from_request(request, row, method="otp")
    await audit(request, principal, "consent.granted", patient_id=row["patient_id"], consent_grant_id=grant_id,
                after={"request_id": request_id, "via": "otp", "scope": row["scope"]})
    return await _approved_reply(request, await consent_store.get_request(state.db, request_id))


async def grant_from_request(request: Request, row: dict, *, method: str, scope: list[str] | None = None,
                             hours: int | None = None) -> str:
    """Turn a pending request into a grant (by code or in the app) and tell the patient."""
    state = app_state(request)
    grant_id = security.new_id("cg")
    scope = scope or list(row["scope"])
    hours = hours or row["duration_hours"]
    await consent_store.create_grant(state.db, grant_id=grant_id, patient_id=row["patient_id"],
                                     organisation_id=row["organisation_id"], purpose=row["purpose"], scope=scope,
                                     method=method, hours=hours, request_id=row["request_id"])
    if not await consent_store.set_request_outcome(state.db, row["request_id"], "approved", via=method,
                                                   grant_id=grant_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "This request was already decided.")
    patient = await repo.get_patient_identity(state.db, row["patient_id"])
    if patient and patient["email"]:
        state.notifier.email(
            patient["email"], "You gave access to your health record",
            f"{row['organisation_name']} can now see your {describe_scope(scope)} for {hours} hours. "
            "You can stop this at any time in the PharmaLens app, under Access.")
    return grant_id


@router.post("/{request_id}/cancel")
async def cancel_request(request_id: str, request: Request, principal: Principal = Depends(requester)) -> dict[str, str]:
    row = await _own_request(request, principal, request_id)
    if row["status"] == "pending":
        await consent_store.set_request_outcome(app_state(request).db, request_id, "cancelled")
        await audit(request, principal, "consent.cancelled", patient_id=row["patient_id"],
                    after={"request_id": request_id})
    return {"status": "cancelled" if row["status"] == "pending" else row["status"]}


@router.get("/demo/patients")
async def demo_patients(request: Request, principal: Principal = Depends(requester)) -> list[dict[str, str]]:
    """The synthetic fixture patients and their made-up NICs, for the demo organisation only."""
    from ...store.seed import DEMO_ORGANISATIONS, demo_nics

    settings = app_state(request).settings
    if not settings.seed_demo or principal.organisation_id not in DEMO_ORGANISATIONS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not available.")
    return demo_nics(settings.data_dir)
