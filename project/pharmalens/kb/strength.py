"""Strength parsing.

A "/" in a strength means one of four things in the catalogue:
  "800 mg/160 mg"  one amount per ingredient (Septrin, Co-codamol)
  "120 mg/5 ml"    a concentration (Panadol Syrup)
  "100 mcg/dose"   an amount per actuation (Ventolin)
and a single figure on a combination ("625 mg", Augmentin) is a combined total.
"""

from __future__ import annotations

import re
from typing import Literal

from ..contracts.medication import StrengthComponent

_MASS = {"mg": "mg", "g": "g", "mcg": "mcg", "µg": "mcg", "μg": "mcg", "ug": "mcg"}
_PER = {"ml": "ml", "dose": "dose", "puff": "dose", "actuation": "dose", "spray": "dose"}
_PART = re.compile(r"^\s*(\d+(?:\.\d+)?|\.\d+)?\s*([a-zµμ]+)?\s*$", re.IGNORECASE)


def parse_strength(text: str | None) -> list[StrengthComponent] | None:
    """Parse strength text into components, or None when it cannot be read."""
    if not text or not text.strip():
        return None
    parts = [p for p in text.strip().split("/")]
    masses: list[tuple[float | None, str | None]] = []
    per_amount: float | None = None
    per_unit: str | None = None
    for index, part in enumerate(parts):
        match = _PART.match(part)
        if not match:
            return None
        number, unit = match.group(1), (match.group(2) or "").lower()
        amount = float(number) if number else None
        if unit in _PER:
            if index == 0 or per_unit is not None:
                return None
            per_amount, per_unit = (amount if amount is not None else 1.0), _PER[unit]
        elif unit in _MASS or (unit == "" and amount is not None):
            if per_unit is not None:
                return None
            masses.append((amount, _MASS.get(unit)))
        else:
            return None
    if not masses or any(amount is None for amount, _ in masses):
        return None
    # "8/500 mg": a bare number inherits the unit written after it.
    known_units = [unit for _, unit in masses if unit]
    if not known_units:
        return None
    resolved: list[StrengthComponent] = []
    for position, (amount, unit) in enumerate(masses):
        if unit is None:
            later = [u for _, u in masses[position + 1 :] if u]
            unit = later[0] if later else known_units[-1]
        resolved.append(
            StrengthComponent(amount=float(amount), unit=unit, per_amount=per_amount, per_unit=per_unit)
        )
    return resolved


def assign_ingredients(
    components: list[StrengthComponent], ingredients: list[str]
) -> list[StrengthComponent]:
    """Attach ingredient names by position; a lone figure on a combination stays a total."""
    if len(components) == len(ingredients):
        return [c.model_copy(update={"ingredient": name}) for c, name in zip(components, ingredients)]
    return [c.model_copy(update={"ingredient": None}) for c in components]


StrengthCheck = Literal["match", "differs", "implausible", "unparseable"]


def compare_strength(prescribed: str | None, catalogue: str | None) -> StrengthCheck:
    """Compare a prescribed strength with the catalogue's known strength.

    The catalogue lists one strength per ingredient, so a different figure is
    normal (amoxicillin 250 mg). Only a tenfold or larger difference is treated
    as implausible: that is what mcg/mg slips and dropped decimal points produce.
    """
    ours, theirs = parse_strength(prescribed), parse_strength(catalogue)
    if not ours or not theirs:
        return "unparseable"
    a, b = ours[0].amount_mg, theirs[0].amount_mg
    if a is None or b is None or a <= 0 or b <= 0:
        return "unparseable"
    if (ours[0].per_unit is None) != (theirs[0].per_unit is None):
        return "differs"
    if ours[0].per_unit and theirs[0].per_unit:
        a, b = a / (ours[0].per_amount or 1.0), b / (theirs[0].per_amount or 1.0)
    ratio = a / b
    same_shape = len(ours) == len(theirs)
    if abs(ratio - 1.0) < 1e-9 and same_shape:
        rest_equal = all(
            x.amount_mg == y.amount_mg for x, y in zip(ours[1:], theirs[1:])
        )
        return "match" if rest_equal else "differs"
    if ratio >= 10 or ratio <= 0.1:
        return "implausible"
    return "differs"
