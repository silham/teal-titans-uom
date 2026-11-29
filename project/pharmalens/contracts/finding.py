"""Finding: what the Clinical Evidence agent produces."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

FindingType = Literal["allergy", "contraindication", "interaction", "dose", "duplicate", "missing_context"]
Disposition = Literal["alert", "requires_review"]
Severity = Literal["contraindicated", "major", "moderate"]
Outcome = Literal["alert", "requires_review", "no_alert"]

SEVERITY_RANK: dict[str | None, int] = {
    "contraindicated": 3,
    "major": 2,
    "moderate": 1,
    None: 0,
}
HIGH_RISK: frozenset[str] = frozenset({"contraindicated", "major"})


class Evidence(BaseModel):
    kind: Literal["rule", "prescription_line", "patient_record"]
    ref: str  # rule ID, item ID ("rx:1"), or patient field ("allergy:Penicillin")
    text: str
    raw_text: str | None = None
    bbox: list[int] | None = None


class Finding(BaseModel):
    finding_id: str
    type: FindingType
    # Every type this finding stands for; more than one after merging.
    types: list[FindingType] = Field(default_factory=list)
    disposition: Disposition
    severity: Severity | None = None
    rule_refs: list[str]
    subjects: list[str]
    item_ids: list[str] = Field(default_factory=list)
    match_kind: str | None = None  # trigger | cross_reactive | direct (allergy only)
    what: str
    why: str
    action: str
    sources: list[str]
    evidence: list[Evidence] = Field(default_factory=list)
    uncertainty: list[str] = Field(default_factory=list)
    kb_version: str = ""

    @property
    def is_high_risk(self) -> bool:
        return self.disposition == "alert" and self.severity in HIGH_RISK


class ScreeningResult(BaseModel):
    findings: list[Finding] = Field(default_factory=list)
    outcome: Outcome = "no_alert"
    kb_version: str = ""


def derive_outcome(findings: list[Finding]) -> Outcome:
    """Outcome is derived from findings, never parsed from rule text."""
    if any(f.disposition == "alert" for f in findings):
        return "alert"
    if findings:
        return "requires_review"
    return "no_alert"
