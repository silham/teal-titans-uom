"""The evidence sources and the AI check, with no network and no keys."""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest

from pharmalens.config import Settings
from pharmalens.knowledge import sources, verify

WARFARIN_LABEL = {"set_id": "set-warfarin", "effective_time": "20260101",
                  "openfda": {"generic_name": ["WARFARIN SODIUM"]},
                  "drug_interactions": ["Concomitant use of ibuprofen with warfarin increases the risk of bleeding."]}
IBUPROFEN_LABEL = {"set_id": "set-ibuprofen", "openfda": {"generic_name": ["IBUPROFEN"]},
                   "warnings": ["Ask a doctor before use if you take a blood thinning drug."]}
PAIR = {"drug_a": "Warfarin", "drug_b": "Ibuprofen", "severity": "major", "mechanism_effect": "Bleeding",
        "recommended_action": "Avoid", "source": "label"}


def settings(**more) -> Settings:
    values = {"kb_evidence_fetch": True, "kb_verifier_provider": "mock", "openai_api_key": "",
              "anthropic_api_key": ""}
    return Settings(**{**values, **more})


def public_sources(calls: list[str]):
    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.host == "rxnav.nlm.nih.gov":
            if request.url.path.endswith("rxcui.json"):
                return httpx.Response(200, json={"idGroup": {"rxnormId": ["11289"]}})
            return httpx.Response(200, json={"properties": {"name": "ingredient", "tty": "IN"}})
        search = request.url.params["search"]
        for name, label in (("warfarin", WARFARIN_LABEL), ("ibuprofen", IBUPROFEN_LABEL)):
            if name in search:
                return httpx.Response(200, json={"results": [label]})
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})

    return httpx.MockTransport(handle)


def client(transport, cache=None, **more) -> sources.SourceClient:
    return sources.SourceClient(settings(**more), cache or sources.MemoryCache(), transport)


async def test_evidence_is_gathered_checked_and_cached():
    calls: list[str] = []
    source = client(public_sources(calls))
    found = await sources.gather(source, "interaction", PAIR)
    refs = {s["ref"] for s in found["sources"]}
    assert {"openfda:warfarin:drug_interactions", "openfda:ibuprofen:warnings", "rxnorm:warfarin"} <= refs
    results = {c["check"]: c["result"] for c in found["checks"]}
    assert results["The Warfarin label mentions Ibuprofen"] == "pass"
    assert results["The Ibuprofen label mentions Warfarin"] == "fail"
    first = len(calls)
    assert await sources.gather(source, "interaction", PAIR) == found
    assert len(calls) == first  # answered from the cache


async def test_the_exact_rxnorm_ingredient_is_preferred_to_a_looser_match():
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("rxcui.json"):
            ids = ["17767"] if request.url.params["search"] == "0" else ["104416", "17767"]
            return httpx.Response(200, json={"idGroup": {"rxnormId": ids}})
        return httpx.Response(200, json={"properties": {"name": "amlodipine", "tty": "IN"}})

    assert (await client(httpx.MockTransport(handle)).rxnorm("Amlodipine"))["rxcui"] == "17767"


async def test_international_names_are_translated_and_nothing_else_is_sent():
    calls: list[str] = []
    await sources.gather(client(public_sources(calls)), "drug",
                         {"active_ingredients": "Paracetamol", "brand_names": ["Secret brand"], "source": "x"})
    assert any("acetaminophen" in c for c in calls)
    assert not any("Secret" in c or "paracetamol" in c.lower() for c in calls)


async def test_an_unreachable_source_is_reported_and_not_cached():
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    cache = sources.MemoryCache()
    found = await sources.gather(client(httpx.MockTransport(down), cache), "interaction", PAIR)
    assert found["sources"] == [] and cache.rows == {}
    assert {c["result"] for c in found["checks"]} == {"unknown"}
    result = await verify.check(settings(), client(httpx.MockTransport(down)), kind="interaction", action="add",
                                proposed=PAIR, current=None, related=[])
    assert result["status"] == "done" and result["verdict"] == "insufficient_evidence"


