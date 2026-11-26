"""Missing-context findings: unknown never becomes a guess, it becomes "requires review"."""

from __future__ import annotations

from ..contracts.finding import Evidence, Finding
from ..contracts.medication import ReconciledMedication
from ..contracts.patient import Allergy, PatientContext
from ..kb.loader import KnowledgeBase
from .common import Lines, line_evidence, rule_evidence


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
    return findings
