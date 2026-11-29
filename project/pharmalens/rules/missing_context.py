"""Missing-context findings: unknown never becomes a guess, it becomes "requires review"."""

from __future__ import annotations

from ..contracts.finding import Evidence, Finding
from ..contracts.medication import ReconciledMedication
from ..contracts.patient import Allergy, Condition, PatientContext
from ..kb.loader import KnowledgeBase
from .common import Lines, line_evidence, rule_evidence
from .contraindications import serious_rules


def _finding(kb: KnowledgeBase, policy_id: str, subject: str, what: str, evidence: list[Evidence],
             item_ids: list[str] | None = None, uncertainty: list[str] | None = None) -> Finding:
    policy = kb.policy(policy_id)
    return Finding(
        finding_id="",
        type="missing_context",
        types=["missing_context"],
        disposition=policy.disposition,  # type: ignore[arg-type]
        severity=policy.severity,  # type: ignore[arg-type]
        rule_refs=[policy_id],
        subjects=[subject],
        item_ids=item_ids or [],
        what=what,
        why=policy.description,
        action=policy.recommended_action,
        sources=[policy.source],
        evidence=[rule_evidence(policy_id, policy.description), *evidence],
        uncertainty=uncertainty or [],
        kb_version=kb.version,
    )


def check_missing_context(
    meds: list[ReconciledMedication],
    patient: PatientContext,
    unrecognised_allergies: list[Allergy],
    kb: KnowledgeBase,
    lines: Lines,
    unrecognised_conditions: list[Condition] | None = None,
) -> list[Finding]:
    findings: list[Finding] = []
    if patient.allergies is None:
        findings.append(
            _finding(
                kb, "MC001", "allergy_status", "Allergy status not recorded for this patient",
                [Evidence(kind="patient_record", ref="allergies", text="No allergy information on record")],
            )
        )
    if patient.active_medications is None:
        findings.append(
            _finding(
                kb, "MC002", "active_medications", "Current medicines not recorded for this patient",
                [Evidence(kind="patient_record", ref="active_medications", text="No current-medicine list on record")],
            )
        )
    for med in meds:
        if med.match == "exact":
            continue
        where = "Current medicine" if med.origin == "active" else "Prescribed medicine"
        if med.match == "fuzzy":
            what = f"{where} '{med.name_as_read}' was matched to {med.label} by similar spelling only"
            notes = [f"Screened as {med.label}; confirm the name."]
        else:
            what = f"{where} '{med.name_as_read}' is not in the verified drug catalogue"
            suggestions = ", ".join(c.label for c in med.candidates[:3])
            notes = ["Safety rules were not applied to this medicine."]
            if suggestions:
                notes.append(f"Closest catalogue entries: {suggestions}.")
        findings.append(
            _finding(kb, "MC003", med.name_as_read, what, [line_evidence(med, lines)], [med.item_id], notes)
        )
    for allergy in unrecognised_allergies:
        findings.append(
            _finding(
                kb, "MC004", allergy.substance,
                f"Recorded allergy '{allergy.substance}' could not be matched to a known class or ingredient",
                [Evidence(kind="patient_record", ref=f"allergy:{allergy.substance}",
                          text=f"Recorded allergy: {allergy.substance}")],
            )
        )
    findings.extend(_condition_context(meds, patient, unrecognised_conditions or [], kb, lines))
    return findings


def _condition_context(
    meds: list[ReconciledMedication],
    patient: PatientContext,
    unrecognised: list[Condition],
    kb: KnowledgeBase,
    lines: Lines,
) -> list[Finding]:
    """Ask about conditions and age only for medicines where the answer could stop the dispensing."""
    serious = serious_rules(meds, kb)
    if not serious:
        return []
    findings: list[Finding] = []
    unknown: dict[str, list[str]] = {}  # what is not known -> the conditions it would be asked about
    for _med, rule in serious:
        condition_class = kb.condition_classes[rule.condition_class]
        if condition_class.age_below is not None:
            if patient.age is None:
                unknown.setdefault("age", []).append(condition_class.label.lower())
        elif patient.conditions is None:
            unknown.setdefault("conditions", []).append(condition_class.label.lower())
    for what_unknown, labels in unknown.items():
        meds_asked = sorted({m.label for m, r in serious
                             if kb.condition_classes[r.condition_class].label.lower() in labels})
        item_ids = sorted({m.item_id for m, r in serious
                           if kb.condition_classes[r.condition_class].label.lower() in labels})
        asked = ", ".join(dict.fromkeys(labels))
        record = ("No condition information on record" if what_unknown == "conditions"
                  else "No age on record")
        findings.append(_finding(
            kb, "MC005", what_unknown,
            f"The patient's {what_unknown} {'are' if what_unknown == 'conditions' else 'is'} not available; "
            f"{', '.join(meds_asked)} should not be given in: {asked}",
            [Evidence(kind="patient_record", ref=what_unknown, text=record)], item_ids))
    if unrecognised:
        names = ", ".join(c.name for c in unrecognised)
        asked = sorted({m.label for m, _r in serious})
        findings.append(_finding(
            kb, "MC006", names,
            f"Recorded condition(s) {names} could not be matched to a known condition; "
            f"{', '.join(asked)} could be unsafe in some conditions",
            [Evidence(kind="patient_record", ref=f"condition:{c.name}", text=f"Recorded condition: {c.name}")
             for c in unrecognised],
            sorted({m.item_id for m, _r in serious})))
    return findings
