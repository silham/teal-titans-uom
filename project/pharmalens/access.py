"""The single gate for patient records.

Every read or write of a patient's clinical record goes through this module. It
checks for a consent grant in force for the organisation and purpose, keeps to the
granted scope, and writes the audit row. Nothing else may use the unchecked loader
in `store.repo` or the entry store in `store.record` (tests/test_access.py enforces this).

Without a grant the caller gets an "unknown" context: the screening still runs and
the rules turn the gaps into "requires review" findings, so the pharmacy flow never
blocks on consent and never sees what it was not given.

The record is a list of entries, each saying who added it. Who may change what:

- Anyone with consent covering a part of the record may add to it. Nothing a pharmacy
  does can remove or replace an entry, so a pharmacy can never reduce what screening sees.
- The patient may end their own entries and mark any medicine as no longer taken. Other
  people's allergies and conditions they dispute instead; a disputed entry still counts.
- A doctor with consultation consent may end any entry in scope, with a reason.
- Every addition or ending by someone other than the patient is audited and the patient is told.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from .contracts.audit import AuditEvent
from .contracts.patient import ActiveMedication, Allergy, Condition, PatientContext
from .security import new_id
from .store import consent as consent_store
from .store import monitoring as monitoring_store
from .store import record, repo
from .store.db import Database

SCOPES = ("allergies", "active_medications", "vitals", "history", "past_prescriptions")
DISPENSE_SCOPE = ["allergies", "active_medications", "history"]
UNIDENTIFIED = "unidentified"
ADMIN_REASON_MIN = 15
END_REASON_MIN = 10
KIND_SCOPE = {"allergy": "allergies", "no_known_allergies": "allergies",
              "medication": "active_medications", "no_current_medications": "active_medications",
              "condition": "history", "vital": "vitals"}
PHARMACY_KINDS = ("allergy", "medication")  # additions only add caution
BLOOD_TYPES = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")
Contradiction = record.Contradiction


class AccessDenied(Exception):
    pass


class AlreadyRecorded(Exception):
    """The record already lists this item."""


@dataclass
class Access:
    context: PatientContext
    status: Literal["granted", "no_consent", "unidentified", "paused"]
    grant_id: str | None = None
    scope: list[str] = field(default_factory=list)
    entries: list[dict[str, Any]] = field(default_factory=list)  # the current entries in scope, for display
    dispensed: list[dict[str, Any]] | None = None  # with the past_prescriptions scope, on request

    def snapshot(self) -> dict[str, Any]:
        return {**self.context.model_dump(mode="json"), "access": self.status, "scope": self.scope,
                "entries": self.entries}


def unknown_context(patient_id: str | None = None) -> PatientContext:
    return PatientContext(patient_id=patient_id or UNIDENTIFIED)


# --- building the record from entries ------------------------------------------------

def _age(born: date | None, stored_age: int | None) -> int | None:
    if born is None:
        return stored_age
    today = date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def _norm(text: Any) -> str:
    return " ".join(str(text or "").lower().split())


def same_item(kind: str, body: dict[str, Any]) -> tuple[str, ...]:
    """What makes two allergies, medicines or conditions the same item."""
    if kind == "allergy":
        return (_norm(body.get("substance")),)
    if kind == "condition":
        return (_norm(body.get("name")),)
    return (_norm(body.get("name")), _norm(body.get("strength")))


async def _refuse_duplicate(db: Database, patient_id: str, kind: str, body: dict[str, Any]) -> None:
    if kind not in ("allergy", "medication", "condition"):
        return
    row = await repo.load_patient_record_unchecked(db, patient_id)
    if row and any(e["kind"] == kind and same_item(kind, e["body"]) == same_item(kind, body) for e in row["entries"]):
        raise AlreadyRecorded("This is already in the record.")


def _items(entries: list[dict], kind: str, model: type[BaseModel]) -> list:
    seen, out = set(), []
    for entry in entries:
        if entry["kind"] != kind:
            continue
        key = same_item(kind, entry["body"]) if kind in ("allergy", "medication") else (entry["entry_id"],)
        if key in seen:
            continue
        seen.add(key)
        try:
            out.append(model(**{k: v for k, v in entry["body"].items() if k in model.model_fields}))
        except ValidationError:  # written outside clean_body; never break a read over one entry
            continue
    return out


def _context(row: dict, entries: list[dict], scope: list[str]) -> PatientContext:
    kinds = {e["kind"] for e in entries}

    def listed(kind: str, none_kind: str | None, model: type[BaseModel]) -> list | None:
        items = _items(entries, kind, model)
        if items:
            return items
        return [] if none_kind in kinds else None

    vitals: dict[str, Any] = {}
    for entry in entries:  # oldest first: the latest measurement wins
        if entry["kind"] == "vital":
            vitals[entry["body"]["measure"]] = entry["body"]["value"]
    vitals_in = "vitals" in scope
    return PatientContext(
        patient_id=row["patient_id"],
        name=row["name"],
        age=_age(row.get("date_of_birth"), row.get("age")),
        sex=row.get("sex"),
        allergies=listed("allergy", "no_known_allergies", Allergy) if "allergies" in scope else None,
        active_medications=listed("medication", "no_current_medications", ActiveMedication)
        if "active_medications" in scope else None,
        weight_kg=float(vitals["weight_kg"]) if vitals_in and vitals.get("weight_kg") is not None else None,
        height_cm=float(vitals["height_cm"]) if vitals_in and vitals.get("height_cm") is not None else None,
        blood_type=vitals.get("blood_type") if vitals_in else None,
        # Unlike allergies there is no "none" statement: with history shared, no entries means none recorded.
        conditions=_items(entries, "condition", Condition) if "history" in scope else None,
    )


def _in_scope(entries: list[dict], scope: list[str]) -> list[dict]:
    return [e for e in entries if KIND_SCOPE[e["kind"]] in scope]


def _iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


def display_entry(entry: dict, viewer_organisation: str | None) -> dict[str, Any]:
    """An entry as a pharmacy or clinic sees it: the kind of source, never which other organisation or person
    added it (that would reveal where else the patient goes)."""
    return {
        "entry_id": entry["entry_id"], "kind": entry["kind"], "body": entry["body"], "source": entry["source"],
        "origin": entry["origin"], "created_at": _iso(entry["created_at"]), "valid_until": _iso(entry["valid_until"]),
        "own_organisation": bool(viewer_organisation) and entry["organisation_id"] == viewer_organisation,
        "disputed": entry["disputed_at"] is not None, "dispute_note": entry["dispute_note"],
    }


def _display_dispense(row: dict, viewer_organisation: str | None) -> dict[str, Any]:
    own = row["organisation_id"] == viewer_organisation
    return {"dispense_id": row["dispense_id"], "created_at": _iso(row["created_at"]), "items": row["items"],
            "own_organisation": own, "organisation_name": row["organisation_name"] if own else None,
            "prescription_id": row["prescription_id"] if own else None}


# --- audit ---------------------------------------------------------------------------

async def _audit(db: Database, actor: dict[str, str], action: str, *, patient_id: str | None,
                 organisation_id: str | None, grant_id: str | None = None, prescription_id: str | None = None,
                 **extra: Any) -> None:
    await repo.audit(db, AuditEvent(
        actor_id=actor["id"], actor_role=actor["role"], action=action, patient_id=patient_id,
        organisation_id=organisation_id or None, consent_grant_id=grant_id, prescription_id=prescription_id,
        **extra,
    ))


async def _audit_entry(db: Database, actor: dict[str, str], action: str, entry_id: str, kind: str, *,
                       patient_id: str, organisation_id: str | None = None, grant_id: str | None = None,
                       prescription_id: str | None = None, note: str | None = None,
                       after: dict[str, Any] | None = None) -> None:
    await _audit(db, actor, action, patient_id=patient_id, organisation_id=organisation_id, grant_id=grant_id,
                 prescription_id=prescription_id, entity=f"entry:{entry_id}", note=note,
                 after={"kind": kind, **(after or {})})


# --- reads ---------------------------------------------------------------------------

async def read_patient(
    db: Database, actor: dict[str, str], patient_id: str | None, *, organisation_id: str, purpose: str,
    grant_id: str | None = None, prescription_id: str | None = None, include_dispensed: bool = False,
) -> Access:
    """What `organisation_id` may see of this patient for `purpose`, audited."""
    if not patient_id:
        return Access(context=unknown_context(), status="unidentified")
    if await monitoring_store.live_pause(db, actor["id"], organisation_id):
        # Not counted by any monitoring rule, so a paused member's retries do not feed the rules.
        await _audit(db, actor, "patient.read_paused", patient_id=patient_id, organisation_id=organisation_id,
                     prescription_id=prescription_id, note="This member's access to patient records is paused.",
                     after={"purpose": purpose})
        return Access(context=unknown_context(patient_id), status="paused")
    grant = await consent_store.live_grant(db, patient_id, organisation_id, purpose, grant_id)
    if grant is None:
        await _audit(db, actor, "patient.read_refused", patient_id=patient_id, organisation_id=organisation_id,
                     grant_id=grant_id, prescription_id=prescription_id,
                     note="No consent in force for this organisation and purpose.", after={"purpose": purpose})
        return Access(context=unknown_context(patient_id), status="no_consent")
    row = await repo.load_patient_record_unchecked(db, patient_id)
    if row is None:
        return Access(context=unknown_context(patient_id), status="no_consent")
    scope = list(grant["scope"])
    await _audit(db, actor, "patient.read", patient_id=patient_id, organisation_id=organisation_id,
                 grant_id=grant["grant_id"], prescription_id=prescription_id,
                 after={"purpose": purpose, "scope": scope})
    entries = _in_scope(row["entries"], scope)
    dispensed = None
    if include_dispensed and "past_prescriptions" in scope:
        dispensed = [_display_dispense(d, organisation_id) for d in await record.dispenses_for_patient(db, patient_id)]
    return Access(context=_context(row, entries, scope), status="granted", grant_id=grant["grant_id"], scope=scope,
                  entries=[display_entry(e, organisation_id) for e in entries], dispensed=dispensed)


async def read_own_record(db: Database, patient_id: str) -> PatientContext | None:
    """A patient reading their own record: everything, no grant needed."""
    row = await repo.load_patient_record_unchecked(db, patient_id)
    return _context(row, row["entries"], list(SCOPES)) if row else None


async def own_record_view(db: Database, patient_id: str) -> dict[str, Any]:
    """The patient's own view: every entry with who added it, ended ones included, and what was dispensed."""
    entries = await record.all_entries(db, patient_id)
    return {
        "entries": [{**{k: _iso(v) for k, v in e.items() if k not in ("author_id", "disputed_by", "ended_by")},
                     "own": e["source"] == "patient"} for e in entries],
        "dispensed": [{**{k: _iso(v) for k, v in d.items() if k not in ("pharmacist_id", "consent_grant_id")}}
                      for d in await record.dispenses_for_patient(db, patient_id)],
    }


