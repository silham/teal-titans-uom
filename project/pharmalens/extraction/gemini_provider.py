"""Gemini vision extraction with schema-constrained JSON output."""

from __future__ import annotations

import asyncio

from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from ..contracts.extraction import ExtractionOutput
from ..kb.loader import KnowledgeBase
from .base import MAX_OUTPUT_TOKENS, ExtractionProvider, LlmExtraction, ProviderError, from_wire
from .prompt import BBOX_NORMALISED, USER_PROMPT_NORMALISED, system_prompt

RETRY_PAUSES_S = (3.0, 10.0)
_STOPPED_NORMALLY = {"STOP", "FINISH_REASON_UNSPECIFIED"}


def _to_pixels(box: list[int] | None, width: int, height: int) -> list[int] | None:
    """Gemini reports [ymin, xmin, ymax, xmax] on a 0-1000 scale; the app stores [x1, y1, x2, y2] in pixels."""
    if not box or len(box) != 4:
        return None
    ymin, xmin, ymax, xmax = (max(0.0, min(1000.0, float(v))) for v in box)
    return [round(xmin / 1000 * width), round(ymin / 1000 * height),
            round(xmax / 1000 * width), round(ymax / 1000 * height)]


class GeminiProvider(ExtractionProvider):
    name = "gemini"
    external = True

    def __init__(self, model: str, api_key: str = "") -> None:
        if not model:
            raise ProviderError("GEMINI_MODEL is not set. Put the model ID in .env (see .env.example).")
        if not api_key:
            raise ProviderError("GEMINI_API_KEY is not set. Put the key in .env (see .env.example).")
        self._model = model
        self._client = genai.Client(api_key=api_key)

    async def extract(
        self, *, image: bytes, media_type: str, width: int, height: int, prescription_id: str,
        source_image: str | None, kb: KnowledgeBase,
    ) -> ExtractionOutput:
        config = types.GenerateContentConfig(
            system_instruction=system_prompt(kb.glossary, BBOX_NORMALISED),
            response_mime_type="application/json",
            response_json_schema=LlmExtraction.model_json_schema(),
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
        contents = [types.Part.from_bytes(data=image, mime_type=media_type), USER_PROMPT_NORMALISED]
        response = None
        for attempt, pause in enumerate((*RETRY_PAUSES_S, None)):
            try:
                response = await self._client.aio.models.generate_content(
                    model=self._model, contents=contents, config=config)
                break
            except errors.ClientError as exc:
                if exc.code in (401, 403):
                    raise ProviderError("The Gemini API rejected the credentials.") from exc
                if exc.code == 429:
                    raise ProviderError("The Gemini API rate limit or quota was reached; try again shortly.") from exc
                raise ProviderError(f"The Gemini API rejected the request ({exc.code}): {exc.message}") from exc
            except errors.APIError as exc:
                # 5xx (often "model overloaded") is usually brief: retry a couple of times before giving up.
                if pause is None:
                    raise ProviderError(
                        f"The Gemini API returned an error ({exc.code}) after {attempt + 1} attempts.") from exc
                await asyncio.sleep(pause)
            except OSError as exc:  # connection failures surface as transport errors
                raise ProviderError("Could not reach the Gemini API.") from exc

        feedback = getattr(response, "prompt_feedback", None)
        if feedback is not None and getattr(feedback, "block_reason", None):
            raise ProviderError("The model declined to read this image.")
        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            raise ProviderError("The model did not return a reading.")
        finish = getattr(candidates[0], "finish_reason", None)
        finish_name = getattr(finish, "name", finish)
        if finish_name == "MAX_TOKENS":
            raise ProviderError("The model's reading was cut off before it finished.")
        if finish_name is not None and finish_name not in _STOPPED_NORMALLY:
            raise ProviderError(f"The model stopped without a usable reading ({finish_name}).")

        text = response.text
        if not text:
            raise ProviderError("The model did not return a structured reading.")
        try:
            wire = LlmExtraction.model_validate_json(text)
        except ValidationError as exc:
            raise ProviderError("The model's reading did not match the expected structure.") from exc
        for item in wire.items:
            item.bbox = _to_pixels(item.bbox, width, height)
        return from_wire(wire, prescription_id, source_image, width, height)
