"""Prescription lines typed by a person (pharmacy staff, or a doctor writing an e-prescription)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..contracts.extraction import ExtractedField, ExtractedItem, ExtractionOutput

MAX_LINES = 20


class TypedItem(BaseModel):
    drug_name: str = Field(min_length=1, max_length=120)
    strength: str | None = Field(default=None, max_length=60)
    form: str | None = Field(default=None, max_length=40)
    dose: str | None = Field(default=None, max_length=40)
    frequency: str | None = Field(default=None, max_length=60)
    duration: str | None = Field(default=None, max_length=40)
    as_needed: bool = False

    def cleaned(self) -> dict:
        """The line as stored: trimmed, with empty fields as None."""
        out = {k: (v.strip() or None) if isinstance(v, str) else v for k, v in self.model_dump().items()}
        return out


def typed_extraction(prescription_id: str, items: list[TypedItem]) -> ExtractionOutput:
    return ExtractionOutput(
        prescription_id=prescription_id,
        items=[
            ExtractedItem(
                line_no=number,
                drug_name=ExtractedField.typed(item.drug_name.strip()),
                strength=ExtractedField.typed((item.strength or "").strip() or None),
                form=ExtractedField.typed((item.form or "").strip() or None),
                dose=ExtractedField.typed((item.dose or "").strip() or None),
                frequency=ExtractedField.typed((item.frequency or "").strip() or None),
                duration=ExtractedField.typed((item.duration or "").strip() or None),
                as_needed=ExtractedField(value=item.as_needed),
            )
            for number, item in enumerate(items, start=1)
        ],
    )
