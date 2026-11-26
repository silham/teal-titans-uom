"""Claude vision extraction with schema-constrained output."""

from __future__ import annotations

import base64

import anthropic

from ..contracts.extraction import ExtractionOutput
from ..kb.loader import KnowledgeBase
from .base import ExtractionProvider, LlmExtraction, ProviderError, from_wire
from .prompt import USER_PROMPT, system_prompt


class AnthropicProvider(ExtractionProvider):
    name = "anthropic"
    external = True

    def __init__(self, model: str, api_key: str = "") -> None:
        if not model:
            raise ProviderError("ANTHROPIC_MODEL is not set. Put the model ID in .env (see .env.example).")
        self._model = model
        # With no explicit key the SDK resolves credentials from the environment.
        self._client = anthropic.AsyncAnthropic(api_key=api_key) if api_key else anthropic.AsyncAnthropic()

    async def extract(
        self, *, image: bytes, media_type: str, width: int, height: int, prescription_id: str,
        source_image: str | None, kb: KnowledgeBase,
    ) -> ExtractionOutput:
        try:
            response = await self._client.messages.parse(
                model=self._model,
                max_tokens=16000,
                system=system_prompt(kb.glossary),
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": media_type,
                                    "data": base64.standard_b64encode(image).decode("ascii"),
                                },
                            },
                            {"type": "text", "text": USER_PROMPT.format(width=width, height=height)},
                        ],
                    }
                ],
                output_format=LlmExtraction,
            )
        except anthropic.AuthenticationError as exc:
            raise ProviderError("The Anthropic API rejected the credentials.") from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError("The Anthropic API rate limit was reached; try again shortly.") from exc
        except anthropic.BadRequestError as exc:
            raise ProviderError(f"The Anthropic API rejected the request: {exc.message}") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"The Anthropic API returned an error ({exc.status_code}).") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError("Could not reach the Anthropic API.") from exc

        if response.stop_reason == "refusal":
            raise ProviderError("The model declined to read this image.")
        if response.stop_reason == "max_tokens":
            raise ProviderError("The model's reading was cut off before it finished.")
        wire = response.parsed_output
        if wire is None:
            raise ProviderError("The model did not return a structured reading.")
        return from_wire(wire, prescription_id, source_image, width, height)
