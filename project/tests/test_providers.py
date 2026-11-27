"""Provider adapters, exercised with fake SDK clients (no network, no API keys)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from pharmalens.config import Settings
from pharmalens.extraction.base import LlmExtraction, LlmField, LlmItem, ProviderError, get_provider
from pharmalens.extraction import gemini_provider as gemini_module
from pharmalens.extraction.gemini_provider import GeminiProvider, _to_pixels
from pharmalens.extraction.openai_provider import OpenAIProvider

CALL = dict(image=b"\x89PNG fake", media_type="image/png", width=1000, height=640,
            prescription_id="rx_t", source_image="rx_t.png")


def field(value, raw=None, **extra) -> LlmField:
    return LlmField(value=value, raw_text=raw or value, confidence="high", needs_review=False, review_reasons=[], **extra)


def wire(bbox) -> LlmExtraction:
    empty = field(None)
    return LlmExtraction(
        prescriber=field("Dr. A. Perera"), date=field("2026-11-20"), unreadable_regions=[], image_quality="good",
        items=[LlmItem(line_no=7, drug_name=field("Amoxil"), strength=field("500 mg", "500mg"), form=field("capsule", "Cap."),
                       dose=field("1"), frequency=field("3/day", "TDS"), duration=field("5 days", "x 5/7"),
                       route=empty, timing=field("after food", "PC"), quantity=empty, as_needed=False, bbox=bbox)],
    )


class Recorder:
    """Stands in for an SDK method: records the call and returns or raises what it was given."""

    def __init__(self, result):
        self.result, self.kwargs = result, None

    async def __call__(self, **kwargs):
        self.kwargs = kwargs
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


# --- registry and configuration ---------------------------------------------------

@pytest.mark.parametrize("name, cls", [("openai", OpenAIProvider), ("gemini", GeminiProvider)])
def test_registry_builds_each_provider(name, cls):
    settings = Settings(extractor_provider=name, openai_model="m", openai_api_key="k", gemini_model="m", gemini_api_key="k")
    provider = get_provider(settings)
    assert isinstance(provider, cls) and provider.name == name and provider.external is True


@pytest.mark.parametrize("name, missing", [
    ("openai", "OPENAI_MODEL"), ("gemini", "GEMINI_MODEL"),
])
def test_missing_model_is_a_clear_configuration_error(name, missing):
    with pytest.raises(ProviderError, match=missing):
        get_provider(Settings(extractor_provider=name, openai_api_key="k", gemini_api_key="k",
                              openai_model="", gemini_model=""))


@pytest.mark.parametrize("name, missing", [("openai", "OPENAI_API_KEY"), ("gemini", "GEMINI_API_KEY")])
def test_missing_key_is_a_clear_configuration_error(name, missing):
    with pytest.raises(ProviderError, match=missing):
        # keys passed as empty on purpose: the environment may hold a real one
        get_provider(Settings(extractor_provider=name, openai_model="m", gemini_model="m",
                              openai_api_key="", gemini_api_key=""))


def test_unknown_provider_is_rejected():
    with pytest.raises(ProviderError, match="Unknown EXTRACTOR_PROVIDER"):
        get_provider(Settings(extractor_provider="llama"))


# --- OpenAI -----------------------------------------------------------------------

def openai_provider(result) -> tuple[OpenAIProvider, Recorder]:
    provider = OpenAIProvider(model="test-model", api_key="k")
    recorder = Recorder(result)
    provider._client = SimpleNamespace(responses=SimpleNamespace(parse=recorder))
    return provider, recorder


async def test_openai_sends_image_and_schema_and_converts_the_reading(kb):
    response = SimpleNamespace(status="completed", output=[], output_parsed=wire([70, 222, 600, 262]))
    provider, call = openai_provider(response)
    extraction = await provider.extract(kb=kb, **CALL)

    assert call.kwargs["model"] == "test-model" and call.kwargs["text_format"] is LlmExtraction
    assert call.kwargs["store"] is False
    system, user = call.kwargs["input"]
    assert system["role"] == "system" and "in pixels of this image" in system["content"]
    assert "TDS / TID = three times daily" in system["content"]
    text, image = user["content"]
    assert text["type"] == "input_text" and "1000 x 640" in text["text"]
    assert image["type"] == "input_image" and image["image_url"].startswith("data:image/png;base64,")

    item = extraction.items[0]
    assert item.line_no == 1  # renumbered
    assert (item.drug_name.value, item.strength.raw_text, item.timing.value) == ("Amoxil", "500mg", "after food")
    assert item.bbox == [70, 222, 600, 262] and extraction.prescription_id == "rx_t"


async def test_openai_refusal_incomplete_and_empty_become_provider_errors(kb):
    refusal = SimpleNamespace(status="completed", output_parsed=None, output=[
        SimpleNamespace(type="message", content=[SimpleNamespace(type="refusal", refusal="no")])])
    with pytest.raises(ProviderError, match="declined"):
        await openai_provider(refusal)[0].extract(kb=kb, **CALL)
    cut = SimpleNamespace(status="incomplete", incomplete_details=SimpleNamespace(reason="max_output_tokens"), output=[], output_parsed=None)
    with pytest.raises(ProviderError, match="cut off"):
        await openai_provider(cut)[0].extract(kb=kb, **CALL)
    with pytest.raises(ProviderError, match="structured reading"):
        await openai_provider(SimpleNamespace(status="completed", output=[], output_parsed=None))[0].extract(kb=kb, **CALL)


async def test_openai_api_errors_become_provider_errors(kb):
    import httpx
    import openai

    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    rate = openai.RateLimitError("slow down", response=httpx.Response(429, request=request), body=None)
    with pytest.raises(ProviderError, match="rate limit"):
        await openai_provider(rate)[0].extract(kb=kb, **CALL)
    with pytest.raises(ProviderError, match="Could not reach"):
        await openai_provider(openai.APIConnectionError(request=request))[0].extract(kb=kb, **CALL)


# --- Gemini -----------------------------------------------------------------------

def gemini_provider(result) -> tuple[GeminiProvider, Recorder]:
    provider = GeminiProvider(model="test-model", api_key="k")
    recorder = Recorder(result)
    provider._client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=recorder)))
    return provider, recorder


def gemini_response(text, finish="STOP", block=None):
    return SimpleNamespace(
        text=text, prompt_feedback=SimpleNamespace(block_reason=block) if block else None,
        candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name=finish))],
    )


def test_gemini_boxes_are_descaled_and_reordered():
    # [ymin, xmin, ymax, xmax] on 0-1000 -> [x1, y1, x2, y2] in pixels of a 1000 x 640 image
    assert _to_pixels([350, 70, 410, 600], 1000, 640) == [70, 224, 600, 262]
    assert _to_pixels([0, 0, 1200, 1000], 1000, 640) == [0, 0, 1000, 640]  # clamped
    assert _to_pixels(None, 1000, 640) is None and _to_pixels([1, 2, 3], 1000, 640) is None


async def test_gemini_sends_image_and_schema_and_converts_the_reading(kb):
    provider, call = gemini_provider(gemini_response(wire([350, 70, 410, 600]).model_dump_json()))
    extraction = await provider.extract(kb=kb, **CALL)

    assert call.kwargs["model"] == "test-model"
    part, prompt = call.kwargs["contents"]
    assert part.inline_data.mime_type == "image/png" and part.inline_data.data == CALL["image"]
    assert "0-1000" in prompt
    config = call.kwargs["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema["properties"]["items"]["type"] == "array"
    assert "[ymin, xmin, ymax, xmax]" in config.system_instruction and "in pixels of this image" not in config.system_instruction

    item = extraction.items[0]
    assert item.bbox == [70, 224, 600, 262]
    assert (item.drug_name.value, item.frequency.raw_text, item.as_needed.value) == ("Amoxil", "TDS", False)


@pytest.mark.parametrize("response, message", [
    (gemini_response("{}", finish="MAX_TOKENS"), "cut off"),
    (gemini_response("{}", finish="SAFETY"), "SAFETY"),
    (gemini_response("{}", block="SAFETY"), "declined"),
    (gemini_response(""), "structured reading"),
    (gemini_response('{"items": "nope"}'), "expected structure"),
    (SimpleNamespace(text=None, prompt_feedback=None, candidates=[]), "did not return a reading"),
])
async def test_gemini_bad_responses_become_provider_errors(kb, response, message):
    with pytest.raises(ProviderError, match=message):
        await gemini_provider(response)[0].extract(kb=kb, **CALL)


async def test_gemini_api_errors_become_provider_errors(kb, monkeypatch):
    from google.genai import errors

    quota = errors.ClientError(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED"}})
    with pytest.raises(ProviderError, match="rate limit or quota"):
        await gemini_provider(quota)[0].extract(kb=kb, **CALL)
    monkeypatch.setattr(gemini_module, "RETRY_PAUSES_S", (0.0, 0.0))
    server = errors.ServerError(503, {"error": {"message": "down", "status": "UNAVAILABLE"}})
    with pytest.raises(ProviderError, match=r"503\) after 3 attempts"):
        await gemini_provider(server)[0].extract(kb=kb, **CALL)


async def test_gemini_retries_a_server_error_then_succeeds(kb, monkeypatch):
    from google.genai import errors

    monkeypatch.setattr(gemini_module, "RETRY_PAUSES_S", (0.0, 0.0))
    provider = GeminiProvider(model="test-model", api_key="k")
    outcomes = [errors.ServerError(503, {"error": {"message": "overloaded", "status": "UNAVAILABLE"}}),
                gemini_response(wire(None).model_dump_json())]

    async def flaky(**_kwargs):
        result = outcomes.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    provider._client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=flaky)))
    extraction = await provider.extract(kb=kb, **CALL)
    assert extraction.items[0].drug_name.value == "Amoxil" and outcomes == []


# --- monitoring triage --------------------------------------------------------------

def triage_facts():
    from pharmalens.monitoring.triage import CaseFacts, TriageInput

    return TriageInput(rules={"refused_codes": "Codes that did not work."}, cases=[CaseFacts(
        case="case-1", subject="member-1", rule="refused_codes", subject_kind="member", severity="high",
        access_paused=True, hours_counted=24, hours_since_raised=0, metrics={"refused_codes": 31})])


async def test_openai_triage_sends_counts_only_and_reads_the_structured_reply():
    from pharmalens.monitoring.triage import CaseTriage, OpenAITriage, SYSTEM_PROMPT, TriageOutput

    reply = TriageOutput(cases=[CaseTriage(case="case-1", priority=1, suggestion="review_now", summary="31 codes.")])
    provider = OpenAITriage(model="test-model", api_key="k")
    recorder = Recorder(SimpleNamespace(output_parsed=reply))
    provider._client = SimpleNamespace(responses=SimpleNamespace(parse=recorder))
    assert await provider.triage(triage_facts()) == reply
    assert recorder.kwargs["text_format"] is TriageOutput and recorder.kwargs["store"] is False
    system, user = recorder.kwargs["input"]
    assert system["content"] == SYSTEM_PROMPT and '"refused_codes":31' in user["content"]


async def test_anthropic_triage_refuses_a_cut_off_or_refused_reply():
    from pharmalens.monitoring.triage import AnthropicTriage, CaseTriage, TriageOutput

    reply = TriageOutput(cases=[CaseTriage(case="case-1", priority=9, suggestion="review_now", summary="x" * 900)])
    provider = AnthropicTriage(model="test-model", api_key="k")
    recorder = Recorder(SimpleNamespace(stop_reason="end_turn", parsed_output=reply))
    provider._client = SimpleNamespace(messages=SimpleNamespace(parse=recorder))
    assert await provider.triage(triage_facts()) == reply  # bounds are applied when stored, not here
    assert recorder.kwargs["output_format"] is TriageOutput and recorder.kwargs["model"] == "test-model"
    assert '"case":"case-1"' in recorder.kwargs["messages"][0]["content"]
    for stop in ("max_tokens", "refusal"):
        recorder.result = SimpleNamespace(stop_reason=stop, parsed_output=reply)
        with pytest.raises(ValueError):
            await provider.triage(triage_facts())


def test_triage_has_its_own_provider_setting():
    from pharmalens.monitoring.triage import MockTriage, get_triage_provider

    reader_is_openai = Settings(extractor_provider="openai", openai_model="m", openai_api_key="k")
    assert isinstance(get_triage_provider(reader_is_openai), MockTriage)
    assert get_triage_provider(Settings(monitor_triage_provider="off")) is None
    with pytest.raises(ValueError):
        get_triage_provider(Settings(monitor_triage_provider="llama"))