async def dispense_summary(db: Database, prescription_id: str) -> dict[str, Any] | None:
    """The dispensing record of one of the organisation's own prescriptions (the caller checked ownership)."""
    row = await record.dispense_for_prescription(db, prescription_id)
    if row is None:
        return None
    return {"dispense_id": row["dispense_id"], "created_at": _iso(row["created_at"]), "items": row["items"],
            "decision": row["decision"], "added_to_record": row["added_to_record"]}


async def admin_open_record(db: Database, admin: dict[str, str], patient_id: str, reason: str) -> PatientContext:
    """An administrator opening a clinical record: needs a stated reason, is audited, and the patient is told
    (the caller sends the notice)."""
    if len((reason or "").strip()) < ADMIN_REASON_MIN:
        raise AccessDenied(f"Give the reason for opening this record (at least {ADMIN_REASON_MIN} characters).")
    row = await repo.load_patient_record_unchecked(db, patient_id)
    if row is None:
        raise AccessDenied("Patient not found.")
    await _audit(db, admin, "patient.admin_opened", patient_id=patient_id, organisation_id=None,
                 note=reason.strip())
    return _context(row, row["entries"], list(SCOPES))


# --- entry bodies ----------------------------------------------------------------------

class _Vital(BaseModel):
    measure: Literal["weight_kg", "height_cm", "blood_type"]
    value: float | str

    def check(self) -> None:
        if self.measure == "blood_type":
            if self.value not in BLOOD_TYPES:
                raise ValueError(f"Blood type must be one of {', '.join(BLOOD_TYPES)}.")
            return
        number = float(self.value)
        low, high = (0, 500) if self.measure == "weight_kg" else (20, 260)
        if not low < number < high:
            raise ValueError(f"{'Weight' if self.measure == 'weight_kg' else 'Height'} is out of range.")
        self.value = number


