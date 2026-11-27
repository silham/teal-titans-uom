"""Patient records as a pharmacy or clinic sees them, under consent.

There is no way to browse patients: the list holds only patients who have given this organisation
consent that is still in force, and every read goes through `pharmalens.access` (audited, scope-limited).
A pharmacy reads for dispensing, a clinic for consultation.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from ... import access
from ...notify import patients as patient_notice
from ..auth import Principal, require_member
from ..common import app_state, unpaused
from .me import entry_error

router = APIRouter(prefix="/api/records", tags=["records"])

member = unpaused(require_member("staff", "pharmacist", "doctor"))


def _purpose(principal: Principal) -> str:
    """A clinic's doctors read for consultation and need a verified registration; a pharmacy reads for
    dispensing (counter staff included, as for consent requests)."""
    if principal.organisation_kind == "clinic":
        if not principal.licensed_for("doctor"):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your doctor registration has not been verified yet.")
        return "consult"
    clinical = {"pharmacist", "doctor"} & set(principal.roles)
    if clinical and "staff" not in principal.roles and not any(principal.licensed_for(r) for r in clinical):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your professional registration has not been verified yet.")
    return "dispense"


def _source(principal: Principal) -> Literal["doctor", "pharmacy"]:
    return "doctor" if principal.organisation_kind == "clinic" else "pharmacy"


@router.get("")
async def consented_patients(request: Request, principal: Principal = Depends(member)) -> list[dict[str, Any]]:
    """Patients with consent in force for this organisation, newest first."""
    purpose = _purpose(principal)
    return await app_state(request).db.fetch_all(
        """SELECT DISTINCT ON (g.patient_id) g.patient_id, p.name, g.grant_id, g.purpose, g.scope, g.expires_at,
                  g.created_at, g.method
           FROM consent_grants g JOIN patients p USING (patient_id)
           WHERE g.organisation_id = %s AND g.purpose = %s AND g.revoked_at IS NULL AND g.expires_at > now()
           ORDER BY g.patient_id, g.created_at DESC""",
        (principal.organisation_id, purpose),
    )


@router.get("/{patient_id}")
async def read_record(patient_id: str, request: Request, principal: Principal = Depends(member)) -> dict[str, Any]:
    result = await access.read_patient(app_state(request).db, principal.actor, patient_id,
                                       organisation_id=principal.organisation_id, purpose=_purpose(principal),
                                       include_dispensed=True)
    if result.status != "granted":  # the same answer whether or not the patient exists
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No consent on record for this patient.")
    grant = await app_state(request).db.fetch_one(
        "SELECT grant_id, purpose, scope, expires_at, method FROM consent_grants WHERE grant_id = %s",
        (result.grant_id,))
    return {"patient": result.context.model_dump(mode="json"), "entries": result.entries,
            "dispensed": result.dispensed, "grant": grant,
            "can": {"add": access.PHARMACY_KINDS if _source(principal) == "pharmacy"
                    else [k for k, scope in access.KIND_SCOPE.items() if scope in result.scope],
                    "end": _source(principal) == "doctor"}}


class NewEntry(BaseModel):
    kind: Literal["allergy", "medication", "condition", "vital", "no_known_allergies", "no_current_medications"]
    body: dict[str, Any] = Field(default_factory=dict)


@router.post("/{patient_id}/entries", status_code=status.HTTP_201_CREATED)
async def add_entry(patient_id: str, body: NewEntry, request: Request,
                    principal: Principal = Depends(member)) -> dict[str, str]:
    state = app_state(request)
    try:
        entry_id = await access.professional_add_entry(
            state.db, principal.actor, patient_id, body.kind, body.body, organisation_id=principal.organisation_id,
            purpose=_purpose(principal), source=_source(principal))
    except (ValueError, access.Contradiction, access.AccessDenied, access.AlreadyRecorded) as exc:
        if isinstance(exc, access.AccessDenied) and str(exc).startswith("No consent"):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No consent on record for this patient.") from exc
        raise entry_error(exc) from exc
    await patient_notice.tell_patient(
        state.db, state.notifier, patient_id, f"{principal.organisation_name} added to your health record",
        f"{principal.organisation_name} ({principal.display_name}) added "
        f"{patient_notice.describe_kinds([body.kind])} to your health record.")
    return {"entry_id": entry_id}


class EndEntry(BaseModel):
    reason: str = Field(max_length=300)


@router.post("/{patient_id}/entries/{entry_id}/end")
async def end_entry(patient_id: str, entry_id: str, body: EndEntry, request: Request,
                    principal: Principal = Depends(member)) -> dict[str, str]:
    """Only a doctor, with consultation consent covering the entry, and a clinical reason."""
    state = app_state(request)
    if _source(principal) != "doctor":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a doctor can remove an entry from a patient's record.")
    try:
        entry = await access.doctor_end_entry(state.db, principal.actor, patient_id, entry_id, body.reason,
                                              organisation_id=principal.organisation_id)
    except (LookupError, access.AccessDenied) as exc:
        if isinstance(exc, access.AccessDenied) and str(exc).startswith("No consent"):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No consent on record for this patient.") from exc
        raise entry_error(exc) from exc
    await patient_notice.tell_patient(
        state.db, state.notifier, patient_id, f"{principal.organisation_name} changed your health record",
        f"{principal.organisation_name} ({principal.display_name}) removed "
        f"{patient_notice.describe_kinds([entry['kind']])} from your current record, giving a reason. "
        "The entry is kept in your history.")
    return {"status": "ended"}
