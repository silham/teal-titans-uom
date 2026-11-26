"""Stages 2-4 as one pure function: Reconcile -> Contextualize -> Screen.

No graph, database or model is involved, so the same code path serves the
LangGraph nodes, the REST slice and the screening-only evaluation.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from .agents.medication_identity import reconcile_active, reconcile_item
from .contracts.extraction import ExtractionOutput
from .contracts.finding import Evidence, ScreeningResult
from .contracts.medication import ReconciledMedication
from .contracts.patient import PatientContext
from .kb.loader import KnowledgeBase
from .rules.engine import screen


class PipelineResult(BaseModel):
    medications: list[ReconciledMedication] = Field(default_factory=list)
    screening: ScreeningResult


def reconcile_all(
    extraction: ExtractionOutput, patient: PatientContext, kb: KnowledgeBase
) -> tuple[list[ReconciledMedication], dict[str, Evidence]]:
    meds: list[ReconciledMedication] = []
    lines: dict[str, Evidence] = {}
    for item in extraction.items:
        med = reconcile_item(item, kb)
        meds.append(med)
        parts = [item.drug_name.text, item.strength.text, item.dose.text, item.frequency.text, item.duration.text]
        raw = [item.drug_name.raw_text, item.strength.raw_text, item.dose.raw_text,
               item.frequency.raw_text, item.duration.raw_text]
        lines[med.item_id] = Evidence(
            kind="prescription_line",
            ref=med.item_id,
            text=f"Line {item.line_no}: " + " ".join(p for p in parts if p),
            raw_text=" ".join(r for r in raw if r) or None,
            bbox=item.bbox,
        )
    for index, active in enumerate(patient.active_medications or [], start=1):
        med = reconcile_active(index, active, kb)
        meds.append(med)
        detail = " ".join(p for p in (active.name, active.strength, active.dose, active.frequency) if p)
        lines[med.item_id] = Evidence(
            kind="patient_record", ref=med.item_id, text=f"Current medicine: {detail}"
        )
    return meds, lines


def run_screening(extraction: ExtractionOutput, patient: PatientContext, kb: KnowledgeBase) -> PipelineResult:
    meds, lines = reconcile_all(extraction, patient, kb)
    return PipelineResult(medications=meds, screening=screen(meds, patient, kb, lines))