class _Empty(BaseModel):
    pass


_BODY_MODELS: dict[str, type[BaseModel]] = {
    "allergy": Allergy, "medication": ActiveMedication, "condition": Condition, "vital": _Vital,
    "no_known_allergies": _Empty, "no_current_medications": _Empty,
}


class _Limits(BaseModel):
    text: str = Field(max_length=200)


def clean_body(kind: str, body: dict[str, Any]) -> dict[str, Any]:
    """Validate an entry's content for its kind. Raises ValueError with a readable message."""
    model = _BODY_MODELS.get(kind)
    if model is None:
        raise ValueError(f"Unknown entry kind: {kind}.")
    try:
        parsed = model.model_validate(body or {})
        for value in parsed.model_dump().values():
            if isinstance(value, str):
                _Limits(text=value)
    except ValidationError as exc:
        raise ValueError(f"Check the {kind.replace('_', ' ')} details.") from exc
    if isinstance(parsed, _Vital):
        parsed.check()
    cleaned = {k: (v.strip() if isinstance(v, str) else v) for k, v in parsed.model_dump(exclude_none=True).items()}
    for required in ("substance", "name"):
        if required in model.model_fields and not cleaned.get(required):
            raise ValueError(f"Give the {'substance' if required == 'substance' else 'name'}.")
    return cleaned


