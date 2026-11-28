"""E-prescriptions. A clinic's doctors write and sign them; a pharmacy redeems the one-time code the patient
shows and starts an ordinary review from it (see `prescriptions.create_prescription`).

What each side sees:
- The clinic: everything it wrote, including what screening found when it was written, and each pharmacist's
  decision (action, reason codes, note, pharmacy and time).
- A pharmacy that redeemed a code: what a paper prescription shows (patient name, doctor, clinic, lines, note),
  never the doctor's screening or the patient's record. Redeeming asks the patient for dispensing consent as a
  scanned patient code does; it grants no access by itself.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from ... import access, eprescribing, security
from ...extraction.typed import MAX_LINES, TypedItem
from ...kb.loader import KnowledgeBase
from ...store import erx as erx_store
from ...store import repo
from ..auth import Principal, require_member
from ..common import app_state, audit, ensure_not_paused
from .consent import check_requester, open_consent_request

router = APIRouter(prefix="/api/erx", tags=["e-prescriptions"])

doctor = require_member("doctor", licence=True)
pharmacy_member = require_member("staff", "pharmacist")

QR_PREFIX = "pharmalens:erx:"
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"  # no 0/O, 1/I/L or U, so it is easy to read out
CODE_LENGTH = 10
NOT_REDEEMABLE = "This code has expired or was already used. Ask the patient to show a new one."


def _clinic(principal: Principal) -> None:
    if principal.organisation_kind != "clinic":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a clinic's doctors write e-prescriptions.")


def _pharmacy(principal: Principal) -> None:
    if principal.organisation_kind != "pharmacy":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a pharmacy fills e-prescriptions.")


def new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def normalise_code(raw: str) -> str:
    code = raw.strip().removeprefix(QR_PREFIX)
    return "".join(ch for ch in code.upper() if ch.isalnum())


def display_code(code: str) -> str:
    return f"{code[:5]}-{code[5:]}"


def public_lines(items: list[dict]) -> list[dict]:
    keys = ("line_no", "drug_name", "strength", "form", "dose", "frequency", "duration", "as_needed")
    return [{k: line.get(k) for k in keys} for line in items]


def clinic_view(row: dict, outcomes: list[dict] | None = None) -> dict[str, Any]:
    out = {k: row[k] for k in ("e_prescription_id", "doctor_id", "doctor_name", "licence_number", "patient_id",
                               "patient_name", "items", "note", "screening", "acknowledgements", "kb_version",
                               "issued_at", "expires_at", "state", "filled_at", "filled_by_name", "cancelled_at",
                               "cancel_reason")}
    out["clinic_name"] = row["clinic_name"]
    if outcomes is not None:
        out["outcomes"] = outcomes
    return out


def pharmacy_view(row: dict) -> dict[str, Any]:
    return {"e_prescription_id": row["e_prescription_id"], "patient_name": row["patient_name"],
            "doctor_name": row["doctor_name"], "licence_number": row["licence_number"],
            "clinic_name": row["clinic_name"], "issued_at": row["issued_at"], "expires_at": row["expires_at"],
            "state": row["state"], "items": public_lines(row["items"]), "note": row["note"]}


def patient_view(row: dict) -> dict[str, Any]:
    return {"e_prescription_id": row["e_prescription_id"], "doctor_name": row["doctor_name"],
            "clinic_name": row["clinic_name"], "issued_at": row["issued_at"], "expires_at": row["expires_at"],
            "state": row["state"], "items": public_lines(row["items"]), "note": row["note"],
            "filled_at": row["filled_at"], "filled_by_name": row["filled_by_name"],
            "cancel_reason": row["cancel_reason"]}


# --- writing (doctors) ---------------------------------------------------------------------------------------

class Draft(BaseModel):
    patient_id: str = Field(min_length=1, max_length=64)
    items: list[TypedItem] = Field(min_length=1, max_length=MAX_LINES)


class Acknowledgement(BaseModel):
    finding_id: str = Field(max_length=64)
    reason: str = Field(max_length=500)


class Signing(Draft):
    note: str | None = Field(default=None, max_length=500)
    valid_days: int | None = Field(default=None, ge=1)
    acknowledgements: list[Acknowledgement] = Field(default_factory=list)


async def _screen(request: Request, principal: Principal, draft: Draft, kb: KnowledgeBase):
    state = app_state(request)
    await ensure_not_paused(request, principal)
    try:
        return await eprescribing.screen_draft(state.db, kb, principal.actor, patient_id=draft.patient_id,
                                               organisation_id=principal.organisation_id, items=draft.items)
    except access.AccessDenied as exc:  # the same answer whether or not the patient exists
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No consultation consent on record for this patient.") from exc


@router.post("/check")
async def check(draft: Draft, request: Request, principal: Principal = Depends(doctor)) -> dict[str, Any]:
    """Check a draft: what must change before it can be signed, and what screening finds against the record as
    this clinic's consultation consent shows it. Nothing is stored."""
    _clinic(principal)
    kb = app_state(request).kb
    result, screened = await _screen(request, principal, draft, kb)
    findings = screened.screening.findings
    return {"problems": eprescribing.line_problems(draft.items, kb),
            "screening": screened.screening.model_dump(mode="json"),
            "needs_acknowledgement": [f.finding_id for f in eprescribing.needs_acknowledgement(findings)],
            "record_scope": result.scope}


