"""Gold-standard test case, shaped as in docs/research/evaluation_plan.md §2."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .finding import FindingType, Outcome, Severity

Category = Literal[
    "allergy",
    "interaction_major",
    "interaction_moderate",
    "duplicate",
    "contraindication",
    "dose",
    "missing_context",
    "clean",
    "near_miss",
]


class ExpectedFinding(BaseModel):
    type: FindingType
    rule_ref: str
    subjects: list[str]
    severity: Severity | None = None


class TestCase(BaseModel):
    __test__ = False  # not a pytest class

    case_id: str
    category: Category
    patient_id: str
    prescription_id: str
    expected_findings: list[ExpectedFinding] = Field(default_factory=list)
    expected_outcome: Outcome
    notes: str = ""
