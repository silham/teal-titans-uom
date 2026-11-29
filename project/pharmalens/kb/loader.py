"""Loads and normalises the curated reference data into a KnowledgeBase.

The CSV files are the curated base. Entries an administrator approved (community suggestions and direct
changes, see pharmalens.knowledge) are layered over the base as an overlay: an overlay row adds an entry,
replaces the curated one with the same key, or retires it. The files themselves are never written.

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
import json
import logging
import re
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from .glossary import Glossary

REFERENCE_FILES = (
    "drug_catalogue.csv",
    "rules/interactions.csv",
    "rules/allergy_classes.csv",
    "rules/duplicates.csv",
    "rules/engine_policy.csv",
    "rules/condition_classes.csv",
    "rules/contraindications.csv",
    "rules/dose_limits.csv",
    "abbreviations.json",
)

_SEVERITIES = {"contraindicated", "major", "moderate"}
_DISPOSITIONS = {"alert", "requires_review"}
_CATALOGUE_ID = re.compile(r"\bD\d{3}\b")

OVERLAY_KINDS = ("drug", "allergy_class", "interaction")

log = logging.getLogger("pharmalens.kb")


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
    origin: str = "curated"  # curated | community | admin
    entry_id: str | None = None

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
    origin: str = "curated"
    entry_id: str | None = None


@dataclass(frozen=True)
class AllergyClass:
    name: str
    triggers: tuple[RuleSide, ...]
    cross_reactive: tuple[RuleSide, ...]
    cross_reactivity_notes: str
    recommended_action: str
    source: str
    aliases: tuple[str, ...] = ()
    origin: str = "curated"
    entry_id: str | None = None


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
class ConditionClass:
    """A group of conditions the contraindication rules refer to, or an age band the patient's age puts them in."""

    name: str
    label: str
    aliases: tuple[str, ...]
    age_below: int | None  # set for an age-derived class: it applies to anyone younger than this
    source: str


@dataclass(frozen=True)
class ContraindicationRule:
    rule_id: str
    condition_class: str
    sides: tuple[RuleSide, ...]  # the rule applies to a medicine matching any of these
    label: str  # the drugs as written in the file
    severity: str | None
    disposition: str
    risk: str
    recommended_action: str
    source: str


@dataclass(frozen=True)
class DoseLimit:
    limit_id: str
    ingredient_key: str
    ingredient: str
    form: str | None  # catalogue form the limit is for; None for any
    max_single_mg: float | None
    max_daily_mg: float | None
    min_age: int  # the adult limits apply from this age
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


@dataclass(frozen=True)
class OverlayEntry:
    """One live row of the overlay. `body` has the shape of the matching model in pharmalens.knowledge.models."""

    entry_id: str
    kind: str  # drug | allergy_class | interaction
    key: str  # catalogue ID, allergy class name or interaction rule ID
    op: str  # add | replace | retire
    body: dict[str, Any]
    origin: str  # community | admin
    approved_on: str  # YYYY-MM-DD


@dataclass(frozen=True)
class BaseRows:
    """The curated files as read from disk."""

    drugs: tuple[dict[str, str], ...]
    interactions: tuple[dict[str, str], ...]
    allergy_classes: tuple[dict[str, str], ...]
    duplicates: tuple[dict[str, str], ...]
    policies: tuple[dict[str, str], ...]
    condition_classes: tuple[dict[str, str], ...]
    contraindications: tuple[dict[str, str], ...]
    dose_limits: tuple[dict[str, str], ...]
    glossary: Glossary
    file_hash: str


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
    allergy_aliases: dict[str, str] = field(default_factory=dict)  # normalised spelling -> class name
    condition_classes: dict[str, ConditionClass] = field(default_factory=dict)
    condition_aliases: dict[str, str] = field(default_factory=dict)  # normalised spelling -> condition class
    contraindications: list[ContraindicationRule] = field(default_factory=list)
    dose_limits: list[DoseLimit] = field(default_factory=list)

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
            | {r.rule_id for r in self.contraindications}
            | {limit.limit_id for limit in self.dose_limits}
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
    return digest.hexdigest()


