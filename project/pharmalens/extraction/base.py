"""Provider-neutral extraction interface.

A provider turns one prescription image into an ExtractionOutput. Everything
safety-relevant that happens afterwards (review triggers, reconciliation,
screening) is deterministic and provider-independent.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Literal

from pydantic import BaseModel

from ..config import Settings
from ..contracts.extraction import (
    Confidence,
    ExtractedField,
    ExtractedItem,
    ExtractionOutput,
    ImageQuality,
    ReasonCode,
)
from ..kb.loader import KnowledgeBase


class ProviderError(RuntimeError):
    """The provider could not produce an extraction. Staff enter the lines by hand instead."""


# --- Wire schema ------------------------------------------------------------------
# Kept to what every provider's structured-output feature accepts: no recursion,
# no numeric or string constraints, every property present (nullable by union).

class LlmField(BaseModel):
    value: str | None
    raw_text: str | None
    confidence: Confidence
    needs_review: bool
    review_reasons: list[ReasonCode]


class LlmItem(BaseModel):
    line_no: int
    drug_name: LlmField
    strength: LlmField
    form: LlmField
    dose: LlmField
    frequency: LlmField
    duration: LlmField
    route: LlmField
    timing: LlmField
    quantity: LlmField
    as_needed: bool
    # [x1, y1, x2, y2] in pixels of the image as sent, around the whole line; null if unsure.
    bbox: list[int] | None


MAX_OUTPUT_TOKENS = 16000  # room for a long prescription plus any model reasoning


class LlmExtraction(BaseModel):
    prescriber: LlmField
    date: LlmField
    items: list[LlmItem]
    unreadable_regions: list[str]
    image_quality: Literal["good", "fair", "poor"]


def _field(raw: LlmField) -> ExtractedField:
    value = raw.value.strip() if isinstance(raw.value, str) and raw.value.strip() else None
    return ExtractedField(
        value=value,
        raw_text=raw.raw_text,
        confidence=raw.confidence,
        needs_review=raw.needs_review,
        review_reasons=list(dict.fromkeys(raw.review_reasons)),
    )


def from_wire(
    wire: LlmExtraction, prescription_id: str, source_image: str | None, width: int, height: int
) -> ExtractionOutput:
    items: list[ExtractedItem] = []
    for position, raw in enumerate(wire.items, start=1):
        bbox = None
        if raw.bbox and len(raw.bbox) == 4:
            x1, y1, x2, y2 = (int(v) for v in raw.bbox)
            x1, x2 = sorted((max(0, min(x1, width)), max(0, min(x2, width))))
            y1, y2 = sorted((max(0, min(y1, height)), max(0, min(y2, height))))
            if x2 - x1 >= 4 and y2 - y1 >= 4:
                bbox = [x1, y1, x2, y2]
        items.append(
            ExtractedItem(
                line_no=position,  # renumbered so line numbers are always 1..n and unique
                drug_name=_field(raw.drug_name),
                strength=_field(raw.strength),
                form=_field(raw.form),
                dose=_field(raw.dose),
                frequency=_field(raw.frequency),
                duration=_field(raw.duration),
                route=_field(raw.route),
                timing=_field(raw.timing),
                quantity=_field(raw.quantity),
                as_needed=ExtractedField(value=bool(raw.as_needed)),
                bbox=bbox,
            )
        )
    quality: ImageQuality = wire.image_quality
    return ExtractionOutput(
        prescription_id=prescription_id,
        source_image=source_image,
        prescriber=_field(wire.prescriber),
        date=_field(wire.date),
        items=items,
        unreadable_regions=list(wire.unreadable_regions),
        image_quality=quality,
    )


class ExtractionProvider(ABC):
    name: str = "base"
    #: True when images leave this machine for a third-party API.
    external: bool = True

    @abstractmethod
    async def extract(
        self, *, image: bytes, media_type: str, width: int, height: int, prescription_id: str,
        source_image: str | None, kb: KnowledgeBase,
    ) -> ExtractionOutput: ...


def get_provider(settings: Settings) -> ExtractionProvider:
    name = settings.extractor_provider.strip().lower()
    if name == "mock":
        from .mock import MockProvider

        return MockProvider(settings.data_dir)
    if name == "anthropic":
        from .anthropic_provider import AnthropicProvider

        return AnthropicProvider(model=settings.anthropic_model, api_key=settings.anthropic_api_key)
    if name == "openai":
        from .openai_provider import OpenAIProvider

        return OpenAIProvider(model=settings.openai_model, api_key=settings.openai_api_key)
    if name == "gemini":
        from .gemini_provider import GeminiProvider

        return GeminiProvider(model=settings.gemini_model, api_key=settings.gemini_api_key)
    raise ProviderError(f"Unknown EXTRACTOR_PROVIDER {settings.extractor_provider!r}")
