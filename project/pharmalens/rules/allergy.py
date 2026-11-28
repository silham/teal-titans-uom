"""Drug-allergy rules (data/rules/allergy_classes.csv + engine_policy.csv)."""

from __future__ import annotations

from ..contracts.finding import Evidence, Finding
from ..contracts.medication import ReconciledMedication
from ..contracts.patient import Allergy, PatientContext
from ..kb.loader import AllergyClass, KnowledgeBase, norm
from .common import Lines, describe, keys, line_evidence, rule_evidence

# Spellings of class names as they appear in patient records. Naming only: which
# medicines a class covers comes from allergy_classes.csv.
_CLASS_ALIASES = {
    "penicillins": "penicillin",
    "cephalosporins": "cephalosporin",
    "sulfa": "sulfonamide_antibiotic",
    "sulpha": "sulfonamide_antibiotic",
    "sulfa drugs": "sulfonamide_antibiotic",
    "sulfonamide": "sulfonamide_antibiotic",
    "sulfonamides": "sulfonamide_antibiotic",
    "sulphonamide": "sulfonamide_antibiotic",
    "sulphonamides": "sulfonamide_antibiotic",
    "sulfonamide antibiotic": "sulfonamide_antibiotic",
    "sulfonamide antibiotics": "sulfonamide_antibiotic",
    "nsaids": "nsaid",
    "macrolides": "macrolide",
    "opioids": "opioid",
}


def resolve_allergy(allergy: Allergy, kb: KnowledgeBase) -> tuple[str, str] | None:
    """Map a recorded allergy to ("class", name) or ("ingredient", key); None if unknown."""
    if allergy.allergy_class and allergy.allergy_class in kb.allergy_classes:
        return "class", allergy.allergy_class
    key = norm(allergy.substance)
    class_key = _CLASS_ALIASES.get(key) or kb.allergy_aliases.get(key) or key.replace(" ", "_")
    if class_key in kb.allergy_classes:
        return "class", class_key

    ingredient_keys: frozenset[str] | None = None
    if key in kb.ingredient_names:
        ingredient_keys = frozenset({key})
    elif key in kb.name_index:  # recorded by brand or combination name
        ingredient_keys = kb.name_index[key][0].ingredient_keys
    if ingredient_keys is None:
        return None
    for name, allergy_class in kb.allergy_classes.items():
        if any(side.ingredient_keys == ingredient_keys for side in allergy_class.triggers):
            return "class", name
    if len(ingredient_keys) == 1:
        return "ingredient", next(iter(ingredient_keys))
    return None


def _match_kind(allergy_class: AllergyClass, med_keys: frozenset[str]) -> str | None:
    if any(side.matches(med_keys) for side in allergy_class.triggers):
        return "trigger"  # a trigger always outranks a cross-reactive match
    if any(side.matches(med_keys) for side in allergy_class.cross_reactive):
        return "cross_reactive"
    return None


def check_allergies(
    meds: list[ReconciledMedication], patient: PatientContext, kb: KnowledgeBase, lines: Lines
) -> tuple[list[Finding], list[Allergy]]:
    """Return allergy findings and the recorded allergies that could not be recognised."""
    findings: dict[tuple[str, str], Finding] = {}
    unrecognised: list[Allergy] = []
    new_meds = [m for m in meds if m.origin == "new"]

    for allergy in patient.allergies or []:
        resolved = resolve_allergy(allergy, kb)
        if resolved is None:
            unrecognised.append(allergy)
            continue
        kind, value = resolved
        record = Evidence(
            kind="patient_record",
            ref=f"allergy:{allergy.substance}",
            text=f"Recorded allergy: {allergy.substance}"
            + (f" (reaction: {allergy.reaction})" if allergy.reaction else ""),
        )
        for med in new_meds:
            med_keys = keys(med)
            if kind == "class":
                allergy_class = kb.allergy_classes[value]
                match_kind = _match_kind(allergy_class, med_keys)
                if match_kind is None:
                    continue
                policy = kb.find_policy("allergy", value, match_kind)
                assert policy is not None  # guaranteed by the loader's coverage check
                relation = "is in this class" if match_kind == "trigger" else "may cross-react"
                finding = Finding(
                    finding_id="",
                    type="allergy",
                    types=["allergy"],
                    disposition=policy.disposition,  # type: ignore[arg-type]
                    severity=policy.severity,  # type: ignore[arg-type]
                    rule_refs=[value],
                    subjects=[med.label],
                    item_ids=[med.item_id],
                    match_kind=match_kind,
                    what=f"Allergy conflict: {describe(med)} {relation}; "
                    f"patient has a recorded {allergy.substance} allergy",
                    why=allergy_class.cross_reactivity_notes,
                    action=allergy_class.recommended_action,
                    sources=[allergy_class.source],
                    evidence=[
                        rule_evidence(value, f"Allergy class {value}: {allergy_class.cross_reactivity_notes}"),
                        line_evidence(med, lines),
                        record,
                    ],
                    kb_version=kb.version,
                )
                rule_ref = value
            else:
                if value not in med_keys:
                    continue
                policy = kb.policy("ALG900")
                name = kb.ingredient_names[value]
                finding = Finding(
                    finding_id="",
                    type="allergy",
                    types=["allergy"],
                    disposition=policy.disposition,  # type: ignore[arg-type]
                    severity=policy.severity,  # type: ignore[arg-type]
                    rule_refs=["ALG900"],
                    subjects=[med.label],
                    item_ids=[med.item_id],
                    match_kind="direct",
                    what=f"Allergy conflict: {describe(med)} contains {name}; "
                    f"patient has a recorded {allergy.substance} allergy",
                    why=policy.description,
                    action=policy.recommended_action,
                    sources=[policy.source],
                    evidence=[rule_evidence("ALG900", policy.description), line_evidence(med, lines), record],
                    kb_version=kb.version,
                )
                rule_ref = "ALG900"
            findings.setdefault((rule_ref, med.item_id), finding)
    return list(findings.values()), unrecognised