def _stable_id(*parts: str) -> str:
    """The same entry id when a graph node re-runs."""
    return "pe_" + hashlib.sha256("|".join(parts).encode()).hexdigest()[:24]


async def _write_grant(db: Database, actor: dict[str, str], patient_id: str, organisation_id: str, purpose: str,
                       kind: str) -> dict:
    if await monitoring_store.live_pause(db, actor["id"], organisation_id):
        raise AccessDenied("Your access to patient records is paused while an administrator reviews recent activity.")
    grant = await consent_store.live_grant(db, patient_id, organisation_id, purpose)
    if grant is None or KIND_SCOPE[kind] not in grant["scope"]:
        raise AccessDenied(f"No consent in force covering {KIND_SCOPE[kind].replace('_', ' ')} for this patient.")
    return grant


async def _entry_of(db: Database, patient_id: str, entry_id: str) -> dict:
    entry = await record.get_entry(db, entry_id)
    if entry is None or entry["patient_id"] != patient_id:
        raise LookupError("Entry not found.")
    return entry


# --- writes by a pharmacy during a review ----------------------------------------------

async def record_counter_report(
    db: Database, actor: dict[str, str], patient_id: str, key: str, values: list[Allergy] | list[ActiveMedication],
    *, organisation_id: str, prescription_id: str,
) -> list[str]:
    """What the patient told the counter, added to the record where it is new. Never removes anything:
    an item the record lists but the patient did not mention stays. Returns the ids of entries added.
    Raises AccessDenied without consent covering this part of the record."""
    kind = "allergy" if key == "allergies" else "medication"
    grant = await _write_grant(db, actor, patient_id, organisation_id, "dispense", kind)
    row = await repo.load_patient_record_unchecked(db, patient_id)
    current = [e for e in row["entries"] if e["kind"] == kind]
    has_none_statement = any(e["kind"] == record.NONE_STATEMENT[kind] for e in row["entries"])
    known = {same_item(kind, e["body"]) for e in current}
    added: list[str] = []
    for value in values:
        body = value.model_dump(exclude_none=True)
        item = same_item(kind, body)
        if item in known:
            continue
        known.add(item)
        entry_id = _stable_id(prescription_id, kind, *item)
        if await record.add_entry(db, entry_id=entry_id, patient_id=patient_id, kind=kind, body=body,
                                  source="pharmacy", origin="counter_report", author_id=actor["id"],
                                  author_role=actor["role"], organisation_id=organisation_id,
                                  prescription_id=prescription_id, consent_grant_id=grant["grant_id"]):
            added.append(entry_id)
    if not values and not current and not has_none_statement:
        entry_id = _stable_id(prescription_id, record.NONE_STATEMENT[kind])
        if await record.add_entry(db, entry_id=entry_id, patient_id=patient_id, kind=record.NONE_STATEMENT[kind],
                                  body={}, source="pharmacy", origin="counter_report", author_id=actor["id"],
                                  author_role=actor["role"], organisation_id=organisation_id,
                                  prescription_id=prescription_id, consent_grant_id=grant["grant_id"]):
            added.append(entry_id)
    for entry_id in added:
        await _audit_entry(db, actor, "record.entry_added", entry_id, kind, patient_id=patient_id,
                           organisation_id=organisation_id, grant_id=grant["grant_id"], prescription_id=prescription_id,
                           note="Reported by the patient at the counter.", after={"origin": "counter_report"})
    return added


