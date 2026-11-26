"""Deterministic review triggers (docs/research/vision_extraction.md §5).

These run after any provider and decide which fields a person must confirm. A
model can add a flag, but a missing flag never clears a field: the checks here
apply whatever the model said.
"""

from __future__ import annotations

from ..agents.medication_identity import reconcile_item
from ..contracts.extraction import ExtractedField, ExtractedItem, ExtractionOutput
from ..kb.glossary import parse_frequency
from ..kb.loader import KnowledgeBase
from ..kb.strength import compare_strength, parse_strength

REQUIRED_FIELDS = ("drug_name", "strength", "dose", "frequency")
ALL_FIELDS = ("drug_name", "strength", "form", "dose", "frequency", "duration", "route", "timing", "quantity")

_ERROR_PRONE_CATEGORIES = {
    "strength": ("unit",),
    "dose": ("unit",),
    "frequency": ("frequency",),
    "timing": ("frequency",),
    "route": ("route",),
    "form": ("release",),
}


def _check_item(item: ExtractedItem, kb: KnowledgeBase, entry_mode: str) -> None:
    from_image = entry_mode == "image"

    for name in REQUIRED_FIELDS:
        field: ExtractedField = getattr(item, name)
        if field.text is None:
            field.flag("missing_required")

    # Drug name and strength are always shown for one-click confirmation when read from an image.
    if from_image:
        item.drug_name.flag("always_confirm_drug")
        item.strength.flag("always_confirm_strength")

    if item.drug_name.text:
        med = reconcile_item(item, kb)
        if med.match == "unresolved":
            item.drug_name.flag("not_in_catalogue")
        elif med.match == "fuzzy":
            item.drug_name.flag("lookalike_drug")
        if med.resolved and item.strength.text:
            if parse_strength(item.strength.text) is None:
                item.strength.flag("unknown_abbreviation")
            elif compare_strength(item.strength.text, kb.drugs[med.catalogue_id].strength) == "implausible":
                item.strength.flag("strength_not_available")

    for name, categories in _ERROR_PRONE_CATEGORIES.items():
        field = getattr(item, name)
        written = field.raw_text or field.text
        if kb.glossary.error_prone_hits(written, categories):
            field.flag("error_prone_abbreviation")

    if item.frequency.text:
        parsed = parse_frequency(item.frequency.text, kb.glossary)
        if not ({"per_day", "interval_h", "as_needed"} & parsed.keys()):
            item.frequency.flag("unknown_abbreviation")

    for name in ALL_FIELDS:
        field = getattr(item, name)
        if field.confidence == "low" and field.text is not None:
            field.flag("model_flagged")
        if field.needs_review and not field.review_reasons:
            field.flag("model_flagged")


def apply_review_triggers(extraction: ExtractionOutput, kb: KnowledgeBase, entry_mode: str) -> ExtractionOutput:
    checked = extraction.model_copy(deep=True)
    for item in checked.items:
        _check_item(item, kb, entry_mode)
    return checked


def flagged_fields(extraction: ExtractionOutput) -> list[tuple[int, str]]:
    return [
        (item.line_no, name)
        for item in extraction.items
        for name in ALL_FIELDS
        if getattr(item, name).needs_review
    ]


def needs_confirmation(extraction: ExtractionOutput, entry_mode: str, context_requests: list) -> bool:
    return bool(
        entry_mode == "image"
        or not extraction.items
        or flagged_fields(extraction)
        or context_requests
    )
