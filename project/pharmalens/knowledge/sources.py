"""Public reference data for the AI evidence step: RxNorm (names and identifiers) and openFDA drug labels.

Only ingredient names are sent. Replies are cached, and a source that cannot be reached is reported as
unavailable; nothing waits on it. openFDA labels are United States labels, so some names are translated."""

from __future__ import annotations

import logging
import re
from typing import Any, Protocol
from urllib.parse import quote

import httpx

from ..config import Settings
from ..store import knowledge as store
from ..store.db import Database
from . import models

log = logging.getLogger("pharmalens.kb")

RXNORM = "https://rxnav.nlm.nih.gov/REST"
OPENFDA = "https://api.fda.gov/drug/label.json"
CACHE_DAYS = 30
MAX_INGREDIENTS = 6
SECTION_STORE_CHARS = 30_000
EXCERPT_CHARS = 1400

# International names that United States sources list under another name.
US_NAMES = {"paracetamol": "acetaminophen", "salbutamol": "albuterol", "glibenclamide": "glyburide",
            "frusemide": "furosemide", "lignocaine": "lidocaine", "adrenaline": "epinephrine",
            "pethidine": "meperidine", "ciclosporin": "cyclosporine", "rifampicin": "rifampin",
            "clavulanic acid": "clavulanate"}
SECTIONS = {"boxed_warning": ("boxed_warning",), "contraindications": ("contraindications",),
            "warnings": ("warnings", "warnings_and_cautions"), "drug_interactions": ("drug_interactions",)}
_SENDABLE = re.compile(r"^[A-Za-z0-9 \-/()',.]{2,80}$")


class Cache(Protocol):
    async def get(self, source: str, query: str) -> dict | None: ...

    async def put(self, source: str, query: str, response: dict) -> None: ...


class DatabaseCache:
    def __init__(self, db: Database) -> None:
        self._db = db

    async def get(self, source: str, query: str) -> dict | None:
        return await store.cached_source(self._db, source, query, CACHE_DAYS)

    async def put(self, source: str, query: str, response: dict) -> None:
        await store.cache_source(self._db, source, query, response)


class MemoryCache:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict] = {}

    async def get(self, source: str, query: str) -> dict | None:
        return self.rows.get((source, query))

    async def put(self, source: str, query: str, response: dict) -> None:
        self.rows[(source, query)] = response


def us_name(ingredient: str) -> str:
    return US_NAMES.get(ingredient.strip().lower(), ingredient.strip().lower())


class SourceClient:
    def __init__(self, settings: Settings, cache: Cache, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.enabled = settings.kb_evidence_fetch
        self._key = settings.openfda_api_key
        self._cache = cache
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=10, transport=self._transport,
                                 headers={"User-Agent": "PharmaLens-knowledge-check"})

    async def _fetch(self, source: str, ingredient: str, request) -> dict[str, Any]:
        """{"status": "ok" | "not_found" | "unavailable" | "disabled", ...}; only the first two are cached."""
        if not self.enabled:
            return {"status": "disabled"}
        name = us_name(ingredient)
        if not _SENDABLE.match(name):
            return {"status": "not_found"}
        cached = await self._cache.get(source, name)
        if cached:
            return cached
        try:
            async with self._client() as client:
                result = await request(client, name)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError) as exc:
            log.warning("%s lookup failed: %s", source, type(exc).__name__)  # never the URL: it may hold a key
            return {"status": "unavailable"}
        await self._cache.put(source, name, result)
        return result

    async def rxnorm(self, ingredient: str) -> dict[str, Any]:
        async def request(client: httpx.AsyncClient, name: str) -> dict[str, Any]:
            # An exact match is the ingredient; only then a looser one, which can answer with a salt of it first.
            for search in ("0", "1"):
                reply = await client.get(f"{RXNORM}/rxcui.json", params={"name": name, "search": search})
                reply.raise_for_status()
                ids = reply.json().get("idGroup", {}).get("rxnormId") or []
                if ids:
                    break
            else:
                return {"status": "not_found"}
            rxcui = str(ids[0])
            detail = await client.get(f"{RXNORM}/rxcui/{quote(rxcui)}/properties.json")
            detail.raise_for_status()
            properties = detail.json().get("properties") or {}
            return {"status": "ok", "rxcui": rxcui, "name": properties.get("name") or name,
                    "term_type": properties.get("tty"), "url": f"{RXNORM}/rxcui/{rxcui}/properties.json"}

        return await self._fetch("rxnorm", ingredient, request)

    async def label(self, ingredient: str) -> dict[str, Any]:
        async def request(client: httpx.AsyncClient, name: str) -> dict[str, Any]:
            params = {"search": f'openfda.generic_name:"{name}"', "limit": "5"}
            if self._key:
                params["api_key"] = self._key
            reply = await client.get(OPENFDA, params=params)
            if reply.status_code == 404:
                return {"status": "not_found"}
            reply.raise_for_status()
            results = reply.json().get("results") or []
            if not results:
                return {"status": "not_found"}
            # The label of the single ingredient, not of a combination that includes it.
            best = min(results, key=lambda r: len(" ".join(r.get("openfda", {}).get("generic_name") or ["x" * 999])))
            sections = {}
            for section, fields in SECTIONS.items():
                text = " ".join(t for f in fields for t in best.get(f) or [])
                if text:
                    sections[section] = text[:SECTION_STORE_CHARS]
            set_id = best.get("set_id") or best.get("id") or ""
            return {"status": "ok", "set_id": set_id, "effective": best.get("effective_time"),
                    "url": f"https://dailymed.nlm.nih.gov/dailymed/lookup.cfm?setid={quote(set_id)}",
                    "sections": sections}

        return await self._fetch("openfda_label", ingredient, request)


