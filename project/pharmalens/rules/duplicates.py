"""Duplicate-therapy rules (data/rules/duplicates.csv + engine_policy.csv)."""

from __future__ import annotations

from ..contracts.finding import Finding
from ..contracts.medication import ReconciledMedication
from ..kb.loader import DuplicateRule, KnowledgeBase, norm
from .common import (
    Lines,
    add_unique,
    component_for,
    daily_mg,
    describe,
    keys,
    line_evidence,
    rule_evidence,
    screening_pairs,
    subjects_of,
)


def _qualifies(rule: DuplicateRule, med: ReconciledMedication, kb: KnowledgeBase) -> tuple[bool, str | None]:
    """Apply any minimum-strength condition; returns (counts, uncertainty note)."""
    for policy in kb.policies.values():
        if policy.kind != "member_min_strength":
            continue
        rule_id, _, ingredient = policy.key.partition(":")
        ingredient_key = norm(ingredient)
        if rule_id != rule.rule_id or ingredient_key not in keys(med):
            continue
        component = component_for(med, ingredient_key)
        if med.strength_source != "prescribed" or component is None or component.amount_mg is None:
            return True, (
                f"Strength of {ingredient} was not stated; counted as a duplicate "
                f"(doses below {policy.value:g} mg are treated as cardioprotective). [{policy.policy_id}]"
            )
        if component.amount_mg < (policy.value or 0):
            return False, None
    return True, None


def _apply_daily_max(
    finding: Finding, rule: DuplicateRule, meds: list[ReconciledMedication], kb: KnowledgeBase
) -> None:
    for policy in kb.policies.values():
        if policy.kind != "daily_max":
            continue
        rule_id, _, ingredient = policy.key.partition(":")
        if rule_id != rule.rule_id:
            continue
        ingredient_key = norm(ingredient)
        containing = [m for m in meds if ingredient_key in keys(m)]
        amounts = [daily_mg(m, ingredient_key) for m in containing]
        if any(a is None for a in amounts):
            finding.uncertainty.append(
                f"Total daily {ingredient} could not be calculated from the directions; "
                f"check it against {policy.value:g} mg/day. [{policy.policy_id}]"
            )
            continue
        total = sum(a for a in amounts if a is not None)
        finding.why += f" Estimated total {ingredient}: {total:g} mg/day (limit {policy.value:g} mg/day)."
        if total >= (policy.value or 0) and policy.severity:
            finding.severity = policy.severity  # type: ignore[assignment]
            finding.what += f"; estimated {total:g} mg/day reaches the {policy.value:g} mg/day maximum"
            finding.rule_refs.append(policy.policy_id)
            finding.sources.append(policy.source)


def reported_totals(findings: list[Finding], kb: KnowledgeBase) -> set[str]:
    """The ingredients whose day's total one of these findings already reports as reaching its maximum."""
    refs = {ref for finding in findings for ref in finding.rule_refs}
    return {norm(p.key.partition(":")[2]) for p in kb.policies.values()
            if p.kind == "daily_max" and p.policy_id in refs}


def check_duplicates(meds: list[ReconciledMedication], kb: KnowledgeBase, lines: Lines) -> list[Finding]:
    found: dict[tuple[str, tuple[str, ...]], Finding] = {}

    def emit(key_rule: str, a: ReconciledMedication, b: ReconciledMedication, finding: Finding) -> Finding:
        key = (key_rule, tuple(finding.subjects))
        if key in found:
            add_unique(found[key], finding.evidence, [a.item_id, b.item_id])
            for note in finding.uncertainty:
                if note not in found[key].uncertainty:
                    found[key].uncertainty.append(note)
            return found[key]
        found[key] = finding
        return finding

    for a, b in screening_pairs(meds):
        subjects = subjects_of(a, b)
        evidence = [line_evidence(a, lines), line_evidence(b, lines)]

        # The same product as one the patient already takes: continuation or duplicate?
        if a.catalogue_id == b.catalogue_id and a.origin != b.origin:
            policy = kb.policy("DUP901")
            emit(
                "DUP901",
                a,
                b,
                Finding(
                    finding_id="",
                    type="duplicate",
                    types=["duplicate"],
                    disposition=policy.disposition,  # type: ignore[arg-type]
                    severity=policy.severity,  # type: ignore[arg-type]
                    rule_refs=["DUP901"],
                    subjects=subjects,
                    item_ids=[a.item_id, b.item_id],
                    what=f"Already taking: {describe(a)} matches {describe(b)}",
                    why=policy.description,
                    action=policy.recommended_action,
                    sources=[policy.source],
                    evidence=[rule_evidence("DUP901", policy.description), *evidence],
                    kb_version=kb.version,
                ),
            )
            continue

        matched = False
        for rule in kb.duplicates:
            if a.catalogue_id not in rule.member_ids or b.catalogue_id not in rule.member_ids:
                continue
            counts_a, note_a = _qualifies(rule, a, kb)
            counts_b, note_b = _qualifies(rule, b, kb)
            if not (counts_a and counts_b):
                continue
            matched = True
            policy = kb.find_policy("duplicate", rule.rule_id)
            assert policy is not None  # guaranteed by the loader's coverage check
            finding = Finding(
                finding_id="",
                type="duplicate",
                types=["duplicate"],
                disposition=policy.disposition,  # type: ignore[arg-type]
                severity=policy.severity,  # type: ignore[arg-type]
                rule_refs=[rule.rule_id],
                subjects=subjects,
                item_ids=[a.item_id, b.item_id],
                what=f"Duplicate therapy ({rule.label}): {describe(a)} with {describe(b)}",
                why=rule.risk,
                action=rule.recommended_action,
                sources=[rule.source],
                evidence=[rule_evidence(rule.rule_id, f"{rule.label}: {rule.risk}"), *evidence],
                uncertainty=[n for n in (note_a, note_b) if n],
                kb_version=kb.version,
            )
            is_new = (rule.rule_id, tuple(subjects)) not in found
            stored = emit(rule.rule_id, a, b, finding)
            if is_new:
                _apply_daily_max(stored, rule, meds, kb)

        shared = keys(a) & keys(b)
        if not matched and shared:
            policy = kb.policy("DUP900")
            names = ", ".join(sorted(kb.ingredient_names[k] for k in shared))
            emit(
                "DUP900",
                a,
                b,
                Finding(
                    finding_id="",
                    type="duplicate",
                    types=["duplicate"],
                    disposition=policy.disposition,  # type: ignore[arg-type]
                    severity=policy.severity,  # type: ignore[arg-type]
                    rule_refs=["DUP900"],
                    subjects=subjects,
                    item_ids=[a.item_id, b.item_id],
                    what=f"Same ingredient twice ({names}): {describe(a)} with {describe(b)}",
                    why=policy.description,
                    action=policy.recommended_action,
                    sources=[policy.source],
                    evidence=[rule_evidence("DUP900", policy.description), *evidence],
                    kb_version=kb.version,
                ),
            )
    return list(found.values())
