"""Drug-condition rules (data/rules/condition_classes.csv + contraindications.csv).

A recorded condition, or an age band the patient's age falls into, is matched to a condition class; a newly
prescribed medicine that a rule names for that class raises a finding. Conditions the file does not know are
reported as missing context, never guessed at.
"""

from __future__ import annotations

from ..contracts.finding import HIGH_RISK, Evidence, Finding
from ..contracts.medication import ReconciledMedication
from ..contracts.patient import Condition, PatientContext
from ..kb.loader import ContraindicationRule, KnowledgeBase, norm
from .common import Lines, describe, keys, line_evidence, rule_evidence


def resolve_condition(condition: Condition, kb: KnowledgeBase) -> str | None:
    """Map a recorded condition to a condition class; None if it is not known."""
    return kb.condition_aliases.get(norm(condition.name))


def active_classes(patient: PatientContext, kb: KnowledgeBase) -> tuple[dict[str, Evidence], list[Condition]]:
    """The condition classes that apply to this patient, each with the record entry it comes from, and the
    recorded conditions that could not be recognised."""
    active: dict[str, Evidence] = {}
    unrecognised: list[Condition] = []
    for condition in patient.conditions or []:
        name = resolve_condition(condition, kb)
        if name is None:
            unrecognised.append(condition)
        elif name not in active:
            note = f" ({condition.note})" if condition.note else ""
            active[name] = Evidence(kind="patient_record", ref=f"condition:{condition.name}",
                                    text=f"Recorded condition: {condition.name}{note}")
    if patient.age is not None:
        for name, condition_class in kb.condition_classes.items():
            if condition_class.age_below is not None and patient.age < condition_class.age_below and name not in active:
                active[name] = Evidence(kind="patient_record", ref="age", text=f"Patient age: {patient.age}")
    return active, unrecognised


def rules_for(med: ReconciledMedication, kb: KnowledgeBase) -> list[ContraindicationRule]:
    med_keys = keys(med)
    return [r for r in kb.contraindications if any(side.matches(med_keys) for side in r.sides)]


def serious_rules(meds: list[ReconciledMedication], kb: KnowledgeBase) -> list[tuple[ReconciledMedication, ContraindicationRule]]:
    """New medicines with a rule that would be an alert of major or contraindicated severity for some patient.
    These are the ones worth asking about when the patient's conditions are not available."""
    return [
        (med, rule)
        for med in meds
        if med.origin == "new"
        for rule in rules_for(med, kb)
        if rule.disposition == "alert" and rule.severity in HIGH_RISK
    ]


def check_contraindications(
    meds: list[ReconciledMedication], patient: PatientContext, kb: KnowledgeBase, lines: Lines
) -> tuple[list[Finding], list[Condition]]:
    """Return contraindication findings and the recorded conditions that could not be recognised."""
    active, unrecognised = active_classes(patient, kb)
    findings: dict[tuple[str, str], Finding] = {}
    for med in meds:
        if med.origin != "new":
            continue
        for rule in rules_for(med, kb):
            record = active.get(rule.condition_class)
            if record is None:
                continue
            condition_class = kb.condition_classes[rule.condition_class]
            reason = (f"patient is {condition_class.label.lower()}" if condition_class.age_below is not None
                      else f"patient has a recorded {condition_class.label.lower()}")
            findings.setdefault(
                (rule.rule_id, med.item_id),
                Finding(
                    finding_id="",
                    type="contraindication",
                    types=["contraindication"],
                    disposition=rule.disposition,  # type: ignore[arg-type]
                    severity=rule.severity,  # type: ignore[arg-type]
                    rule_refs=[rule.rule_id],
                    subjects=[med.label],
                    item_ids=[med.item_id],
                    what=f"Condition caution: {describe(med)}; {reason}",
                    why=rule.risk,
                    action=rule.recommended_action,
                    sources=[rule.source],
                    evidence=[rule_evidence(rule.rule_id, f"{condition_class.label}: {rule.risk}"),
                              line_evidence(med, lines), record],
                    kb_version=kb.version,
                ),
            )
    return list(findings.values()), unrecognised
