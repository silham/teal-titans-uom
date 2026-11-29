"""Reconciled medication: what the Medication Identity agent produces."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

MatchKind = Literal["exact", "fuzzy", "unresolved"]
Origin = Literal["new", "active"]


class StrengthComponent(BaseModel):
    """Amount of one ingredient per dosing unit (tablet, capsule, dose) or per volume."""

    ingredient: str | None = None  # None when the strength is a combined total
    amount: float
    unit: str  # mg | mcg | g
    per_amount: float | None = None  # e.g. 5 for "120 mg/5 ml"
    per_unit: str | None = None  # ml | dose

    @property
    def amount_mg(self) -> float | None:
        factor = {"mg": 1.0, "g": 1000.0, "mcg": 0.001}.get(self.unit)
        return None if factor is None else self.amount * factor


class Directions(BaseModel):
    """Dosing directions derived deterministically from confirmed text."""

    dose_amount: float | None = None
    dose_unit: str | None = None  # unit | ml | puff | mg | unclear
    per_day: float | None = None
    interval_h: float | None = None
    time_of_day: list[str] = Field(default_factory=list)
    with_food: str | None = None  # before | after
    as_needed: bool = False
    duration_days: float | None = None
    quantity: str | None = None


class Candidate(BaseModel):
    catalogue_id: str
    label: str
    score: float


class ReconciledMedication(BaseModel):
    item_id: str  # "rx:<line_no>" for new lines, "active:<n>" for current medicines
    origin: Origin
    name_as_read: str
    catalogue_id: str | None = None
    subject: str | None = None  # catalogue `active_ingredients` string
    ingredients: list[str] = Field(default_factory=list)
    rxcui: str | None = None
    drug_class: str | None = None
    match: MatchKind = "unresolved"
    candidates: list[Candidate] = Field(default_factory=list)
    strength_text: str | None = None
    strength_source: Literal["prescribed", "catalogue", "unknown"] = "unknown"
    strength_components: list[StrengthComponent] = Field(default_factory=list)
    directions: Directions = Field(default_factory=Directions)

    @property
    def resolved(self) -> bool:
        return self.catalogue_id is not None

    @property
    def label(self) -> str:
        return self.subject or self.name_as_read
