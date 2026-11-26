"""Loads and normalises the curated reference data into a KnowledgeBase.

No existing CSV row is changed by this layer. It resolves the structural gaps
described in docs/DATA_CONTRACTS.md:
  - combination products are split on " + " into ingredient sets;
  - duplicate-rule membership is read from the D0xx IDs in `example_products`;
  - severities and dispositions the rule files lack come from engine_policy.csv.
The loader fails fast on any reference it cannot resolve.
"""

from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .glossary import Glossary

REFERENCE_FILES = (
    "drug_catalogue.csv",
    "rules/interactions.csv",
    "rules/allergy_classes.csv",
    "rules/duplicates.csv",
    "rules/engine_policy.csv",
    "abbreviations.json",
)

_SEVERITIES = {"contraindicated", "major", "moderate"}
_DISPOSITIONS = {"alert", "requires_review"}
_CATALOGUE_ID = re.compile(r"\bD\d{3}\b")


class KnowledgeBaseError(ValueError):
    """Reference data is inconsistent; refuse to screen with it."""


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def split_multi(text: str) -> list[str]:
    return [part.strip() for part in text.split(";") if part.strip()]


def split_ingredients(text: str) -> list[str]:
    return [part.strip() for part in text.split("+") if part.strip()]


@dataclass(frozen=True)
class Drug:
    catalogue_id: str
    brand_names: tuple[str, ...]
    active_ingredients: str  # the "subject" used in findings
    ingredients: tuple[str, ...]  # ordered, as in the catalogue
    strength: str
    form: str
    rxcui: str | None
    drug_class: str
    source: str

    @property
    def ingredient_keys(self) -> frozenset[str]:
        return frozenset(norm(i) for i in self.ingredients)


@dataclass(frozen=True)
class RuleSide:
    """One side of a rule: a product matches when it contains all of these."""

    label: str
    ingredient_keys: frozenset[str]

    def matches(self, ingredient_keys: frozenset[str]) -> bool:
        return self.ingredient_keys <= ingredient_keys


@dataclass(frozen=True)
class InteractionRule:
    rule_id: str
    side_a: RuleSide
    side_b: RuleSide
    severity: str
    mechanism_effect: str
    recommended_action: str
    source: str


@dataclass(frozen=True)
class AllergyClass:
    name: str
    triggers: tuple[RuleSide, ...]
    cross_reactive: tuple[RuleSide, ...]
    cross_reactivity_notes: str
    recommended_action: str
    source: str


@dataclass(frozen=True)
class DuplicateRule:
    rule_id: str
    label: str
    member_ids: frozenset[str]
    example_products: str
    risk: str
    recommended_action: str
    source: str


@dataclass(frozen=True)
class Policy:
    policy_id: str
    kind: str
    key: str
    match_kind: str | None
    severity: str | None
    disposition: str | None
    value: float | None
    description: str
    recommended_action: str
    source: str
    status: str


@dataclass
class KnowledgeBase:
    version: str
    drugs: dict[str, Drug]
    interactions: list[InteractionRule]
    allergy_classes: dict[str, AllergyClass]
    duplicates: list[DuplicateRule]
    policies: dict[str, Policy]
    glossary: Glossary
    name_index: dict[str, list[Drug]] = field(default_factory=dict)
    ingredient_names: dict[str, str] = field(default_factory=dict)

    # --- policy lookups ---------------------------------------------------------
    def policy(self, policy_id: str) -> Policy:
        return self.policies[policy_id]

    def find_policy(self, kind: str, key: str, match_kind: str | None = None) -> Policy | None:
        for policy in self.policies.values():
            if policy.kind == kind and policy.key == key and policy.match_kind == match_kind:
                return policy
        return None

    def rule_ids(self) -> set[str]:
        """Every reference a finding may cite (used by evidence-linkage metric M6)."""
        return (
            {r.rule_id for r in self.interactions}
            | {r.rule_id for r in self.duplicates}
            | set(self.allergy_classes)
            | set(self.policies)
        )

    def drugs_containing(self, ingredient: str) -> list[Drug]:
        key = norm(ingredient)
        return [d for d in self.drugs.values() if key in d.ingredient_keys]


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for number, row in enumerate(rows, start=2):
        if None in row or any(value is None for value in row.values()):
            raise KnowledgeBaseError(f"{path.name} line {number}: wrong number of columns")
    return [{k: (v or "").strip() for k, v in row.items()} for row in rows]


