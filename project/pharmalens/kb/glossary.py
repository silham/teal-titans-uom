"""Abbreviation glossary and the deterministic directions parser."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..contracts.medication import Directions


@dataclass(frozen=True)
class GlossaryEntry:
    token: str
    aliases: tuple[str, ...]
    category: str
    meaning: str
    normalised: dict[str, Any]
    error_prone: bool
    note: str

    @property
    def spellings(self) -> tuple[str, ...]:
        return (self.token, *self.aliases)


@dataclass
class Glossary:
    entries: list[GlossaryEntry]
    patterns: list[tuple[str, re.Pattern[str], str]] = field(default_factory=list)
    _index: dict[str, list[GlossaryEntry]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for entry in self.entries:
            for spelling in entry.spellings:
                self._index.setdefault(_key(spelling), []).append(entry)

    @classmethod
    def load(cls, path: Path) -> "Glossary":
        raw = json.loads(path.read_text(encoding="utf-8"))
        entries = [
            GlossaryEntry(
                token=e["token"],
                aliases=tuple(e.get("aliases", [])),
                category=e["category"],
                meaning=e["meaning"],
                normalised=e.get("normalised", {}),
                error_prone=bool(e.get("error_prone", False)),
                note=e.get("note", ""),
            )
            for e in raw["entries"]
        ]
        patterns = [
            (p["name"], re.compile(p["regex"], re.IGNORECASE), p.get("note", ""))
            for p in raw.get("error_prone_patterns", [])
        ]
        return cls(entries=entries, patterns=patterns)

    def lookup(self, token: str, category: str | None = None) -> GlossaryEntry | None:
        for entry in self._index.get(_key(token), []):
            if category is None or entry.category == category:
                return entry
        return None

    def error_prone_hits(self, raw_text: str | None, categories: tuple[str, ...]) -> list[str]:
        """Error-prone abbreviations or notations present in text as written."""
        if not raw_text:
            return []
        hits: list[str] = []
        for word in _words(raw_text):
            for entry in self._index.get(_key(word), []):
                if entry.error_prone and entry.category in categories and entry.token not in hits:
                    hits.append(entry.token)
        for name, pattern, _note in self.patterns:
            if pattern.search(raw_text) and name not in hits:
                hits.append(name)
        return hits

    def prompt_table(self) -> str:
        """The glossary as plain lines for the extraction prompt."""
        lines = []
        for entry in self.entries:
            spellings = " / ".join(entry.spellings)
            warn = " [error-prone: always flag]" if entry.error_prone else ""
            lines.append(f"{spellings} = {entry.meaning}{warn}")
        return "\n".join(lines)


def _key(token: str) -> str:
    return token.strip().lower().rstrip(".")


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^\w.µμ½/-]+", text) if w]


# --- Directions -----------------------------------------------------------------

_NUMBER = r"(\d+(?:\.\d+)?|\.\d+)"
_ROMAN = {"i": 1.0, "ii": 2.0, "iii": 3.0, "iv": 4.0}
_WORD_COUNTS = {"once": 1.0, "twice": 2.0, "thrice": 3.0, "one": 1.0, "two": 2.0, "three": 3.0, "four": 4.0}
_PATTERN_SLOTS = re.compile(r"^\s*([\d.½/]+)\s*-\s*([\d.½/]+)\s*-\s*([\d.½/]+)(?:\s*-\s*([\d.½/]+))?\s*$")
# A dose written as an amount of medicine: (multiply by, divide by) to get milligrams.
_MASS_UNITS = {
    **dict.fromkeys(("mg", "mgs", "milligram", "milligrams"), (1, 1)),
    **dict.fromkeys(("g", "gm", "gms", "gram", "grams"), (1000, 1)),
    **dict.fromkeys(("mcg", "mcgs", "ug", "µg", "μg", "microgram", "micrograms"), (1, 1000)),
}
_UNIT_NAMES = "|".join(sorted(_MASS_UNITS, key=len, reverse=True))
_MASS_WORD = re.compile(rf"(?<![^\W\d_])(?:{_UNIT_NAMES})(?![^\W\d_])")  # not part of a longer word
_MASS_ONLY = re.compile(rf"{_NUMBER}\s*({_UNIT_NAMES})\.?")


def _fraction(text: str) -> float | None:
    text = text.strip()
    if text in {"½", "1/2"}:
        return 0.5
    try:
        return float(text)
    except ValueError:
        return None


def parse_dose(text: str | None) -> tuple[float | None, str | None]:
    """Return (amount, unit) where unit is 'ml', 'puff', 'unit' (tablets and the like) or 'mg'.

    A dose written as one mass ("400 mg", "1 g", "100 mcg") is returned in mg: it is already the amount, not a
    number of tablets. A mass mixed with anything else ("2 x 500 mg", "15 mg/kg") gives (None, "unclear"), so
    the dose checks ask for it to be confirmed and never guess.
    """
    if not text:
        return None, None
    lowered = text.strip().lower()
    lowered = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", lowered)  # 1,000 mg
    if _MASS_WORD.search(lowered):
        mass = _MASS_ONLY.fullmatch(lowered)
        if not mass:
            return None, "unclear"
        times, per = _MASS_UNITS[mass.group(2)]
        return float(mass.group(1)) * times / per, "mg"
    unit = "unit"
    if re.search(r"\bml\b", lowered):
        unit = "ml"
    elif re.search(r"\bpuffs?\b", lowered):
        unit = "puff"
    if lowered in _ROMAN:
        return _ROMAN[lowered], unit
    if "½" in lowered or re.match(r"^\s*1/2\b", lowered):
        whole = re.match(rf"^\s*{_NUMBER}\s*½", lowered)
        return (float(whole.group(1)) if whole else 0.0) + 0.5, unit
    match = re.search(_NUMBER, lowered)
    if match:
        return float(match.group(1)), unit
    return None, None


def parse_frequency(text: str | None, glossary: Glossary) -> dict[str, Any]:
    """Return any of per_day, interval_h, time_of_day, as_needed, slot_total."""
    if not text:
        return {}
    cleaned = text.strip()
    lowered = cleaned.lower()
    out: dict[str, Any] = {}

    slots = _PATTERN_SLOTS.match(cleaned)
    if slots:
        values = [_fraction(g) for g in slots.groups() if g is not None]
        if all(v is not None for v in values):
            taken = [v for v in values if v and v > 0]
            out["per_day"] = float(len(taken))
            out["slot_total"] = float(sum(taken))
            return out

    match = re.match(rf"^{_NUMBER}\s*/\s*day$", lowered)
    if match:
        out["per_day"] = float(match.group(1))
        return out
    match = re.search(rf"(?:every|q)\s*{_NUMBER}\s*(?:h|hr|hrs|hours?)\b", lowered)
    if match and float(match.group(1)) > 0:
        out["interval_h"] = float(match.group(1))
        out["per_day"] = 24.0 / out["interval_h"]
        return out
    match = re.search(rf"{_NUMBER}\s*(?:times|x)\s*(?:a|per|/)?\s*(?:day|daily)", lowered)
    if match:
        out["per_day"] = float(match.group(1))
        return out
    for word, count in _WORD_COUNTS.items():
        if re.search(rf"\b{word}\b(?:\s+times)?\s+(?:a\s+day|daily|per\s+day)", lowered):
            out["per_day"] = count
            return out
    if re.fullmatch(r"(?:once\s+)?(?:daily|a\s+day)", lowered):
        out["per_day"] = 1.0
        return out

    for word in _words(cleaned):
        entry = glossary.lookup(word, "frequency")
        if not entry:
            continue
        for key in ("per_day", "interval_h"):
            if key in entry.normalised and key not in out:
                out[key] = float(entry.normalised[key])
        if entry.normalised.get("as_needed"):
            out["as_needed"] = True
        if entry.normalised.get("time_of_day"):
            out.setdefault("time_of_day", []).extend(entry.normalised["time_of_day"])
    return out


def parse_duration_days(text: str | None) -> float | None:
    if not text:
        return None
    lowered = text.strip().lower()
    match = re.search(rf"{_NUMBER}\s*/\s*(7|52|12)\b", lowered)
    if match:
        return float(match.group(1)) * {"7": 1, "52": 7, "12": 30}[match.group(2)]
    match = re.search(rf"{_NUMBER}\s*(d|days?|w|wks?|weeks?|months?|mo)\b", lowered)
    if match:
        unit = match.group(2)
        factor = 1 if unit.startswith("d") else 7 if unit.startswith("w") else 30
        return float(match.group(1)) * factor
    return None


def parse_directions(
    *,
    dose: str | None,
    frequency: str | None,
    duration: str | None,
    as_needed: bool | None,
    timing: str | None,
    quantity: str | None,
    glossary: Glossary,
) -> Directions:
    amount, unit = parse_dose(dose)
    freq = parse_frequency(frequency, glossary)
    per_day = freq.get("per_day")
    if "slot_total" in freq and per_day:
        # "1-0-1": the pattern carries the dose unless one was written separately.
        slot_average = freq["slot_total"] / per_day
        if amount is None:
            if unit != "unclear":
                amount, unit = slot_average, unit or "unit"
        elif abs(slot_average - 1.0) > 1e-9:
            amount = amount * slot_average
    with_food = None
    time_of_day = list(freq.get("time_of_day", []))
    for source in (timing, frequency):
        if not source:
            continue
        for word in _words(source):
            entry = glossary.lookup(word, "timing")
            if entry and entry.normalised.get("with_food"):
                with_food = entry.normalised["with_food"]
        lowered = source.lower()
        if "before food" in lowered or "before meals" in lowered:
            with_food = "before"
        if "after food" in lowered or "after meals" in lowered:
            with_food = "after"
    return Directions(
        dose_amount=amount,
        dose_unit=unit,
        per_day=per_day,
        interval_h=freq.get("interval_h"),
        time_of_day=time_of_day,
        with_food=with_food,
        as_needed=bool(as_needed) or bool(freq.get("as_needed")),
        duration_days=parse_duration_days(duration),
        quantity=quantity or None,
    )