def _version(file_hash: str, overlay: list[OverlayEntry]) -> str:
    """With no overlay this is the hash of the curated files alone, so it does not change for a server that has
    no approved entries."""
    if not overlay:
        return file_hash[:12]
    canonical = json.dumps(
        [[e.kind, e.key, e.op, e.entry_id, e.origin, e.approved_on, e.body]
         for e in sorted(overlay, key=lambda e: (e.kind, e.key))],
        sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(f"{file_hash}\n{canonical}".encode()).hexdigest()[:12]


def read_base(data_dir: Path) -> BaseRows:
    data_dir = Path(data_dir)
    return BaseRows(
        drugs=tuple(_read_csv(data_dir / "drug_catalogue.csv")),
        interactions=tuple(_read_csv(data_dir / "rules" / "interactions.csv")),
        allergy_classes=tuple(_read_csv(data_dir / "rules" / "allergy_classes.csv")),
        duplicates=tuple(_read_csv(data_dir / "rules" / "duplicates.csv")),
        policies=tuple(_read_csv(data_dir / "rules" / "engine_policy.csv")),
        condition_classes=tuple(_read_csv(data_dir / "rules" / "condition_classes.csv")),
        contraindications=tuple(_read_csv(data_dir / "rules" / "contraindications.csv")),
        dose_limits=tuple(_read_csv(data_dir / "rules" / "dose_limits.csv")),
        glossary=Glossary.load(data_dir / "abbreviations.json"),
        file_hash=_file_hash(data_dir),
    )


# --- the overlay ------------------------------------------------------------------

def overlay_source(entry: OverlayEntry) -> str:
    """What a finding cites for an approved entry: who it came from, and the evidence given for it."""
    return f"PharmaLens {entry.origin} entry {entry.entry_id}, approved {entry.approved_on}; {entry.body['source']}"


def _joined(values: Iterable[str]) -> str:
    return "; ".join(values)


def _overlay_row(entry: OverlayEntry) -> dict[str, Any]:
    """An overlay entry in the shape of a CSV row, plus the columns only overlay rows have (leading "_")."""
    body = entry.body
    row: dict[str, Any] = {"_entry": entry, "source": overlay_source(entry)}
    if entry.kind == "drug":
        row.update(
            catalogue_id=entry.key, brand_names=_joined(body["brand_names"]),
            active_ingredients=body["active_ingredients"], strength=body["strength"], form=body["form"],
            rxcui_ingredient=body.get("rxcui") or "", drug_class=body["drug_class"],
            _duplicate_groups=tuple(body.get("duplicate_groups") or ()))
    elif entry.kind == "allergy_class":
        row.update(
            allergy_class=entry.key, trigger_ingredients=_joined(body["trigger_ingredients"]),
            cross_reactive_ingredients=_joined(body.get("cross_reactive_ingredients") or ()),
            cross_reactivity_notes=body["cross_reactivity_notes"],
            recommended_action=body["recommended_action"], _aliases=tuple(body.get("aliases") or ()))
    else:
        row.update(
            rule_id=entry.key, drug_a=body["drug_a"], drug_b=body["drug_b"], severity=body["severity"],
            mechanism_effect=body["mechanism_effect"], recommended_action=body["recommended_action"])
    return row


def _class_policies(entry: OverlayEntry) -> list[dict[str, str]]:
    """The engine policy rows an approved allergy class brings with it. Always provisional."""
    body = entry.body
    rows = []
    for suffix, match_kind, prefix in (("T", "trigger", "trigger"), ("X", "cross_reactive", "cross")):
        disposition = body.get(f"{prefix}_disposition")
        if not disposition:
            continue
        rows.append({
            "policy_id": f"ALGC-{entry.key}-{suffix}", "kind": "allergy", "key": entry.key,
            "match_kind": match_kind, "severity": body.get(f"{prefix}_severity") or "",
            "disposition": disposition, "value": "",
            "description": f"Recorded {entry.key.replace('_', ' ')} allergy and a {match_kind.replace('_', '-')} "
                           "medicine is prescribed",
            "recommended_action": "", "source": overlay_source(entry), "status": "provisional"})
    return rows


def _apply_overlay(base: BaseRows, overlay: list[OverlayEntry]):
    """The base rows with the overlay applied, keyed by entry key, and the policy rows that go with them."""
    keyed: dict[str, dict[str, dict[str, Any]]] = {}
    for kind, column, rows in (("drug", "catalogue_id", base.drugs),
                               ("allergy_class", "allergy_class", base.allergy_classes),
                               ("interaction", "rule_id", base.interactions)):
        table: dict[str, dict[str, Any]] = {}
        for row in rows:
            if row[column] in table:
                raise KnowledgeBaseError(f"duplicate ID {row[column]}")
            table[row[column]] = row
        keyed[kind] = table

    policies = list(base.policies)
    retired_drugs: set[str] = set()
    seen: set[tuple[str, str]] = set()
    for entry in overlay:
        where = f"entry {entry.entry_id} ({entry.kind} {entry.key})"
        if entry.kind not in keyed or entry.op not in ("add", "replace", "retire"):
            raise KnowledgeBaseError(f"{where}: unknown kind or operation")
        if (entry.kind, entry.key) in seen:
            raise KnowledgeBaseError(f"{where}: two live entries for one key")
        seen.add((entry.kind, entry.key))
        table = keyed[entry.kind]
        if entry.op == "add" and entry.key in table:
            raise KnowledgeBaseError(f"{where}: the curated files already have this key")
        if entry.kind == "allergy_class":
            policies = [p for p in policies if not (p["kind"] == "allergy" and p["key"] == entry.key)]
        if entry.op == "retire":
            table.pop(entry.key, None)
            if entry.kind == "drug":
                retired_drugs.add(entry.key)
            continue
        try:
            table[entry.key] = _overlay_row(entry)
            if entry.kind == "allergy_class":
                policies.extend(_class_policies(entry))
        except (KeyError, TypeError, AttributeError) as exc:
            raise KnowledgeBaseError(f"{where}: incomplete entry ({exc})") from exc
    return keyed, policies, retired_drugs


def _duplicate_members(row: dict[str, str], base: BaseRows, drugs: dict[str, Drug],
                       overlay_rows: list[dict[str, Any]], retired: set[str]) -> frozenset[str]:
    """The catalogue products a duplicate rule covers.

    The curated list is read from the D0xx IDs in `example_products`. Where the rule names a single ingredient,
    that list must be exactly the curated products containing it, and approved products containing it join.
    Approved products join a class rule by naming it in `duplicate_groups`.
    """
    listed = frozenset(_CATALOGUE_ID.findall(row["example_products"]))
    curated = {r["catalogue_id"]: r for r in base.drugs}
    unknown = sorted(m for m in listed if m not in curated)
    if unknown:
        raise KnowledgeBaseError(f"{row['rule_id']}: unknown catalogue IDs {unknown}")
    if len(listed) < 2:
        raise KnowledgeBaseError(f"{row['rule_id']}: fewer than two member products")
    label_key = norm(row["ingredient_or_class"])

    def contains(active: str) -> bool:
        return label_key in {norm(i) for i in split_ingredients(active)}

    derived = frozenset(i for i, r in curated.items() if contains(r["active_ingredients"]))
    by_ingredient = bool(derived)
    if by_ingredient and derived != listed:
        raise KnowledgeBaseError(
            f"{row['rule_id']}: listed products {sorted(listed)} differ from catalogue "
            f"products containing {row['ingredient_or_class']} {sorted(derived)}"
        )
    members = set(listed - retired)
    for added in overlay_rows:
        key = added["catalogue_id"]
        if by_ingredient:
            if contains(added["active_ingredients"]):
                members.add(key)
            else:  # a correction that took the ingredient out
                members.discard(key)
        if row["rule_id"] in added["_duplicate_groups"]:
            members.add(key)
    return frozenset(m for m in members if m in drugs)


def build_kb(base: BaseRows, overlay: Iterable[OverlayEntry] = ()) -> KnowledgeBase:
    """The knowledge base screening uses: curated rows plus the overlay, checked as one. Fails on any problem."""
    overlay = list(overlay)
    keyed, policy_rows, retired_drugs = _apply_overlay(base, overlay)

    def provenance(row: dict[str, Any]) -> dict[str, Any]:
        entry = row.get("_entry")
        return {"origin": entry.origin, "entry_id": entry.entry_id} if entry else {}

    # --- catalogue --------------------------------------------------------------
    drugs: dict[str, Drug] = {}
    ingredient_names: dict[str, str] = {}
    for row in keyed["drug"].values():
        ingredients = tuple(split_ingredients(row["active_ingredients"]))
        if not ingredients:
            raise KnowledgeBaseError(f"{row['catalogue_id']}: no active ingredient")
        brands = tuple(split_multi(row["brand_names"]))
        if not brands:
            raise KnowledgeBaseError(f"{row['catalogue_id']}: no product name")
        drug = Drug(
            catalogue_id=row["catalogue_id"],
            brand_names=brands,
            active_ingredients=row["active_ingredients"],
            ingredients=ingredients,
            strength=row["strength"],
            form=row["form"],
            rxcui=row["rxcui_ingredient"] or None,
            drug_class=row["drug_class"],
            source=row["source"],
            **provenance(row),
        )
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
    for row in keyed["interaction"].values():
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
                **provenance(row),
            )
        )

    # --- allergy classes --------------------------------------------------------
    allergy_classes: dict[str, AllergyClass] = {}
    for row in keyed["allergy_class"].values():
        name = row["allergy_class"]
        if not row["source"]:
            raise KnowledgeBaseError(f"allergy class {name}: no source")
        triggers = tuple(side(s, f"allergy class {name}") for s in split_multi(row["trigger_ingredients"]))
        if not triggers:
            raise KnowledgeBaseError(f"allergy class {name}: no trigger ingredient")
        allergy_classes[name] = AllergyClass(
            name=name,
            triggers=triggers,
            cross_reactive=tuple(
                side(s, f"allergy class {name}") for s in split_multi(row["cross_reactive_ingredients"])
            ),
            cross_reactivity_notes=row["cross_reactivity_notes"],
            recommended_action=row["recommended_action"],
            source=row["source"],
            aliases=row.get("_aliases", ()),
            **provenance(row),
        )

    # A spelling may stand for one class only, and never for a medicine or another class.
    allergy_aliases: dict[str, str] = {}
    for name, allergy_class in allergy_classes.items():
        for alias in allergy_class.aliases:
            key = norm(alias)
            other = allergy_aliases.get(key)
            if other not in (None, name):
                raise KnowledgeBaseError(f"allergy class {name}: alias {alias!r} already stands for {other}")
            if key in ingredient_names or key in name_index:
                raise KnowledgeBaseError(f"allergy class {name}: alias {alias!r} is the name of a medicine")
            if key.replace(" ", "_") in allergy_classes and key.replace(" ", "_") != name:
                raise KnowledgeBaseError(f"allergy class {name}: alias {alias!r} is the name of another class")
            allergy_aliases[key] = name

    # --- duplicates -------------------------------------------------------------
    duplicates: list[DuplicateRule] = []
    added_drugs = [row for row in keyed["drug"].values() if "_entry" in row]
    for row in base.duplicates:
        if not row["source"]:
            raise KnowledgeBaseError(f"{row['rule_id']}: no source")
        duplicates.append(
            DuplicateRule(
                rule_id=row["rule_id"],
                label=row["ingredient_or_class"],
                member_ids=_duplicate_members(row, base, drugs, added_drugs, retired_drugs),
                example_products=row["example_products"],
                risk=row["risk"],
                recommended_action=row["recommended_action"],
                source=row["source"],
            )
        )
    rule_ids = {r.rule_id for r in duplicates}
    for row in added_drugs:
        unknown = sorted(set(row["_duplicate_groups"]) - rule_ids)
        if unknown:
            raise KnowledgeBaseError(f"{row['catalogue_id']}: unknown duplicate groups {unknown}")

    # --- conditions and contraindications ---------------------------------------
    condition_classes: dict[str, ConditionClass] = {}
    condition_aliases: dict[str, str] = {}
    for row in base.condition_classes:
        name = row["condition_class"]
        if not name or name in condition_classes:
            raise KnowledgeBaseError(f"condition_classes.csv: missing or repeated class {name!r}")
        if not row["source"]:
            raise KnowledgeBaseError(f"condition class {name}: no source")
        try:
            age_below = int(row["age_below"]) if row["age_below"] else None
        except ValueError as exc:
            raise KnowledgeBaseError(f"condition class {name}: age_below is not a whole number") from exc
        condition_classes[name] = ConditionClass(
            name, row["label"] or name, tuple(split_multi(row["aliases"])), age_below, row["source"])
    for name, condition in condition_classes.items():
        for spelling in (name.replace("_", " "), condition.label, *condition.aliases):
            key = norm(spelling)
            other = condition_aliases.get(key)
            if other not in (None, name):
                raise KnowledgeBaseError(f"condition class {name}: spelling {spelling!r} already stands for {other}")
            condition_aliases[key] = name

    contraindications: list[ContraindicationRule] = []
    seen_rules: set[str] = set()
    for row in base.contraindications:
        rule_id = row["rule_id"]
        if not rule_id or rule_id in seen_rules:
            raise KnowledgeBaseError(f"contraindications.csv: missing or repeated rule ID {rule_id!r}")
        seen_rules.add(rule_id)
        if row["condition_class"] not in condition_classes:
            raise KnowledgeBaseError(f"{rule_id}: unknown condition class {row['condition_class']!r}")
        severity = row["severity"] or None
        if severity and severity not in _SEVERITIES:
            raise KnowledgeBaseError(f"{rule_id}: unknown severity {severity!r}")
        if row["disposition"] not in _DISPOSITIONS:
            raise KnowledgeBaseError(f"{rule_id}: unknown disposition {row['disposition']!r}")
        if row["disposition"] == "alert" and not severity:
            raise KnowledgeBaseError(f"{rule_id}: an alert needs a severity")
        if not row["source"]:
            raise KnowledgeBaseError(f"{rule_id}: no source")
        sides = tuple(side(s, rule_id) for s in split_multi(row["drug"]))
        if not sides:
            raise KnowledgeBaseError(f"{rule_id}: no drug")
        contraindications.append(ContraindicationRule(
            rule_id=rule_id, condition_class=row["condition_class"], sides=sides, label=row["drug"],
            severity=severity, disposition=row["disposition"], risk=row["risk"],
            recommended_action=row["recommended_action"], source=row["source"]))

    dose_limits: list[DoseLimit] = []
    seen_limits: set[str] = set()
    for row in base.dose_limits:
        limit_id = row["limit_id"]
        if not limit_id or limit_id in seen_limits:
            raise KnowledgeBaseError(f"dose_limits.csv: missing or repeated limit ID {limit_id!r}")
        seen_limits.add(limit_id)
        ingredient_key = norm(row["ingredient"])
        if ingredient_key not in ingredient_names:
            raise KnowledgeBaseError(f"{limit_id}: ingredient not in catalogue: {row['ingredient']!r}")
        if not row["source"]:
            raise KnowledgeBaseError(f"{limit_id}: no source")
        try:
            single = float(row["max_single_mg"]) if row["max_single_mg"] else None
            daily = float(row["max_daily_mg"]) if row["max_daily_mg"] else None
            min_age = int(row["min_age"])
        except ValueError as exc:
            raise KnowledgeBaseError(f"{limit_id}: a limit or the age is not a number") from exc
        if single is None and daily is None:
            raise KnowledgeBaseError(f"{limit_id}: no single-dose or daily maximum")
        if any(v is not None and v <= 0 for v in (single, daily)):
            raise KnowledgeBaseError(f"{limit_id}: a maximum must be above zero")
        dose_limits.append(DoseLimit(limit_id, ingredient_key, ingredient_names[ingredient_key],
                                     norm(row["form"]) or None, single, daily, min_age, row["source"]))

    # --- engine policy ----------------------------------------------------------
    policies: dict[str, Policy] = {}
    for row in policy_rows:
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
    # An approved class has one recommended action; its generated policies carry it.
    for policy_id, policy in list(policies.items()):
        if policy_id.startswith("ALGC-") and policy.key in allergy_classes:
            policies[policy_id] = replace(policy, recommended_action=allergy_classes[policy.key].recommended_action)

    kb = KnowledgeBase(
        version=_version(base.file_hash, overlay),
        drugs=drugs,
        interactions=interactions,
        allergy_classes=allergy_classes,
        duplicates=duplicates,
        policies=policies,
        glossary=base.glossary,
        name_index=name_index,
        ingredient_names=ingredient_names,
        allergy_aliases=allergy_aliases,
        condition_classes=condition_classes,
        condition_aliases=condition_aliases,
        contraindications=contraindications,
        dose_limits=dose_limits,
    )
    _check_policy_coverage(kb)
    return kb


