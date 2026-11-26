"""Drug-drug interaction rules (data/rules/interactions.csv)."""

from __future__ import annotations

from ..contracts.finding import Finding
from ..contracts.medication import ReconciledMedication
from ..kb.loader import KnowledgeBase
from .common import Lines, add_unique, describe, keys, line_evidence, rule_evidence, screening_pairs, subjects_of


def check_interactions(meds: list[ReconciledMedication], kb: KnowledgeBase, lines: Lines) -> list[Finding]:
    found: dict[tuple[str, tuple[str, ...]], Finding] = {}
    for a, b in screening_pairs(meds):
        ka, kb_keys = keys(a), keys(b)
        for rule in kb.interactions:
            forward = rule.side_a.matches(ka) and rule.side_b.matches(kb_keys)
            reverse = rule.side_a.matches(kb_keys) and rule.side_b.matches(ka)
            if not (forward or reverse):
                continue
            subjects = subjects_of(a, b)
            evidence = [line_evidence(a, lines), line_evidence(b, lines)]
            key = (rule.rule_id, tuple(subjects))
            if key in found:
                add_unique(found[key], evidence, [a.item_id, b.item_id])
                continue
            found[key] = Finding(
                finding_id="",
                type="interaction",
                types=["interaction"],
                disposition="alert",
                severity=rule.severity,  # type: ignore[arg-type]
                rule_refs=[rule.rule_id],
                subjects=subjects,
                item_ids=[a.item_id, b.item_id],
                what=f"{rule.severity.capitalize()} interaction: {describe(a)} with {describe(b)}",
                why=rule.mechanism_effect,
                action=rule.recommended_action,
                sources=[rule.source],
                evidence=[
                    rule_evidence(rule.rule_id, f"{rule.side_a.label} + {rule.side_b.label}: {rule.mechanism_effect}"),
                    *evidence,
                ],
                kb_version=kb.version,
            )
    return list(found.values())