def mention(text: str, ingredient: str) -> int:
    """Where the text first names the ingredient (under either name), or -1."""
    for name in dict.fromkeys((ingredient.strip().lower(), us_name(ingredient))):
        found = re.search(rf"(?<![a-z]){re.escape(name)}(?![a-z])", text.lower())
        if found:
            return found.start()
    return -1


def excerpt(text: str, terms: list[str]) -> str:
    """The part of a label section around the first term it mentions, otherwise its beginning."""
    for term in terms:
        at = mention(text, term)
        if at >= 0:
            start = max(0, at - EXCERPT_CHARS // 2)
            return text[start:start + EXCERPT_CHARS]
    return text[:EXCERPT_CHARS]


_WANTED = {"interaction": ("drug_interactions", "contraindications", "warnings", "boxed_warning"),
           "allergy_class": ("contraindications", "warnings", "boxed_warning"),
           "drug": ("boxed_warning", "contraindications", "warnings")}


async def gather(client: SourceClient, kind: str, body: dict[str, Any]) -> dict[str, Any]:
    """Fetch what the public sources say about the ingredients an entry names, and the checks that need no model."""
    names = models.ingredients_of(kind, body)[:MAX_INGREDIENTS]
    sources: list[dict[str, Any]] = []
    checks: list[dict[str, str]] = []
    labels: dict[str, dict[str, Any]] = {}

    def check(title: str, result: str, detail: str) -> None:
        checks.append({"check": title, "result": result, "detail": detail})

    for name in names:
        key = name.lower()
        concept = await client.rxnorm(name)
        if concept["status"] == "ok":
            given = body.get("rxcui") if kind == "drug" and len(names) == 1 else None
            if given and given != concept["rxcui"]:
                check(f"RxNorm identifier for {name}", "fail",
                      f"The entry gives {given}; RxNorm lists {concept['rxcui']}.")
            else:
                check(f"RxNorm knows {name}", "pass", f"Concept {concept['rxcui']}: {concept['name']}.")
            sources.append({"ref": f"rxnorm:{key}", "source": "RxNorm", "title": f"RxNorm: {name}",
                            "url": concept["url"], "effective": None,
                            "text": f"RxNorm concept {concept['rxcui']}: {concept['name']}"})
        else:
            check(f"RxNorm knows {name}", "unknown",
                  "Not listed in RxNorm (a United States vocabulary)." if concept["status"] == "not_found"
                  else _why(concept["status"]))
        label = await client.label(name)
        labels[key] = label
        if label["status"] == "ok":
            check(f"openFDA label for {name}", "pass", "A United States label was found.")
            others = [other for other in names if other.lower() != key] or [name]
            for section in _WANTED[kind]:
                if section in label["sections"]:
                    sources.append({
                        "ref": f"openfda:{key}:{section}", "source": "openFDA",
                        "title": f"openFDA label for {name}: {section.replace('_', ' ')}",
                        "url": label["url"], "effective": label.get("effective"),
                        "text": excerpt(label["sections"][section], others)})
        else:
            check(f"openFDA label for {name}", "unknown",
                  "No label found." if label["status"] == "not_found" else _why(label["status"]))

    if kind == "interaction" and len(names) >= 2:
        for first, second in ((body["drug_a"], body["drug_b"]), (body["drug_b"], body["drug_a"])):
            label = labels.get(first.lower())
            title = f"The {first} label mentions {second}"
            if not label or label["status"] != "ok":
                check(title, "unknown", "No label to look in.")
                continue
            found = [s.replace("_", " ") for s, text in label["sections"].items() if mention(text, second) >= 0]
            check(title, "pass" if found else "fail",
                  f"Named under {', '.join(found)}." if found
                  else "Not named. A label may describe it by drug class instead.")
    return {"sources": sources, "checks": checks}


def _why(status: str) -> str:
    return "Fetching public sources is turned off." if status == "disabled" else "The source could not be reached."