async def record_dispense(
    db: Database, actor: dict[str, str], *, prescription_id: str, organisation_id: str, patient_id: str | None,
    decision: str, items: list[dict[str, Any]], default_days: int,
) -> dict[str, Any]:
    """Keep what a pharmacy gave out. The dispensing record is always kept; the medicines are added to the
    patient's record only with dispensing consent covering current medicines. Safe to call again."""
    grant = None
    if patient_id:
        grant = await consent_store.live_grant(db, patient_id, organisation_id, "dispense")
        if grant is not None and "active_medications" not in grant["scope"]:
            grant = None
    added: list[str] = []
    if grant is not None:
        now = datetime.now(timezone.utc)
        for item in items:
            body = {k: item[k] for k in ("name", "strength", "dose", "frequency", "catalogue_id") if item.get(k)}
            if not str(body.get("name") or "").strip():
                continue  # nothing to screen against; it stays in the dispensing record
            days = item.get("duration_days") or default_days
            entry_id = _stable_id(prescription_id, "dispensed", str(item["line_no"]))
            if await record.add_entry(db, entry_id=entry_id, patient_id=patient_id, kind="medication", body=body,
                                      source="pharmacy", origin="dispensed", author_id=actor["id"],
                                      author_role=actor["role"], organisation_id=organisation_id,
                                      prescription_id=prescription_id, consent_grant_id=grant["grant_id"],
                                      valid_until=now + timedelta(days=math.ceil(days))):
                if body.get("catalogue_id"):
                    await record.supersede_dispensed(db, patient_id, body["catalogue_id"], entry_id, actor["id"])
                added.append(entry_id)
                await _audit_entry(db, actor, "record.entry_added", entry_id, "medication", patient_id=patient_id,
                                   organisation_id=organisation_id, grant_id=grant["grant_id"],
                                   prescription_id=prescription_id, after={"origin": "dispensed"})
    created = await record.create_dispense(
        db, dispense_id=f"dsp_{prescription_id}", prescription_id=prescription_id, organisation_id=organisation_id,
        patient_id=patient_id, consent_grant_id=grant["grant_id"] if grant else None, pharmacist_id=actor["id"],
        decision=decision, items=items, added_to_record=grant is not None)
    if created:
        await _audit(db, actor, "dispense.recorded", patient_id=patient_id, organisation_id=organisation_id,
                     grant_id=grant["grant_id"] if grant else None, prescription_id=prescription_id,
                     note=None if grant is not None or not patient_id else
                     "Not added to the patient's record: no dispensing consent covering current medicines.",
                     after={"items": len(items), "added_to_record": grant is not None})
    return {"created": created, "added": added, "added_to_record": grant is not None}


# --- writes by the patient -----------------------------------------------------------

async def patient_add_entry(db: Database, actor: dict[str, str], patient_id: str, kind: str,
                            body: dict[str, Any]) -> str:
    cleaned = clean_body(kind, body)
    await _refuse_duplicate(db, patient_id, kind, cleaned)
    entry_id = new_id("pe")
    await record.add_entry(db, entry_id=entry_id, patient_id=patient_id, kind=kind, body=cleaned, source="patient",
                           origin="self_reported", author_id=actor["id"], author_role="patient")
    await _audit_entry(db, actor, "record.entry_added", entry_id, kind, patient_id=patient_id,
                       after={"origin": "self_reported"})
    return entry_id


