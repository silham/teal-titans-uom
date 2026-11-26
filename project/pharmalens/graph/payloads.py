"""What people send back at the two pauses, and the rules a decision must satisfy."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from ..contracts.finding import HIGH_RISK
from ..contracts.patient import ActiveMedication, Allergy

OverrideReason = Literal["prescriber_confirmed", "patient_already_tolerating", "monitoring_in_place", "other"]

OVERRIDE_REASONS: dict[str, str] = {
    "prescriber_confirmed": "Confirmed with the prescriber",
    "patient_already_tolerating": "Patient already takes this combination without problems",
    "monitoring_in_place": "Monitoring is in place",
    "other": "Other (explain in the note)",
}


class Actor(BaseModel):
    id: str
    role: str


class ConfirmedItem(BaseModel):
    line_no: int
    drug_name: str | None = None
    strength: str | None = None
    form: str | None = None
    dose: str | None = None
    frequency: str | None = None
    duration: str | None = None
    route: str | None = None
    timing: str | None = None
    quantity: str | None = None
    as_needed: bool = False


class ConfirmationPayload(BaseModel):
    """Staff confirmation of the extracted lines, plus any missing context they obtained.

    `allergies` / `active_medications`: omit (None) to leave the record as it is;
    send a list (possibly empty) to record what the patient reported.
    """

    items: list[ConfirmedItem] = Field(min_length=1)
    allergies: list[Allergy] | None = None
    active_medications: list[ActiveMedication] | None = None
    note: str | None = None


class FindingOverride(BaseModel):
    finding_id: str
    reason_code: OverrideReason
    note: str | None = None


class DecisionPayload(BaseModel):
    action: Literal["approve", "override", "escalate"]
    overrides: list[FindingOverride] = Field(default_factory=list)
    note: str | None = None


def is_high_risk(finding: dict[str, Any]) -> bool:
    return finding.get("disposition") == "alert" and finding.get("severity") in HIGH_RISK


def validate_decision(decision: DecisionPayload, findings: list[dict[str, Any]]) -> list[str]:
    """Return the reasons a decision is not acceptable; empty when it is.

    - approve: only when no major or contraindicated alert is open.
    - override: each major or contraindicated alert needs its own reason.
    - escalate: always allowed (refer back to the prescriber).
    Nothing here dispenses or substitutes a medicine; it records a pharmacist's decision.
    """
    problems: list[str] = []
    high_risk = [f for f in findings if is_high_risk(f)]
    known_ids = {f["finding_id"] for f in findings}

    if decision.action == "approve":
        if high_risk:
            problems.append(
                f"{len(high_risk)} major or contraindicated alert(s) are open; "
                "override each with a reason or escalate to the prescriber."
            )
        if decision.overrides:
            problems.append("An approval cannot carry overrides.")
    elif decision.action == "override":
        if not high_risk:
            problems.append("There is no major or contraindicated alert to override; approve instead.")
        given = {o.finding_id: o for o in decision.overrides}
        for unknown in sorted(set(given) - known_ids):
            problems.append(f"Unknown finding {unknown}.")
        for finding in high_risk:
            override = given.get(finding["finding_id"])
            if override is None:
                problems.append(f"Alert {finding['finding_id']} needs an override reason.")
            elif override.reason_code == "other" and not (override.note or "").strip():
                problems.append(f"Alert {finding['finding_id']}: the reason 'other' needs a note.")
    elif decision.action == "escalate" and decision.overrides:
        problems.append("An escalation cannot carry overrides.")
    return problems