async def test_fetching_can_be_turned_off():
    calls: list[str] = []
    found = await sources.gather(client(public_sources(calls), kb_evidence_fetch=False), "interaction", PAIR)
    assert calls == [] and found["sources"] == []


async def test_the_mock_check_is_deterministic_and_cites_what_it_found():
    async def once():
        return await verify.check(settings(), client(public_sources([])), kind="interaction", action="add",
                                  proposed=PAIR, current=None, related=[])

    first, second = await once(), await once()
    assert {**first, "at": None} == {**second, "at": None}
    assert first["status"] == "done" and first["verdict"] == "partly_supported"
    assert any(c["cited"] and c["source_ref"] == "openfda:warfarin:drug_interactions" for c in first["claims"])


def output(verdict="supported", quote="increases the risk of bleeding", ref="a", confidence=9) -> verify.VerifierOutput:
    return verify.VerifierOutput(
        verdict=verdict, confidence=confidence, summary="s" * 2000, concerns=[], suggested_changes=[],
        claims=[verify.Claim(claim="c", verdict="supported", source_ref=ref, quote=quote)])


def test_a_quotation_must_really_be_in_the_source_it_names():
    excerpts = {"a": "Concomitant use   increases the RISK of bleeding.", "b": "Something else entirely."}
    good = verify.grounded(output(), excerpts)
    assert good["verdict"] == "supported" and good["claims"][0]["cited"]
    assert good["confidence"] == 5 and len(good["summary"]) == 800
    for bad in (output(quote="causes kidney failure in most people"), output(ref="b"), output(ref="nowhere"),
                output(quote="risk")):
        result = verify.grounded(bad, excerpts)
        assert result["claims"][0] == {"claim": "c", "verdict": "supported", "cited": False, "source_ref": None,
                                       "quote": None}
        assert result["verdict"] == "insufficient_evidence"
    assert verify.grounded(output("not_supported", quote=None), excerpts)["verdict"] == "not_supported"


class Recorder:
    def __init__(self, reply):
        self.reply, self.kwargs = reply, None

    async def __call__(self, **kwargs):
        self.kwargs = kwargs
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


FACTS = verify.VerifierInput(kind="interaction", action="add", proposed=PAIR, current=None, related_entries=[],
                             sources=[], checks=[])


async def test_the_openai_check_asks_for_structured_output_and_does_not_store_it():
    provider = verify.OpenAIVerifier("test-model", "test-key")
    recorder = Recorder(SimpleNamespace(output_parsed=output()))
    provider._client = SimpleNamespace(responses=SimpleNamespace(parse=recorder))
    assert (await provider.verify(FACTS)).verdict == "supported"
    assert recorder.kwargs["text_format"] is verify.VerifierOutput and recorder.kwargs["store"] is False
    assert "Warfarin" in recorder.kwargs["input"][1]["content"]


async def test_an_anthropic_refusal_is_not_taken_as_a_result():
    provider = verify.AnthropicVerifier("test-model", "test-key")
    reply = SimpleNamespace(stop_reason="refusal", parsed_output=None)
    provider._client = SimpleNamespace(messages=SimpleNamespace(parse=Recorder(reply)))
    with pytest.raises(ValueError):
        await provider.verify(FACTS)


async def test_a_provider_that_fails_or_is_missing_never_raises(monkeypatch):
    for chosen in ("anthropic", "nonsense"):  # no model set; unknown name
        result = await verify.check(settings(kb_verifier_provider=chosen, anthropic_model=""),
                                    client(public_sources([])), kind="interaction", action="add", proposed=PAIR,
                                    current=None, related=[])
        assert result["status"] == "failed" and result["verdict"] is None and result["checks"]
    off = await verify.check(settings(kb_verifier_provider="off"), client(public_sources([])), kind="interaction",
                             action="add", proposed=PAIR, current=None, related=[])
    assert off["status"] == "off" and off["sources"]


def test_the_check_has_its_own_provider_setting():
    assert verify.get_verifier(settings(extractor_provider="openai")).name == "mock"
