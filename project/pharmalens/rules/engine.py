"""Clinical Evidence agent: the deterministic screening engine."""

from __future__ import annotations

from ..contracts.finding import Finding, ScreeningResult, derive_outcome
from ..contracts.medication import ReconciledMedication
from ..contracts.patient import PatientContext
from ..kb.loader import KnowledgeBase
from .allergy import check_allergies
from .common import Lines
from .contraindications import check_contraindications
from .doses import check_doses
from .duplicates import check_duplicates, reported_totals
from .interactions import check_interactions
from .merge import merge_findings, order_findings
from .missing_context import check_missing_context


def screen(
    meds: list[ReconciledMedication],
    patient: PatientContext,
    kb: KnowledgeBase,
    lines: Lines | None = None,
) -> ScreeningResult:
    """Apply every curated rule to the reconciled medicines and patient context.

    `meds` holds the newly prescribed lines and the patient's current medicines.
    Unresolved medicines are not screened; they surface as missing context.
    """
    lines = lines or {}
    screenable = [m for m in meds if m.resolved]

    allergy_findings, unrecognised = check_allergies(screenable, patient, kb, lines)
    condition_findings, unrecognised_conditions = check_contraindications(screenable, patient, kb, lines)
    duplicate_findings = check_duplicates(screenable, kb, lines)
    findings: list[Finding] = [
        *allergy_findings,
        *condition_findings,
        *check_interactions(screenable, kb, lines),
        *check_doses(screenable, patient, kb, lines, reported_totals(duplicate_findings, kb)),
        *duplicate_findings,
        *check_missing_context(meds, patient, unrecognised, kb, lines, unrecognised_conditions),
    ]
    findings = order_findings(merge_findings(findings))
    _cite_added_products(findings, meds, kb)
    return ScreeningResult(findings=findings, outcome=derive_outcome(findings), kb_version=kb.version)


def _cite_added_products(findings: list[Finding], meds: list[ReconciledMedication], kb: KnowledgeBase) -> None:
    """A medicine identified through an approved entry (not the curated catalogue) says so in the finding."""
    added = {m.item_id: kb.drugs[m.catalogue_id] for m in meds
             if m.catalogue_id in kb.drugs and kb.drugs[m.catalogue_id].entry_id}
    for finding in findings:
        for item_id in finding.item_ids:
            drug = added.get(item_id)
            if drug and drug.source not in finding.sources:
                finding.sources.append(drug.source)
