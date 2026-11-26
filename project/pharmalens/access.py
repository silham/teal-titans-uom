"""The single gate for patient records.

Every read or write of a patient's clinical record goes through this module. It
checks for a consent grant in force for the organisation and purpose, keeps to the
granted scope, and writes the audit row. Nothing else may call the unchecked
loader in `store.repo` (tests/test_access.py enforces this).

Without a grant the caller gets an "unknown" context: the screening still runs and
the rules turn the gaps into "requires review" findings, so the pharmacy flow never
blocks on consent and never sees what it was not given.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from .contracts.audit import AuditEvent
from .contracts.patient import ActiveMedication, Allergy, PatientContext
from .store import consent as consent_store
from .store import repo
from .store.db import Database

SCOPES = ("allergies", "active_medications", "vitals", "history", "past_prescriptions")
DISPENSE_SCOPE = ["allergies", "active_medications"]
UNIDENTIFIED = "unidentified"
ADMIN_REASON_MIN = 15


class AccessDenied(Exception):
    pass


@dataclass
class Access:
    context: PatientContext
    status: Literal["granted", "no_consent", "unidentified"]
    grant_id: str | None = None
    scope: list[str] = field(default_factory=list)

    def snapshot(self) -> dict[str, Any]:
        return {**self.context.model_dump(mode="json"), "access": self.status, "scope": self.scope}


def unknown_context(patient_id: str | None = None) -> PatientContext:
    return PatientContext(patient_id=patient_id or UNIDENTIFIED)


def _age(born: date | None, stored_age: int | None) -> int | None:
    if born is None:
        return stored_age
    today = date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def _context(record: dict, scope: list[str]) -> PatientContext:
    return PatientContext(
        patient_id=record["patient_id"],
        name=record["name"],
        age=_age(record.get("date_of_birth"), record.get("age")),
        sex=record.get("sex"),
        allergies=([Allergy(**a) for a in record["allergies"]] if record["allergies_known"] else None)
        if "allergies" in scope else None,
        active_medications=([ActiveMedication(**m) for m in record["active_medications"]]
                            if record["medications_known"] else None)
        if "active_medications" in scope else None,
        weight_kg=float(record["weight_kg"]) if "vitals" in scope and record.get("weight_kg") is not None else None,
        height_cm=float(record["height_cm"]) if "vitals" in scope and record.get("height_cm") is not None else None,
        blood_type=record.get("blood_type") if "vitals" in scope else None,
    )


async def _audit(db: Database, actor: dict[str, str], action: str, *, patient_id: str | None,
                 organisation_id: str | None, grant_id: str | None = None, prescription_id: str | None = None,
                 **extra: Any) -> None:
    await repo.audit(db, AuditEvent(
        actor_id=actor["id"], actor_role=actor["role"], action=action, patient_id=patient_id,
        organisation_id=organisation_id or None, consent_grant_id=grant_id, prescription_id=prescription_id,
        **extra,
    ))


async def read_patient(
    db: Database, actor: dict[str, str], patient_id: str | None, *, organisation_id: str, purpose: str,
    grant_id: str | None = None, prescription_id: str | None = None,
) -> Access:
    """What `organisation_id` may see of this patient for `purpose`, audited."""
    if not patient_id:
        return Access(context=unknown_context(), status="unidentified")
    grant = await consent_store.live_grant(db, patient_id, organisation_id, purpose, grant_id)
    if grant is None:
        await _audit(db, actor, "patient.read_refused", patient_id=patient_id, organisation_id=organisation_id,
                     grant_id=grant_id, prescription_id=prescription_id,
                     note="No consent in force for this organisation and purpose.", after={"purpose": purpose})
        return Access(context=unknown_context(patient_id), status="no_consent")
    record = await repo.load_patient_record_unchecked(db, patient_id)
    if record is None:
        return Access(context=unknown_context(patient_id), status="no_consent")
    scope = list(grant["scope"])
    await _audit(db, actor, "patient.read", patient_id=patient_id, organisation_id=organisation_id,
                 grant_id=grant["grant_id"], prescription_id=prescription_id,
                 after={"purpose": purpose, "scope": scope})
    return Access(context=_context(record, scope), status="granted", grant_id=grant["grant_id"], scope=scope)


class AlreadyRecorded(AccessDenied):
    """The record already holds this information; a counter report must not replace it."""


async def _writable_grant(db: Database, patient_id: str, organisation_id: str, scope_item: str,
                          grant_id: str | None) -> dict:
    """A grant that lets this organisation fill in a part of the record that is still unknown.

    Until profile entries with provenance exist (phase 2), a pharmacy may only fill a gap: it may not
    replace what the record already says, or one pharmacy could erase an allergy for everyone."""
    grant = await consent_store.live_grant(db, patient_id, organisation_id, None, grant_id)
    if grant is None or scope_item not in grant["scope"]:
        raise AccessDenied(f"No consent in force to record {scope_item.replace('_', ' ')} for this patient.")
    record = await repo.load_patient_record_unchecked(db, patient_id)
    known_flag = "allergies_known" if scope_item == "allergies" else "medications_known"
    if record is None or record[known_flag]:
        raise AlreadyRecorded(f"The record already holds {scope_item.replace('_', ' ')}.")
    return grant


async def record_allergies(
    db: Database, actor: dict[str, str], patient_id: str, allergies: list[Allergy], *, organisation_id: str,
    grant_id: str | None = None, prescription_id: str | None = None,
) -> None:
    grant = await _writable_grant(db, patient_id, organisation_id, "allergies", grant_id)
    await repo.set_allergies(db, patient_id, allergies)
    await _audit(db, actor, "patient.allergies_recorded", patient_id=patient_id, organisation_id=organisation_id,
                 grant_id=grant["grant_id"], prescription_id=prescription_id, entity=f"patient:{patient_id}",
                 after={"allergies": [a.substance for a in allergies]})


async def record_active_medications(
    db: Database, actor: dict[str, str], patient_id: str, meds: list[ActiveMedication], *, organisation_id: str,
    grant_id: str | None = None, prescription_id: str | None = None,
) -> None:
    grant = await _writable_grant(db, patient_id, organisation_id, "active_medications", grant_id)
    await repo.set_active_medications(db, patient_id, meds)
    await _audit(db, actor, "patient.medications_recorded", patient_id=patient_id, organisation_id=organisation_id,
                 grant_id=grant["grant_id"], prescription_id=prescription_id, entity=f"patient:{patient_id}",
                 after={"medications": [m.name for m in meds]})


async def read_own_record(db: Database, patient_id: str) -> PatientContext | None:
    """A patient reading their own record: everything, no grant needed."""
    record = await repo.load_patient_record_unchecked(db, patient_id)
    return _context(record, list(SCOPES)) if record else None


async def admin_open_record(db: Database, admin: dict[str, str], patient_id: str, reason: str) -> PatientContext:
    """An administrator opening a clinical record: needs a stated reason, is audited, and the patient is told
    (the caller sends the notice)."""
    if len((reason or "").strip()) < ADMIN_REASON_MIN:
        raise AccessDenied(f"Give the reason for opening this record (at least {ADMIN_REASON_MIN} characters).")
    record = await repo.load_patient_record_unchecked(db, patient_id)
    if record is None:
        raise AccessDenied("Patient not found.")
    await _audit(db, admin, "patient.admin_opened", patient_id=patient_id, organisation_id=None,
                 note=reason.strip())
    return _context(record, list(SCOPES))
