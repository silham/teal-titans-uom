"""Extraction output: what the Prescription Understanding agent produces.

Follows docs/research/extraction_schema.md, with three additions agreed in
docs/DATA_CONTRACTS.md: `timing`, `quantity` and a per-line `bbox`.
"""

from __future__ import annotations

from typing import Literal, get_args

from pydantic import BaseModel, Field

Confidence = Literal["high", "medium", "low"]

ReasonCode = Literal[
    "always_confirm_drug",
    "always_confirm_strength",
    "error_prone_abbreviation",
    "unknown_abbreviation",
    "illegible",
    "missing_required",
    "not_in_catalogue",
    "lookalike_drug",
    "strength_not_available",
    "runs_disagree",
    "low_ocr_confidence",
    "inferred_from_form",
    "model_flagged",
]
REASON_CODES: tuple[str, ...] = get_args(ReasonCode)

ImageQuality = Literal["good", "fair", "poor"]


class ExtractedField(BaseModel):
    """One extracted value. `raw_text` is never dropped."""

    value: str | bool | None = None
    raw_text: str | None = None
    confidence: Confidence = "high"
    needs_review: bool = False
    review_reasons: list[ReasonCode] = Field(default_factory=list)

    @classmethod
    def typed(cls, value: str | bool | None) -> "ExtractedField":
        """A field typed in by staff: the text is its own evidence."""
        raw = None if value is None or isinstance(value, bool) else str(value)
        return cls(value=value, raw_text=raw, confidence="high")

    def flag(self, reason: ReasonCode) -> None:
        self.needs_review = True
        if reason not in self.review_reasons:
            self.review_reasons.append(reason)

    @property
    def text(self) -> str | None:
        """The value as text, or None when absent or boolean."""
        if self.value is None or isinstance(self.value, bool):
            return None
        text = str(self.value).strip()
        return text or None


def _empty() -> ExtractedField:
    return ExtractedField()


class ExtractedItem(BaseModel):
    """One medication line. `drug_name.value` is the name as read, not an ingredient."""

    line_no: int
    drug_name: ExtractedField
    strength: ExtractedField = Field(default_factory=_empty)
    form: ExtractedField = Field(default_factory=_empty)
    dose: ExtractedField = Field(default_factory=_empty)
    frequency: ExtractedField = Field(default_factory=_empty)
    duration: ExtractedField = Field(default_factory=_empty)
    route: ExtractedField = Field(default_factory=_empty)
    as_needed: ExtractedField = Field(default_factory=lambda: ExtractedField(value=False))
    timing: ExtractedField = Field(default_factory=_empty)
    quantity: ExtractedField = Field(default_factory=_empty)
    # [x1, y1, x2, y2] in pixels of the stored image; one box per line.
    bbox: list[int] | None = None


class ExtractionOutput(BaseModel):
    prescription_id: str
    source_image: str | None = None
    prescriber: ExtractedField = Field(default_factory=_empty)
    date: ExtractedField = Field(default_factory=_empty)
    items: list[ExtractedItem] = Field(default_factory=list)
    unreadable_regions: list[str] = Field(default_factory=list)
    image_quality: ImageQuality | None = None
