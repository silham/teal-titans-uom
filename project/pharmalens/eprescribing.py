"""Writing an e-prescription: checking the lines, screening the draft against what the doctor's consultation
consent shows, and sealing what was signed.

A doctor's draft never goes through the review graph (that is the pharmacy's process and it reads for
dispensing). The same `run_screening` runs here, on the record as read through `pharmalens.access` with the
clinic's consultation grant. The pharmacy that fills the prescription screens it again with what it may see.

The seal is a keyed hash over the signed content, made with a key only the server holds. It proves the
prescription has not changed since the doctor signed it in PharmaLens; it is not a personal digital signature
(a per-doctor key is a production item).
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any

from . import access
from .agents.medication_identity import reconcile_item
from .contracts.finding import Finding
from .extraction.review_triggers import ALL_FIELDS, apply_review_triggers
from .extraction.typed import TypedItem, typed_extraction
from .kb.loader import KnowledgeBase
from .pipeline import PipelineResult, run_screening
from .store.db import Database

ACK_REASON_MIN = 10
DRAFT_ID = "erx_draft"

FIELD_WORDS = {"drug_name": "Medicine", "strength": "Strength", "form": "Form", "dose": "Dose",
               "frequency": "Frequency", "duration": "Duration", "route": "Route", "timing": "Timing",
               "quantity": "Quantity"}
REASON_WORDS = {
    "missing_required": "is required",
    "not_in_catalogue": "is not in the verified catalogue; pick it from the list",
    "lookalike_drug": "looks like another medicine; pick the exact one from the list",
    "unknown_abbreviation": "is not understood; write it out (for example \"three times a day\")",
    "strength_not_available": "does not match a strength this medicine comes in",
    "error_prone_abbreviation": "uses an abbreviation that is easily misread; write it out",
}


class LinesNotValid(ValueError):
    def __init__(self, problems: list[dict[str, Any]]) -> None:
        super().__init__("Some lines need changes before they can be signed.")
        self.problems = problems


def line_problems(items: list[TypedItem], kb: KnowledgeBase) -> list[dict[str, Any]]:
    """What stops each line being signed: an e-prescription has to be exact, so anything a pharmacy would
    be asked to confirm is fixed by the doctor now."""
    checked = apply_review_triggers(typed_extraction(DRAFT_ID, items), kb, "typed")
    problems = []
    for item in checked.items:
        for name in ALL_FIELDS:
            for reason in getattr(item, name).review_reasons:
                problems.append({"line_no": item.line_no, "field": name, "reason": reason,
                                 "message": f"Line {item.line_no}: {FIELD_WORDS.get(name, name)} "
                                            f"{REASON_WORDS.get(reason, 'needs checking')}."})
    return problems


def signed_lines(items: list[TypedItem], kb: KnowledgeBase) -> list[dict[str, Any]]:
    """The lines as stored on the e-prescription, each with its catalogue entry."""
    extraction = typed_extraction(DRAFT_ID, items)
    out = []
    for line, item in zip(extraction.items, items):
        med = reconcile_item(line, kb)
        out.append({"line_no": line.line_no, **item.cleaned(), "catalogue_id": med.catalogue_id,
                    "ingredients": med.subject})
    return out


def as_typed(lines: list[dict[str, Any]]) -> list[TypedItem]:
    """Stored lines back as typed lines (to screen or to start a pharmacy review)."""
    fields = TypedItem.model_fields
    return [TypedItem.model_validate({k: v for k, v in line.items() if k in fields}) for line in lines]


async def screen_draft(db: Database, kb: KnowledgeBase, actor: dict[str, str], *, patient_id: str,
                       organisation_id: str, items: list[TypedItem]) -> tuple[access.Access, PipelineResult]:
    """Screen a draft against the record as this clinic's consultation consent shows it (audited).
    Raises AccessDenied when there is no consultation consent in force."""
    result = await access.read_patient(db, actor, patient_id, organisation_id=organisation_id, purpose="consult")
    if result.status != "granted":
        raise access.AccessDenied("No consultation consent on record for this patient.")
    return result, run_screening(typed_extraction(DRAFT_ID, items), result.context, kb)


def needs_acknowledgement(findings: list[Finding]) -> list[Finding]:
    """Major and contraindicated alerts: the doctor says why they still prescribe before signing."""
    return [f for f in findings if f.is_high_risk]


def acknowledgement_problems(findings: list[Finding], given: dict[str, str]) -> list[str]:
    problems = []
    for finding in needs_acknowledgement(findings):
        reason = (given.get(finding.finding_id) or "").strip()
        if len(reason) < ACK_REASON_MIN:
            problems.append(f"{finding.what} Say why you still prescribe it (at least {ACK_REASON_MIN} characters), "
                            "or change the prescription.")
    return problems


# --- the seal --------------------------------------------------------------------------------------------------

def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def signed_content(*, e_prescription_id: str, organisation_id: str, doctor_id: str, doctor_name: str,
                   licence_number: str, patient_id: str, items: list[dict], note: str | None,
                   issued_at: datetime, expires_at: datetime) -> dict[str, Any]:
    return {"e_prescription_id": e_prescription_id, "organisation_id": organisation_id, "doctor_id": doctor_id,
            "doctor_name": doctor_name, "licence_number": licence_number, "patient_id": patient_id,
            "items": items, "note": note, "issued_at": _iso(issued_at), "expires_at": _iso(expires_at)}


def content_hash(content: dict[str, Any]) -> str:
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def seal(key: str, digest: str) -> str:
    return hmac.new(key.encode(), f"erx:{digest}".encode(), hashlib.sha256).hexdigest()


def intact(key: str, row: dict[str, Any]) -> bool:
    """The stored e-prescription is exactly what was signed."""
    content = signed_content(
        e_prescription_id=row["e_prescription_id"], organisation_id=row["organisation_id"],
        doctor_id=row["doctor_id"], doctor_name=row["doctor_name"], licence_number=row["licence_number"],
        patient_id=row["patient_id"], items=row["items"], note=row["note"], issued_at=row["issued_at"],
        expires_at=row["expires_at"])
    digest = content_hash(content)
    return hmac.compare_digest(digest, row["content_hash"]) and hmac.compare_digest(seal(key, digest), row["seal"])