def _file_hash(data_dir: Path) -> str:
    digest = hashlib.sha256()
    for relative in REFERENCE_FILES:
        digest.update(relative.encode())
        digest.update((data_dir / relative).read_bytes())
    return digest.hexdigest()[:12]


def load_kb(data_dir: Path) -> KnowledgeBase:
    data_dir = Path(data_dir)

    # --- catalogue --------------------------------------------------------------
    drugs: dict[str, Drug] = {}
    ingredient_names: dict[str, str] = {}
    for row in _read_csv(data_dir / "drug_catalogue.csv"):
        ingredients = tuple(split_ingredients(row["active_ingredients"]))
        if not ingredients:
            raise KnowledgeBaseError(f"{row['catalogue_id']}: no active ingredient")
        drug = Drug(
            catalogue_id=row["catalogue_id"],
            brand_names=tuple(split_multi(row["brand_names"])),
            active_ingredients=row["active_ingredients"],
            ingredients=ingredients,
            strength=row["strength"],
            form=row["form"],
            rxcui=row["rxcui_ingredient"] or None,
            drug_class=row["drug_class"],
            source=row["source"],
        )
        if drug.catalogue_id in drugs:
            raise KnowledgeBaseError(f"duplicate catalogue ID {drug.catalogue_id}")
        drugs[drug.catalogue_id] = drug
        for name in ingredients:
            ingredient_names.setdefault(norm(name), name)

    name_index: dict[str, list[Drug]] = {}
    for drug in drugs.values():
        for name in (*drug.brand_names, drug.active_ingredients):
            bucket = name_index.setdefault(norm(name), [])
            if drug not in bucket:
                bucket.append(drug)

    def side(label: str, where: str) -> RuleSide:
        keys = frozenset(norm(i) for i in split_ingredients(label))
        unknown = sorted(k for k in keys if k not in ingredient_names)
        if not keys or unknown:
            raise KnowledgeBaseError(f"{where}: ingredient not in catalogue: {label!r}")
        return RuleSide(label=label, ingredient_keys=keys)

    # --- interactions -----------------------------------------------------------
    interactions: list[InteractionRule] = []
    for row in _read_csv(data_dir / "rules" / "interactions.csv"):
        if row["severity"] not in _SEVERITIES:
            raise KnowledgeBaseError(f"{row['rule_id']}: unknown severity {row['severity']!r}")
        if not row["source"]:
            raise KnowledgeBaseError(f"{row['rule_id']}: no source")
        interactions.append(
            InteractionRule(
                rule_id=row["rule_id"],
                side_a=side(row["drug_a"], row["rule_id"]),
                side_b=side(row["drug_b"], row["rule_id"]),
                severity=row["severity"],
                mechanism_effect=row["mechanism_effect"],
                recommended_action=row["recommended_action"],
                source=row["source"],
            )
        )

    # --- allergy classes --------------------------------------------------------
    allergy_classes: dict[str, AllergyClass] = {}
    for row in _read_csv(data_dir / "rules" / "allergy_classes.csv"):
        name = row["allergy_class"]
        if not row["source"]:
            raise KnowledgeBaseError(f"allergy class {name}: no source")
        allergy_classes[name] = AllergyClass(
            name=name,
            triggers=tuple(side(s, f"allergy class {name}") for s in split_multi(row["trigger_ingredients"])),
            cross_reactive=tuple(
                side(s, f"allergy class {name}") for s in split_multi(row["cross_reactive_ingredients"])
            ),
            cross_reactivity_notes=row["cross_reactivity_notes"],
            recommended_action=row["recommended_action"],
            source=row["source"],
        )

    # --- duplicates -------------------------------------------------------------
    duplicates: list[DuplicateRule] = []
    for row in _read_csv(data_dir / "rules" / "duplicates.csv"):
        members = frozenset(_CATALOGUE_ID.findall(row["example_products"]))
        unknown = sorted(m for m in members if m not in drugs)
        if unknown:
            raise KnowledgeBaseError(f"{row['rule_id']}: unknown catalogue IDs {unknown}")
        if len(members) < 2:
            raise KnowledgeBaseError(f"{row['rule_id']}: fewer than two member products")
        if not row["source"]:
            raise KnowledgeBaseError(f"{row['rule_id']}: no source")
        # Where the rule names a single ingredient, the listed products must be
        # exactly the catalogue products that contain it.
        label_key = norm(row["ingredient_or_class"])
        if label_key in ingredient_names:
            derived = frozenset(d.catalogue_id for d in drugs.values() if label_key in d.ingredient_keys)
            if derived != members:
                raise KnowledgeBaseError(
                    f"{row['rule_id']}: listed products {sorted(members)} differ from catalogue "
                    f"products containing {row['ingredient_or_class']} {sorted(derived)}"
                )
        duplicates.append(
            DuplicateRule(
                rule_id=row["rule_id"],
                label=row["ingredient_or_class"],
                member_ids=members,
                example_products=row["example_products"],
                risk=row["risk"],
                recommended_action=row["recommended_action"],
                source=row["source"],
            )
        )

    # --- engine policy ----------------------------------------------------------
    policies: dict[str, Policy] = {}
    for row in _read_csv(data_dir / "rules" / "engine_policy.csv"):
        severity = row["severity"] or None
        disposition = row["disposition"] or None
        if severity and severity not in _SEVERITIES:
            raise KnowledgeBaseError(f"{row['policy_id']}: unknown severity {severity!r}")
        if disposition and disposition not in _DISPOSITIONS:
            raise KnowledgeBaseError(f"{row['policy_id']}: unknown disposition {disposition!r}")
        if not row["source"]:
            raise KnowledgeBaseError(f"{row['policy_id']}: no source")
        if row["policy_id"] in policies:
            raise KnowledgeBaseError(f"duplicate policy ID {row['policy_id']}")
        policies[row["policy_id"]] = Policy(
            policy_id=row["policy_id"],
            kind=row["kind"],
            key=row["key"],
            match_kind=row["match_kind"] or None,
            severity=severity,
            disposition=disposition,
            value=float(row["value"]) if row["value"] else None,
            description=row["description"],
            recommended_action=row["recommended_action"],
            source=row["source"],
            status=row["status"],
        )

    kb = KnowledgeBase(
        version=_file_hash(data_dir),
        drugs=drugs,
        interactions=interactions,
        allergy_classes=allergy_classes,
        duplicates=duplicates,
        policies=policies,
        glossary=Glossary.load(data_dir / "abbreviations.json"),
        name_index=name_index,
        ingredient_names=ingredient_names,
    )
    _check_policy_coverage(kb)
    return kb


