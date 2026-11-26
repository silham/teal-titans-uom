"""Placeholders for providers that are not implemented yet.

To add one: subclass ExtractionProvider, send the image with `prompt.system_prompt`
and the `LlmExtraction` schema through the provider's structured-output feature,
convert with `from_wire`, and register it in `base.get_provider`.
"""

from __future__ import annotations

from ..contracts.extraction import ExtractionOutput
from ..kb.loader import KnowledgeBase
from .base import ExtractionProvider, ProviderError


class NotImplementedProvider(ExtractionProvider):
    def __init__(self, name: str) -> None:
        self.name = name

    async def extract(
        self, *, image: bytes, media_type: str, width: int, height: int, prescription_id: str,
        source_image: str | None, kb: KnowledgeBase,
    ) -> ExtractionOutput:
        raise ProviderError(
            f"The '{self.name}' extraction provider is not implemented yet. "
            "Set EXTRACTOR_PROVIDER to 'mock' or 'anthropic'."
        )
