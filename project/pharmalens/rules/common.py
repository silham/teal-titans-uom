"""Helpers shared by the rule modules."""

from __future__ import annotations

from itertools import combinations
from typing import Iterator

from ..contracts.finding import Evidence, Finding
from ..contracts.medication import ReconciledMedication, StrengthComponent
from ..kb.loader import norm

Lines = dict[str, Evidence]


def keys(med: ReconciledMedication) -> frozenset[str]:
    return frozenset(norm(i) for i in med.ingredients)


def describe(med: ReconciledMedication) -> str:
    label = med.label
    if med.name_as_read and norm(med.name_as_read) != norm(label):
        label = f"{med.name_as_read} ({label})"
    return f"{label} [current medicine]" if med.origin == "active" else label


def subjects_of(*meds: ReconciledMedication) -> list[str]:
    return sorted({m.label for m in meds})


def line_evidence(med: ReconciledMedication, lines: Lines) -> Evidence:
    known = lines.get(med.item_id)
    if known:
        return known
    kind = "patient_record" if med.origin == "active" else "prescription_line"
    return Evidence(kind=kind, ref=med.item_id, text=med.name_as_read)


def rule_evidence(ref: str, text: str) -> Evidence:
    return Evidence(kind="rule", ref=ref, text=text)


def screening_pairs(
    meds: list[ReconciledMedication],
) -> Iterator[tuple[ReconciledMedication, ReconciledMedication]]:
    """Every pair that involves at least one newly prescribed medicine.

    Two medicines the patient already takes are never paired: that combination
    is not what this prescription introduces.
    """
    for a, b in combinations(meds, 2):
        if a.origin == "new" or b.origin == "new":
            yield a, b


def add_unique(finding: Finding, evidence: list[Evidence], item_ids: list[str]) -> None:
    seen = {(e.kind, e.ref) for e in finding.evidence}
    for item in evidence:
        if (item.kind, item.ref) not in seen:
            finding.evidence.append(item)
            seen.add((item.kind, item.ref))
    for item_id in item_ids:
        if item_id not in finding.item_ids:
            finding.item_ids.append(item_id)


def component_for(med: ReconciledMedication, ingredient_key: str) -> StrengthComponent | None:
    """The strength of one ingredient of this product, if the strength names it."""
    for component in med.strength_components:
        if component.ingredient and norm(component.ingredient) == ingredient_key:
            return component
    return None


def single_mg(med: ReconciledMedication, ingredient_key: str) -> float | None:
    """Amount of one ingredient in a single dose, from the dose itself when it is written as a mass, otherwise
    from strength x dose; None if unknown."""
    directions = med.directions
    if directions.dose_amount is None:
        return None
    if directions.dose_unit == "mg":
        # For a combined product the mass does not say which ingredient it measures.
        return directions.dose_amount if keys(med) == {ingredient_key} else None
    component = component_for(med, ingredient_key)
    if component is None or component.amount_mg is None:
        return None
    if component.per_unit == "ml":
        if directions.dose_unit != "ml" or not component.per_amount:
            return None
        return component.amount_mg * directions.dose_amount / component.per_amount
    if directions.dose_unit == "ml":
        return None
    return component.amount_mg * directions.dose_amount


def daily_mg(med: ReconciledMedication, ingredient_key: str) -> float | None:
    """Daily amount of one ingredient: a single dose x frequency; None if unknown."""
    per_dose = single_mg(med, ingredient_key)
    per_day = med.directions.per_day
    if per_dose is None or per_day is None:
        return None
    return per_dose * per_day