@router.post("", status_code=status.HTTP_201_CREATED)
async def sign(body: Signing, request: Request, principal: Principal = Depends(doctor)) -> dict[str, Any]:
    """Sign and issue. The lines are checked and screened again here; what the page showed is not trusted."""
    _clinic(principal)
    state, settings = app_state(request), app_state(request).settings
    kb = state.kb  # one version for the whole signing, even if the knowledge base is reloaded meanwhile
    problems = eprescribing.line_problems(body.items, kb)
    if problems:
        raise HTTPException(422, {"message": "Some lines need changes before they can be signed.", "problems": problems})
    days = body.valid_days or settings.erx_valid_days
    if days > settings.erx_valid_days_max:
        raise HTTPException(422, f"An e-prescription can be valid for at most {settings.erx_valid_days_max} days.")
    result, screened = await _screen(request, principal, body, kb)
    findings = screened.screening.findings
    given = {a.finding_id: a.reason for a in body.acknowledgements}
    ack_problems = eprescribing.acknowledgement_problems(findings, given)
    if ack_problems:
        raise HTTPException(422, {"message": "Some alerts need your reason before you sign.", "problems":
                                  [{"message": p} for p in ack_problems]})
    licence = await state.db.fetch_one(
        """SELECT number FROM professional_licences WHERE account_id = %s AND kind = 'doctor' AND status = 'verified'
           ORDER BY reviewed_at DESC NULLS LAST LIMIT 1""", (principal.account_id,))
    if licence is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your doctor registration has not been verified yet.")

    erx_id = security.new_id("erx")
    issued = datetime.now(timezone.utc).replace(microsecond=0)
    expires = issued + timedelta(days=days)
    lines = eprescribing.signed_lines(body.items, kb)
    note = (body.note or "").strip() or None
    content = eprescribing.signed_content(
        e_prescription_id=erx_id, organisation_id=principal.organisation_id, doctor_id=principal.account_id,
        doctor_name=principal.display_name, licence_number=licence["number"], patient_id=body.patient_id,
        items=lines, note=note, issued_at=issued, expires_at=expires)
    digest = eprescribing.content_hash(content)
    high_risk = {f.finding_id for f in eprescribing.needs_acknowledgement(findings)}
    acknowledgements = [{"finding_id": fid, "reason": given[fid].strip()} for fid in sorted(high_risk)]
    await erx_store.create(
        state.db, e_prescription_id=erx_id, organisation_id=principal.organisation_id, doctor_id=principal.account_id,
        doctor_name=principal.display_name, licence_number=licence["number"], patient_id=body.patient_id,
        consent_grant_id=result.grant_id, items=lines, note=note,
        screening=screened.screening.model_dump(mode="json"), acknowledgements=acknowledgements,
        kb_version=kb.version, content_hash=digest, seal=eprescribing.seal(settings.erx_signing_key, digest),
        issued_at=issued, expires_at=expires)
    await audit(request, principal, "erx.issued", patient_id=body.patient_id, consent_grant_id=result.grant_id,
                entity=f"erx:{erx_id}", kb_version=kb.version,
                after={"lines": len(lines), "outcome": screened.screening.outcome,
                       "alerts_acknowledged": len(acknowledgements), "valid_days": days})
    patient = await repo.get_patient_identity(state.db, body.patient_id)
    if patient and patient["account_status"] == "active":
        # No medicine names: a notification is not a safe place for health details.
        if patient["account_id"]:
            state.notifier.push(state.db, patient["account_id"], f"{principal.display_name} wrote you a prescription",
                                "Open PharmaLens to show it at a pharmacy.",
                                {"type": "e_prescription", "e_prescription_id": erx_id})
        if patient["email"]:
            state.notifier.email(
                patient["email"], f"{principal.display_name} wrote you a prescription",
                f"{principal.display_name} at {principal.organisation_name} wrote you a prescription in PharmaLens. "
                f"It can be filled once, at any pharmacy that uses PharmaLens, until {expires:%d %B %Y}.\n\n"
                "At the pharmacy, open the PharmaLens app and show the prescription's code.")
    return clinic_view(await erx_store.get(state.db, erx_id), [])