def _check_policy_coverage(kb: KnowledgeBase) -> None:
    """Every rule must have the severity/disposition it needs before screening starts."""
    for name, allergy_class in kb.allergy_classes.items():
        trigger = kb.find_policy("allergy", name, "trigger")
        if not trigger or not trigger.disposition:
            raise KnowledgeBaseError(f"engine_policy.csv: no trigger policy for allergy class {name}")
        trigger_keys = {s.ingredient_keys for s in allergy_class.triggers}
        extra_cross = [s for s in allergy_class.cross_reactive if s.ingredient_keys not in trigger_keys]
        if extra_cross:
            cross = kb.find_policy("allergy", name, "cross_reactive")
            if not cross or not cross.disposition:
                raise KnowledgeBaseError(
                    f"engine_policy.csv: no cross_reactive policy for allergy class {name}"
                )
    for rule in kb.duplicates:
        policy = kb.find_policy("duplicate", rule.rule_id)
        if not policy or not policy.disposition:
            raise KnowledgeBaseError(f"engine_policy.csv: no policy for {rule.rule_id}")
    for required in ("DUP900", "DUP901", "ALG900", "MC001", "MC002", "MC003", "MC004"):
        if required not in kb.policies or not kb.policies[required].disposition:
            raise KnowledgeBaseError(f"engine_policy.csv: missing policy {required}")
    for policy in kb.policies.values():
        if policy.kind in {"daily_max", "member_min_strength"}:
            rule_id, _, ingredient = policy.key.partition(":")
            if rule_id not in {r.rule_id for r in kb.duplicates} or norm(ingredient) not in kb.ingredient_names:
                raise KnowledgeBaseError(f"{policy.policy_id}: key {policy.key!r} does not resolve")
            if policy.value is None:
                raise KnowledgeBaseError(f"{policy.policy_id}: no value")


@lru_cache
def get_kb() -> KnowledgeBase:
    from ..config import get_settings

    return load_kb(get_settings().data_dir)
