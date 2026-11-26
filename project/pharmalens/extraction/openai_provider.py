"""OpenAI vision extraction with schema-constrained output (Responses API)."""

from __future__ import annotations

import base64

import openai

from ..contracts.extraction import ExtractionOutput
from ..kb.loader import KnowledgeBase
from .base import MAX_OUTPUT_TOKENS, ExtractionProvider, LlmExtraction, ProviderError, from_wire
from .prompt import USER_PROMPT, system_prompt


class OpenAIProvider(ExtractionProvider):
    name = "openai"
    external = True

    def __init__(self, model: str, api_key: str = "") -> None:
        if not model:
            raise ProviderError("OPENAI_MODEL is not set. Put the model ID in .env (see .env.example).")
        if not api_key:
            raise ProviderError("OPENAI_API_KEY is not set. Put the key in .env (see .env.example).")
        self._model = model
        self._client = openai.AsyncOpenAI(api_key=api_key)

    async def extract(
        self, *, image: bytes, media_type: str, width: int, height: int, prescription_id: str,
        source_image: str | None, kb: KnowledgeBase,
    ) -> ExtractionOutput:
        data_url = f"data:{media_type};base64,{base64.b64encode(image).decode('ascii')}"
        try:
            response = await self._client.responses.parse(
                model=self._model,
                input=[
                    {"role": "system", "content": system_prompt(kb.glossary)},
                    {
                        "role": "user",
                        "content": [
                            {"type": "input_text", "text": USER_PROMPT.format(width=width, height=height)},
                            {"type": "input_image", "image_url": data_url, "detail": "high"},
                        ],
                    },
                ],
                text_format=LlmExtraction,
                max_output_tokens=MAX_OUTPUT_TOKENS,
                store=False,  # do not keep the prescription image in the provider's response history
            )
        except openai.AuthenticationError as exc:
            raise ProviderError("The OpenAI API rejected the credentials.") from exc
        except openai.RateLimitError as exc:
            raise ProviderError("The OpenAI API rate limit or quota was reached; try again shortly.") from exc
        except openai.BadRequestError as exc:
            raise ProviderError(f"The OpenAI API rejected the request: {exc.message}") from exc
        except openai.APIStatusError as exc:
            raise ProviderError(f"The OpenAI API returned an error ({exc.status_code}).") from exc
        except openai.APIConnectionError as exc:
            raise ProviderError("Could not reach the OpenAI API.") from exc

        if getattr(response, "status", None) == "incomplete":
            reason = getattr(getattr(response, "incomplete_details", None), "reason", None) or "unknown reason"
            raise ProviderError(f"The model's reading was cut off before it finished ({reason}).")
        for item in getattr(response, "output", None) or []:
            if getattr(item, "type", None) != "message":
                continue
            for part in getattr(item, "content", None) or []:
                if getattr(part, "type", None) == "refusal":
                    raise ProviderError("The model declined to read this image.")
        wire = response.output_parsed
        if wire is None:
            raise ProviderError("The model did not return a structured reading.")
        return from_wire(wire, prescription_id, source_image, width, height)