@router.get("")
async def clinic_list(request: Request, principal: Principal = Depends(doctor)) -> list[dict[str, Any]]:
    _clinic(principal)
    rows = await erx_store.for_clinic(app_state(request).db, principal.organisation_id)
    return [{**row, "items": public_lines(row["items"])} for row in rows]


async def _clinic_erx(request: Request, principal: Principal, erx_id: str) -> dict:
    _clinic(principal)
    row = await erx_store.get(app_state(request).db, erx_id)
    if row is None or row["organisation_id"] != principal.organisation_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "E-prescription not found.")
    return row


@router.get("/{erx_id}")
async def clinic_detail(erx_id: str, request: Request, principal: Principal = Depends(doctor)) -> dict[str, Any]:
    db = app_state(request).db
    row = await _clinic_erx(request, principal, erx_id)
    outcomes = await erx_store.outcomes(db, erx_id)
    if principal.account_id == row["doctor_id"]:
        await erx_store.mark_outcomes_seen(db, erx_id)
    return {**clinic_view(row, outcomes),
            "intact": eprescribing.intact(app_state(request).settings.erx_signing_key, row),
            "can": {"cancel": row["state"] == "issued" and principal.account_id == row["doctor_id"]}}


class CancelBody(BaseModel):
    reason: str = Field(min_length=access.END_REASON_MIN, max_length=500)


