"""Medication Identity agent: brand or ingredient as read -> verified catalogue product."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from ..contracts.extraction import ExtractedItem
from ..contracts.medication import Candidate, Directions, ReconciledMedication
from ..contracts.patient import ActiveMedication
from ..kb.glossary import parse_directions
from ..kb.loader import Drug, KnowledgeBase, norm
from ..kb.strength import assign_ingredients, compare_strength, parse_strength

FUZZY_ACCEPT = 0.85  # close enough to propose, never enough to trust silently
FUZZY_SUGGEST = 0.6

_FORM_PREFIX = re.compile(r"^(?:tab|tabs|tablet|t|cap|caps|capsule|c|syr|syrup|susp|inj|inh)\.?\s+", re.IGNORECASE)


def clean_name(name: str) -> str:
    return _FORM_PREFIX.sub("", name.strip()).strip(" .,:;")


def _pick(drugs: list[Drug], strength: str | None, form: str | None) -> Drug:
    """Choose among catalogue products sharing a name (e.g. paracetamol tablet vs syrup)."""
    if len(drugs) == 1:
        return drugs[0]
    pool = drugs
    if form:
        same_form = [d for d in pool if norm(d.form) == norm(form)]
        pool = same_form or pool
    if strength:
        same_strength = [d for d in pool if compare_strength(strength, d.strength) == "match"]
        pool = same_strength or pool
    return pool[0]


def search_catalogue(name: str, kb: KnowledgeBase, limit: int = 5) -> list[Candidate]:
    """Tool: ranked catalogue matches for a name, for the confirmation screen."""
    key = norm(clean_name(name))
    if not key:
        return []
    scored: dict[str, Candidate] = {}
    for index_key, drugs in kb.name_index.items():
        score = 1.0 if index_key == key else SequenceMatcher(None, key, index_key).ratio()
        if index_key.startswith(key) and len(key) >= 3:
            score = max(score, 0.9)
        if score < FUZZY_SUGGEST:
            continue
        for drug in drugs:
            label = f"{drug.brand_names[0]} ({drug.active_ingredients} {drug.strength} {drug.form})"
            current = scored.get(drug.catalogue_id)
            if current is None or score > current.score:
                scored[drug.catalogue_id] = Candidate(
                    catalogue_id=drug.catalogue_id, label=label, score=round(score, 3)
                )
    return sorted(scored.values(), key=lambda c: (-c.score, c.catalogue_id))[:limit]


def reconcile(
    *,
    item_id: str,
    origin: str,
    name: str,
    strength: str | None,
    form: str | None,
    directions: Directions,
    kb: KnowledgeBase,
) -> ReconciledMedication:
    """Tool: resolve one medicine to the catalogue, or say it could not be resolved."""
    cleaned = clean_name(name)
    key = norm(cleaned)
    med = ReconciledMedication(
        item_id=item_id,
        origin=origin,  # type: ignore[arg-type]
        name_as_read=name.strip(),
        strength_text=strength,
        directions=directions,
    )
    drug: Drug | None = None
    exact = kb.name_index.get(key)
    if exact:
        drug, med.match = _pick(exact, strength, form), "exact"
    else:
        med.candidates = search_catalogue(cleaned, kb)
        best = med.candidates[0] if med.candidates else None
        runner_up = med.candidates[1] if len(med.candidates) > 1 else None
        clear_winner = best and (
            runner_up is None
            or kb.drugs[runner_up.catalogue_id].ingredient_keys == kb.drugs[best.catalogue_id].ingredient_keys
            or best.score - runner_up.score >= 0.05
        )
        if best and best.score >= FUZZY_ACCEPT and clear_winner:
            drug, med.match = kb.drugs[best.catalogue_id], "fuzzy"
    if drug is None:
        return med

    med.catalogue_id = drug.catalogue_id
    med.subject = drug.active_ingredients
    med.ingredients = list(drug.ingredients)
    med.rxcui = drug.rxcui
    med.drug_class = drug.drug_class

    prescribed = parse_strength(strength)
    if prescribed and (len(prescribed) == len(drug.ingredients) or len(drug.ingredients) == 1):
        med.strength_components = assign_ingredients(prescribed, list(drug.ingredients))
        med.strength_source = "prescribed"
    else:
        catalogue = parse_strength(drug.strength) or []
        med.strength_components = assign_ingredients(catalogue, list(drug.ingredients))
        med.strength_source = "catalogue" if catalogue else "unknown"
    return med


def reconcile_item(item: ExtractedItem, kb: KnowledgeBase) -> ReconciledMedication:
    as_needed = item.as_needed.value if isinstance(item.as_needed.value, bool) else None
    directions = parse_directions(
        dose=item.dose.text,
        frequency=item.frequency.text,
        duration=item.duration.text,
        as_needed=as_needed,
        timing=item.timing.text,
        quantity=item.quantity.text,
        glossary=kb.glossary,
    )
    return reconcile(
        item_id=f"rx:{item.line_no}",
        origin="new",
        name=item.drug_name.text or item.drug_name.raw_text or "",
        strength=item.strength.text,
        form=item.form.text,
        directions=directions,
        kb=kb,
    )


def reconcile_active(index: int, active: ActiveMedication, kb: KnowledgeBase) -> ReconciledMedication:
    directions = parse_directions(
        dose=active.dose,
        frequency=active.frequency,
        duration=None,
        as_needed=None,
        timing=None,
        quantity=None,
        glossary=kb.glossary,
    )
    return reconcile(
        item_id=f"active:{index}",
        origin="active",
        name=active.name,
        strength=active.strength,
        form=None,
        directions=directions,
        kb=kb,
    )
