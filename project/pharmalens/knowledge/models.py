"""The shape of a knowledge-base entry: what a doctor suggests, what the admin edits and what the overlay holds."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from ..contracts.finding import Disposition, Severity

Kind = Literal["drug", "allergy_class", "interaction"]
Action = Literal["add", "change", "retire"]

CLASS_NAME = re.compile(r"^[a-z][a-z0-9_]{2,40}$")


def _text(maximum: int, minimum: int = 1):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=minimum, max_length=maximum)]


def _no_separator(value: str) -> str:
    """";" separates list items and, in an ingredient list, "+" separates ingredients."""
    if ";" in value or "\n" in value:
        raise ValueError('Do not use ";" or line breaks in a name; add each name as its own item.')
    return " ".join(value.split())


def _names(values: list[str]) -> list[str]:
    seen: dict[str, str] = {}
    for value in values:
        cleaned = _no_separator(value)
        if cleaned:
            seen.setdefault(cleaned.lower(), cleaned)
    return list(seen.values())


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DrugBody(_Body):
    brand_names: list[_text(80)] = Field(min_length=1, max_length=10)
    active_ingredients: _text(200)  # combinations joined with " + "
    strength: _text(60)
    form: _text(40)
    rxcui: Annotated[str, StringConstraints(pattern=r"^\d{1,12}$")] | None = None
    drug_class: _text(120)
    source: _text(500, 5)
    duplicate_groups: list[_text(20)] = Field(default_factory=list, max_length=10)

    @field_validator("rxcui", mode="before")
    @classmethod
    def _blank_rxcui(cls, value: Any) -> Any:
        return (value.strip() or None) if isinstance(value, str) else value

    @field_validator("brand_names")
    @classmethod
    def _brands(cls, values: list[str]) -> list[str]:
        return _names(values)

    @field_validator("active_ingredients")
    @classmethod
    def _ingredients(cls, value: str) -> str:
        parts = [" ".join(p.split()) for p in _no_separator(value).split("+")]
        if not all(parts):
            raise ValueError('Name each ingredient, joined with " + ".')
        if len({p.lower() for p in parts}) != len(parts):
            raise ValueError("An ingredient is listed twice.")
        return " + ".join(parts)


class AllergyClassBody(_Body):
    name: str
    trigger_ingredients: list[_text(120)] = Field(min_length=1, max_length=40)
    cross_reactive_ingredients: list[_text(120)] = Field(default_factory=list, max_length=40)
    cross_reactivity_notes: _text(1000, 5)
    recommended_action: _text(600, 5)
    source: _text(500, 5)
    aliases: list[_text(60)] = Field(default_factory=list, max_length=15)
    trigger_severity: Severity | None = None
    trigger_disposition: Disposition = "alert"
    cross_severity: Severity | None = None
    cross_disposition: Disposition | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        value = re.sub(r"[\s-]+", "_", value.strip().lower())
        if not CLASS_NAME.match(value):
            raise ValueError("A class name is 3 to 41 letters, digits or underscores, starting with a letter.")
        return value

    @field_validator("trigger_ingredients", "cross_reactive_ingredients", "aliases")
    @classmethod
    def _lists(cls, values: list[str]) -> list[str]:
        return _names(values)

    @model_validator(mode="after")
    def _severities(self) -> "AllergyClassBody":
        if self.trigger_disposition == "alert" and not self.trigger_severity:
            raise ValueError("Give the severity of an alert for a medicine in the class.")
        triggers = {i.lower() for i in self.trigger_ingredients}
        if any(i.lower() not in triggers for i in self.cross_reactive_ingredients):
            if not self.cross_disposition:
                raise ValueError("Say whether a cross-reactive medicine raises an alert or needs review.")
        if self.cross_disposition == "alert" and not self.cross_severity:
            raise ValueError("Give the severity of a cross-reactive alert.")
        return self


class InteractionBody(_Body):
    drug_a: _text(120)
    drug_b: _text(120)
    severity: Severity
    mechanism_effect: _text(800, 5)
    recommended_action: _text(600, 5)
    source: _text(500, 5)

    @field_validator("drug_a", "drug_b")
    @classmethod
    def _sides(cls, value: str) -> str:
        return _no_separator(value)

    @model_validator(mode="after")
    def _different(self) -> "InteractionBody":
        if self.drug_a.lower() == self.drug_b.lower():
            raise ValueError("An interaction is between two different ingredients.")
        return self


BODIES: dict[str, type[_Body]] = {"drug": DrugBody, "allergy_class": AllergyClassBody,
                                  "interaction": InteractionBody}


def parse_body(kind: str, data: dict[str, Any]) -> dict[str, Any]:
    """The cleaned body for an entry of this kind. Raises pydantic.ValidationError."""
    return BODIES[kind].model_validate(data).model_dump(mode="json")


def ingredients_of(kind: str, body: dict[str, Any]) -> list[str]:
    """Every single ingredient an entry names."""
    if kind == "drug":
        names = [body.get("active_ingredients", "")]
    elif kind == "allergy_class":
        names = [*body.get("trigger_ingredients", []), *body.get("cross_reactive_ingredients", [])]
    else:
        names = [body.get("drug_a", ""), body.get("drug_b", "")]
    out: dict[str, str] = {}
    for name in names:
        for part in name.split("+"):
            if part.strip():
                out.setdefault(part.strip().lower(), part.strip())
    return list(out.values())


def title_of(kind: str, key: str, body: dict[str, Any]) -> str:
    if kind == "drug" and body.get("brand_names"):
        return f"{body['brand_names'][0]} ({body.get('active_ingredients', '')} {body.get('strength', '')} " \
               f"{body.get('form', '')})".strip()
    if kind == "interaction" and body.get("drug_a"):
        return f"{body['drug_a']} + {body.get('drug_b', '')}"
    return key.replace("_", " ")
