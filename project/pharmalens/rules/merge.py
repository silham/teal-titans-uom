"""Merging and ordering of findings.

An interaction rule and a duplicate rule can describe the same pair (enalapril +
losartan fires both I012 and DUP004). The pharmacist should see that once.
"""

from __future__ import annotations

from ..contracts.finding import SEVERITY_RANK, Finding
from .common import add_unique

_MERGEABLE = {"interaction", "duplicate"}
_TYPE_ORDER = {"allergy": 0, "contraindication": 1, "interaction": 2, "dose": 3, "duplicate": 4, "missing_context": 5}


def merge_findings(findings: list[Finding]) -> list[Finding]:
    merged: list[Finding] = []
    by_pair: dict[tuple[str, ...], Finding] = {}
    for finding in findings:
        mergeable = finding.type in _MERGEABLE and finding.disposition == "alert"
        key = tuple(sorted(finding.subjects))
        if not mergeable or key not in by_pair:
            merged.append(finding)
            if mergeable:
                by_pair[key] = finding
            continue
        kept = by_pair[key]
        # The more severe finding leads; on a tie the interaction rule does.
        incoming_leads = SEVERITY_RANK[finding.severity] > SEVERITY_RANK[kept.severity] or (
            SEVERITY_RANK[finding.severity] == SEVERITY_RANK[kept.severity]
            and finding.type == "interaction"
            and kept.type != "interaction"
        )
        primary, secondary = (finding, kept) if incoming_leads else (kept, finding)
        primary.types = sorted(set(primary.types) | set(secondary.types), key=_TYPE_ORDER.__getitem__)
        primary.rule_refs = list(dict.fromkeys([*primary.rule_refs, *secondary.rule_refs]))
        primary.sources = list(dict.fromkeys([*primary.sources, *secondary.sources]))
        primary.uncertainty = list(dict.fromkeys([*primary.uncertainty, *secondary.uncertainty]))
        if secondary.why not in primary.why:
            primary.why = f"{primary.why} Also: {secondary.why}"
        if secondary.action not in primary.action:
            primary.action = f"{primary.action} {secondary.action}"
        add_unique(primary, secondary.evidence, secondary.item_ids)
        if incoming_leads:
            merged[merged.index(kept)] = finding
            by_pair[key] = finding
    return merged


def order_findings(findings: list[Finding]) -> list[Finding]:
    """Alerts first by severity, then requires-review; stable and deterministic."""
    ordered = sorted(
        findings,
        key=lambda f: (
            0 if f.disposition == "alert" else 1,
            -SEVERITY_RANK[f.severity],
            _TYPE_ORDER[f.type],
            f.subjects,
            f.rule_refs,
        ),
    )
    for number, finding in enumerate(ordered, start=1):
        finding.finding_id = f"f{number}"
    return ordered
