"""Patient context: what the Patient Context agent produces.

`None` means "not known"; an empty list means "none recorded". The difference
drives missing-context findings, so never collapse one into the other.
"""

from __future__ import annotations

from pydantic import BaseModel


class Allergy(BaseModel):
    substance: str  # as recorded, e.g. "Penicillin", "Ibuprofen"
    allergy_class: str | None = None  # key in data/rules/allergy_classes.csv, if recorded
    reaction: str | None = None


class ActiveMedication(BaseModel):
    name: str  # brand or ingredient as recorded
    strength: str | None = None
    dose: str | None = None
    frequency: str | None = None


class Condition(BaseModel):
    name: str  # e.g. "Type 2 diabetes", "Asthma", "Pregnancy"
    note: str | None = None


class PatientContext(BaseModel):
    patient_id: str
    name: str | None = None
    age: int | None = None
    sex: str | None = None
    allergies: list[Allergy] | None = None
    active_medications: list[ActiveMedication] | None = None
    # Present only when the consent scope includes vitals.
    weight_kg: float | None = None
    height_cm: float | None = None
    blood_type: str | None = None
    # None when history is not shared or no condition is recorded: nothing can yet state "no known conditions".
    conditions: list[Condition] | None = None