def build_tolerant(
    base: BaseRows, overlay: Iterable[OverlayEntry]
) -> tuple[KnowledgeBase, list[OverlayEntry], list[tuple[OverlayEntry, str]]]:
    """Build with as much of the overlay as holds together, so one stale entry (say, after the curated files
    changed) does not stop the server. Returns the knowledge base, the entries used and those left out with why.
    The curated files on their own must still be valid."""
    overlay = list(overlay)
    try:
        return build_kb(base, overlay), overlay, []
    except KnowledgeBaseError:
        pass
    kb = build_kb(base)
    # Additions come in dependency order (medicines, then the rules naming them), removals in reverse. Passes
    # repeat until nothing more fits, so an entry that needs a later one is picked up.
    order = {"drug": 0, "allergy_class": 1, "interaction": 2}
    pending = sorted(overlay, key=lambda e: (e.op == "retire", -order.get(e.kind, 3) if e.op == "retire"
                                             else order.get(e.kind, 3)))
    used: list[OverlayEntry] = []
    errors: dict[str, str] = {}
    progressed = True
    while pending and progressed:
        progressed = False
        for entry in list(pending):
            try:
                kb = build_kb(base, [*used, entry])
            except KnowledgeBaseError as exc:
                errors[entry.entry_id] = str(exc)
                continue
            used.append(entry)
            pending.remove(entry)
            progressed = True
    return kb, used, [(entry, errors[entry.entry_id]) for entry in pending]


def load_kb(data_dir: Path) -> KnowledgeBase:
    """The curated knowledge base alone (the evaluation, tests and start-up checks)."""
    return build_kb(read_base(data_dir))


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
    for required in ("DUP900", "DUP901", "ALG900", "MC001", "MC002", "MC003", "MC004", "MC005", "MC006",
                     "DOSE01", "DOSE02", "DOSE900", "DOSE901"):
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