async def patient_end_entry(db: Database, actor: dict[str, str], patient_id: str, entry_id: str, reason: str,
                            *, entered_in_error: bool = False) -> dict:
    entry = await _entry_of(db, patient_id, entry_id)
    own = entry["source"] == "patient" and entry["author_id"] == actor["id"]
    if entered_in_error and not own:
        raise AccessDenied("Only the person who added an entry can mark it as entered in error. Dispute it instead.")
    if not own and entry["kind"] != "medication":
        raise AccessDenied("You can dispute this entry, and a doctor can remove it, but you cannot remove an "
                           "entry someone else added.")
    status = "entered_in_error" if entered_in_error else "ended"
    reason = (reason or "").strip() or ("Entered in error." if entered_in_error else "Ended by the patient.")
    if not await record.end_entry(db, entry_id, by=actor["id"], role="patient", reason=reason[:300], status=status):
        raise AccessDenied("This entry has already ended.")
    await _audit_entry(db, actor, "record.entry_ended", entry_id, entry["kind"], patient_id=patient_id,
                       note=reason[:300], after={"status": status})
    return entry


async def patient_dispute_entry(db: Database, actor: dict[str, str], patient_id: str, entry_id: str,
                                note: str) -> dict:
    entry = await _entry_of(db, patient_id, entry_id)
    if entry["source"] == "patient":
        raise AccessDenied("This is your own entry: end it instead.")
    if entry["status"] != "active":
        raise AccessDenied("This entry has already ended.")
    note = (note or "").strip()
    if len(note) < 5:
        raise AccessDenied("Say what is wrong with this entry.")
    await record.dispute_entry(db, entry_id, by=actor["id"], note=note[:300])
    await _audit_entry(db, actor, "record.entry_disputed", entry_id, entry["kind"], patient_id=patient_id,
                       note=note[:300])
    return entry


# --- writes by a pharmacy or doctor from the record view --------------------------------

async def professional_add_entry(
    db: Database, actor: dict[str, str], patient_id: str, kind: str, body: dict[str, Any], *,
    organisation_id: str, purpose: str, source: Literal["doctor", "pharmacy"],
) -> str:
    if source == "pharmacy" and kind not in PHARMACY_KINDS:
        raise AccessDenied("A pharmacy can add allergies and current medicines.")
    cleaned = clean_body(kind, body)
    grant = await _write_grant(db, actor, patient_id, organisation_id, purpose, kind)
    await _refuse_duplicate(db, patient_id, kind, cleaned)
    entry_id = new_id("pe")
    await record.add_entry(db, entry_id=entry_id, patient_id=patient_id, kind=kind, body=cleaned, source=source,
                           origin="clinician" if source == "doctor" else "counter_report", author_id=actor["id"],
                           author_role=actor["role"], organisation_id=organisation_id,
                           consent_grant_id=grant["grant_id"])
    await _audit_entry(db, actor, "record.entry_added", entry_id, kind, patient_id=patient_id,
                       organisation_id=organisation_id, grant_id=grant["grant_id"],
                       after={"origin": "clinician" if source == "doctor" else "counter_report"})
    return entry_id


async def doctor_end_entry(db: Database, actor: dict[str, str], patient_id: str, entry_id: str, reason: str, *,
                           organisation_id: str) -> dict:
    """A doctor with consultation consent ending an entry (for example an allergy ruled out). The caller checks
    the doctor's verified registration."""
    entry = await _entry_of(db, patient_id, entry_id)
    grant = await _write_grant(db, actor, patient_id, organisation_id, "consult", entry["kind"])
    reason = (reason or "").strip()
    if len(reason) < END_REASON_MIN:
        raise AccessDenied(f"Give the clinical reason (at least {END_REASON_MIN} characters).")
    if not await record.end_entry(db, entry_id, by=actor["id"], role="doctor", reason=reason[:300]):
        raise AccessDenied("This entry has already ended.")
    await _audit_entry(db, actor, "record.entry_ended", entry_id, entry["kind"], patient_id=patient_id,
                       organisation_id=organisation_id, grant_id=grant["grant_id"], note=reason[:300],
                       after={"status": "ended"})
    return entry
