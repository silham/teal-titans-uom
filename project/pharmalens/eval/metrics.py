"""Screening metrics M3-M6 and M8, scored exactly as the evaluation plan defines them.

The scoring unit is the merged finding the pharmacist sees. An expected finding
is matched by a system finding that covers the same subjects and whose types
include the expected type.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..contracts.finding import HIGH_RISK, Finding, ScreeningResult
from ..contracts.testcase import ExpectedFinding, TestCase
from ..kb.loader import norm


@dataclass
class Ratio:
    hits: int = 0
    total: int = 0

    def add(self, hit: bool) -> None:
        self.total += 1
        self.hits += int(hit)

    @property
    def value(self) -> float | None:
        return None if self.total == 0 else self.hits / self.total

    def as_dict(self) -> dict[str, Any]:
        value = self.value
        return {
            "hits": self.hits,
            "total": self.total,
            "percent": None if value is None else round(100 * value, 1),
            "text": f"{self.hits} of {self.total}",
        }


def _subject_key(subjects: list[str]) -> frozenset[str]:
    return frozenset(norm(s) for s in subjects)


def matches(expected: ExpectedFinding, finding: Finding) -> bool:
    types = finding.types or [finding.type]
    return expected.type in types and _subject_key(expected.subjects) == _subject_key(finding.subjects)


@dataclass
class ScreeningScore:
    m3_high_risk: Ratio = field(default_factory=Ratio)
    m3_all: Ratio = field(default_factory=Ratio)
    m4_severity: Ratio = field(default_factory=Ratio)
    m5a_false_findings: Ratio = field(default_factory=Ratio)  # lower is better
    m5b_clean_alerted: Ratio = field(default_factory=Ratio)  # lower is better
    m6_evidence: Ratio = field(default_factory=Ratio)
    m8_escalation: Ratio = field(default_factory=Ratio)
    outcome_agreement: Ratio = field(default_factory=Ratio)
    failures: list[dict[str, Any]] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "M3_high_risk_detection": self.m3_high_risk.as_dict(),
            "M3_all_expected_findings": self.m3_all.as_dict(),
            "M4_severity_agreement": self.m4_severity.as_dict(),
            "M5a_unexpected_findings": self.m5a_false_findings.as_dict(),
            "M5b_clean_cases_alerted": self.m5b_clean_alerted.as_dict(),
            "M6_evidence_linkage": self.m6_evidence.as_dict(),
            "M8_escalation_on_missing_info": self.m8_escalation.as_dict(),
            "outcome_agreement": self.outcome_agreement.as_dict(),
        }


def score_case(
    case: TestCase, result: ScreeningResult, known_rule_refs: set[str], score: ScreeningScore
) -> None:
    def fail(cause: str, expected: Any, got: Any) -> None:
        score.failures.append({"case_id": case.case_id, "cause": cause, "expected": expected, "got": got})

    matched_ids: set[str] = set()
    for expected in case.expected_findings:
        hit = next((f for f in result.findings if matches(expected, f)), None)
        high_risk = expected.severity in HIGH_RISK or expected.type == "allergy"
        score.m3_all.add(hit is not None)
        if high_risk:
            score.m3_high_risk.add(hit is not None)
        if hit is None:
            fail("expected finding not produced", expected.model_dump(), [f.what for f in result.findings])
            continue
        matched_ids.add(hit.finding_id)
        severity_ok = hit.severity == expected.severity
        score.m4_severity.add(severity_ok)
        if not severity_ok:
            fail("severity differs", expected.severity, hit.severity)
        if expected.rule_ref not in hit.rule_refs:
            fail("matched through a different rule", expected.rule_ref, hit.rule_refs)

    for finding in result.findings:
        unexpected = finding.finding_id not in matched_ids
        score.m5a_false_findings.add(unexpected)
        if unexpected:
            fail("finding not in the expected list", None, {"what": finding.what, "rule_refs": finding.rule_refs})
        linked = bool(finding.sources) and all(s.strip() for s in finding.sources) and bool(finding.rule_refs) \
            and all(ref in known_rule_refs for ref in finding.rule_refs)
        score.m6_evidence.add(linked)
        if not linked:
            fail("finding without a source or with an unknown rule reference", None, finding.rule_refs)

    if case.category in {"clean", "near_miss"}:
        alerted = any(f.disposition == "alert" for f in result.findings)
        score.m5b_clean_alerted.add(alerted)
        if alerted:
            fail("clean or near-miss case raised an alert", "no_alert", result.outcome)
    if case.category == "missing_context":
        escalated = result.outcome == "requires_review"
        score.m8_escalation.add(escalated)
        if not escalated:
            fail("missing information did not end as requires_review", "requires_review", result.outcome)

    outcome_ok = result.outcome == case.expected_outcome
    score.outcome_agreement.add(outcome_ok)
    if not outcome_ok:
        fail("outcome differs", case.expected_outcome, result.outcome)