@router.post("/{erx_id}/cancel")
async def cancel(erx_id: str, body: CancelBody, request: Request, principal: Principal = Depends(doctor)) -> dict:
    """Only the doctor who wrote it, and only before it is filled."""
    state = app_state(request)
    row = await _clinic_erx(request, principal, erx_id)
    if principal.account_id != row["doctor_id"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the doctor who wrote it can cancel it.")
    cancelled = await erx_store.cancel(state.db, erx_id, by=principal.account_id, reason=body.reason.strip())
    if cancelled is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This e-prescription is {row['state']}; it cannot be cancelled.")
    await audit(request, principal, "erx.cancelled", patient_id=row["patient_id"], entity=f"erx:{erx_id}",
                note=body.reason.strip())
    patient = await repo.get_patient_identity(state.db, row["patient_id"])
    if patient and patient["account_status"] == "active" and patient["account_id"]:
        state.notifier.push(state.db, patient["account_id"], f"{row['doctor_name']} cancelled a prescription",
                            "Open PharmaLens to see why.", {"type": "e_prescription", "e_prescription_id": erx_id})
    return {"status": "cancelled"}


# --- redeeming (pharmacies) --------------------------------------------------------------------------------------

async def _failures_in_last_hour(request: Request, *, actor_id: str | None = None,
                                 organisation_id: str | None = None) -> int:
    column, value = ("actor_id", actor_id) if actor_id else ("organisation_id", organisation_id)
    row = await app_state(request).db.fetch_one(
        f"""SELECT count(*) AS n FROM audit_log WHERE action = 'erx.code_refused' AND {column} = %s
            AND at > now() - interval '1 hour'""", (value,))
    return row["n"]


async def redeem_code(request: Request, member: Principal, raw_code: str, *, via: str) -> tuple[dict, dict | None]:
    """Use a patient's one-time code: returns the e-prescription as the pharmacy may see it, and the consent
    request sent to the patient (None if one could not be sent). Shared by the web and the scanner phone."""
    state, settings = app_state(request), app_state(request).settings
    _pharmacy(member)
    check_requester(member, "dispense")
    await ensure_not_paused(request, member)
    if await _failures_in_last_hour(request, actor_id=member.account_id) >= settings.erx_code_failures_per_member_hour \
            or await _failures_in_last_hour(request, organisation_id=member.organisation_id) \
            >= settings.erx_code_failures_per_org_hour:
        await audit(request, member, "erx.rate_limited")
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Too many codes that did not work. Wait a while, or ask the patient for their NIC.")
    code = normalise_code(raw_code)
    erx_id = None
    if len(code) == CODE_LENGTH:
        erx_id = await erx_store.claim_code(state.db, security.token_hash(code), member.organisation_id)
    row = await erx_store.get(state.db, erx_id) if erx_id else None
    if row is None:
        await audit(request, member, "erx.code_refused", after={"via": via})
        raise HTTPException(status.HTTP_400_BAD_REQUEST, NOT_REDEEMABLE)
    if not eprescribing.intact(settings.erx_signing_key, row):
        await audit(request, member, "erx.integrity_failed", entity=f"erx:{erx_id}", patient_id=row["patient_id"])
        raise HTTPException(status.HTTP_409_CONFLICT, "This e-prescription failed its integrity check. Do not dispense "
                                                      "from it; contact the prescriber.")
    if row["state"] != "issued":
        await audit(request, member, "erx.redeem_refused", entity=f"erx:{erx_id}", after={"state": row["state"]})
        word = {"filled": "has already been filled", "cancelled": "was cancelled by the doctor",
                "expired": "has expired"}[row["state"]]
        raise HTTPException(status.HTTP_409_CONFLICT, f"This e-prescription {word}.")

    consent_reply = None
    patient = await repo.find_patient_for_consent(state.db, row["patient_id"])
    if patient is not None and patient["nic_hash"]:
        try:
            consent_reply = await open_consent_request(
                request, member, nic_hash=patient["nic_hash"], patient=patient, purpose="dispense",
                scope=list(access.DISPENSE_SCOPE), hours=settings.dispense_grant_hours, started_via="e_prescription")
        except HTTPException as exc:
            if exc.status_code != status.HTTP_429_TOO_MANY_REQUESTS:
                raise  # too many requests: the review can still go ahead without the record
    await erx_store.redeem(state.db, redemption_id=security.new_id("erd"), e_prescription_id=erx_id,
                           organisation_id=member.organisation_id, account_id=member.account_id, via=via,
                           consent_request_id=consent_reply["request_id"] if consent_reply else None,
                           hours=settings.erx_redemption_hours)
    await audit(request, member, "erx.redeemed", entity=f"erx:{erx_id}", patient_id=row["patient_id"],
                after={"via": via, "consent_request": consent_reply["request_id"] if consent_reply else None})
    return pharmacy_view(row), consent_reply


class RedeemBody(BaseModel):
    code: str = Field(min_length=6, max_length=200)


@router.post("/redeem")
async def redeem(body: RedeemBody, request: Request, member: Principal = Depends(pharmacy_member)) -> dict[str, Any]:
    """The code the patient shows (typed, or the QR's text). Works once."""
    view, consent_reply = await redeem_code(request, member, body.code, via="typed")
    return {"e_prescription": view, "consent_request": consent_reply}


@router.get("/redeemed/{erx_id}")
async def redeemed(erx_id: str, request: Request, member: Principal = Depends(pharmacy_member)) -> dict[str, Any]:
    """An e-prescription this pharmacy redeemed recently (for example from its scanner phone)."""
    _pharmacy(member)
    db = app_state(request).db
    redemption = await erx_store.live_redemption(db, erx_id, member.organisation_id)
    row = await erx_store.get(db, erx_id) if redemption else None
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "E-prescription not found. Ask the patient to show its code again.")
    return {"e_prescription": pharmacy_view(row), "consent_request_id": redemption["consent_request_id"]}
