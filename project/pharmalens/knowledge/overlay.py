"""Reading entries out of the knowledge base, and the dry run of a change: would it hold together, and which
screening cases would come out differently?"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..agents.medication_identity import search_catalogue
from ..eval.run import run_screening_eval
from ..kb.loader import BaseRows, KnowledgeBase, KnowledgeBaseError, OverlayEntry, build_kb, norm
from ..kb.strength import parse_strength
from . import models

PREVIEW_ID = "kbe_preview"
# Keys shown before an entry is approved; the real one is allocated then.
PLACEHOLDER_KEYS = {"drug": "C0000", "interaction": "CI000"}


def current_body(kb: KnowledgeBase, entries: list[OverlayEntry], kind: str, key: str) -> dict[str, Any] | None:
    """The live entry in the shape it is edited in, or None if there is none (never added, or retired)."""
    for entry in entries:
        if entry.kind == kind and entry.key == key:
            return None if entry.op == "retire" else dict(entry.body)
    if kind == "drug" and key in kb.drugs:
        drug = kb.drugs[key]
        return {"brand_names": list(drug.brand_names), "active_ingredients": drug.active_ingredients,
                "strength": drug.strength, "form": drug.form, "rxcui": drug.rxcui, "drug_class": drug.drug_class,
                "source": drug.source,
                # Groups it was listed in as a member of a class; ingredient groups follow from the ingredients.
                "duplicate_groups": [r.rule_id for r in kb.duplicates
                                     if key in r.member_ids and norm(r.label) not in kb.ingredient_names]}
    if kind == "allergy_class" and key in kb.allergy_classes:
        allergy_class = kb.allergy_classes[key]
        trigger = kb.find_policy("allergy", key, "trigger")
        cross = kb.find_policy("allergy", key, "cross_reactive")
        return {"name": key, "trigger_ingredients": [s.label for s in allergy_class.triggers],
                "cross_reactive_ingredients": [s.label for s in allergy_class.cross_reactive],
                "cross_reactivity_notes": allergy_class.cross_reactivity_notes,
                "recommended_action": allergy_class.recommended_action, "source": allergy_class.source,
                "aliases": list(allergy_class.aliases),
                "trigger_severity": trigger.severity if trigger else None,
                "trigger_disposition": trigger.disposition if trigger else "alert",
                "cross_severity": cross.severity if cross else None,
                "cross_disposition": cross.disposition if cross else None}
    if kind == "interaction":
        for rule in kb.interactions:
            if rule.rule_id == key:
                return {"drug_a": rule.side_a.label, "drug_b": rule.side_b.label, "severity": rule.severity,
                        "mechanism_effect": rule.mechanism_effect, "recommended_action": rule.recommended_action,
                        "source": rule.source}
    return None


@dataclass
class Preview:
    ok: bool
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    impact: dict[str, Any] | None = None
    kb: KnowledgeBase | None = None  # the candidate, when it builds

    @property
    def changes_cases(self) -> bool:
        return bool(self.impact and self.impact.get("changed_cases"))

    def public(self) -> dict[str, Any]:
        return {"ok": self.ok, "problems": self.problems, "warnings": self.warnings, "impact": self.impact}


def _conflicts(kb: KnowledgeBase, kind: str, action: str, key: str, body: dict[str, Any]) -> list[str]:
    """What the loader would accept but must not happen."""
    problems: list[str] = []
    if kind == "drug":
        if parse_strength(body["strength"]) is None:
            problems.append(f"The strength {body['strength']!r} cannot be read. Write it like '500 mg' or "
                            "'120 mg/5 ml'.")
        keys = frozenset(norm(i) for i in body["active_ingredients"].split("+"))
        for name in body["brand_names"]:
            if norm(name) in kb.ingredient_names and norm(name) not in keys:
                problems.append(f"'{name}' is the name of an ingredient this product does not contain.")
            for other in kb.name_index.get(norm(name), []):
                if other.catalogue_id == key:
                    continue
                if other.ingredient_keys != keys:
                    problems.append(f"'{name}' already names a product with different ingredients "
                                    f"({other.catalogue_id}: {other.active_ingredients}). A prescription for it "
                                    "could be read as the wrong medicine.")
                elif norm(other.strength) == norm(body["strength"]) and norm(other.form) == norm(body["form"]):
                    problems.append(f"{other.catalogue_id} is already '{name}' {other.strength} {other.form}.")
        ingredient_name = kb.name_index.get(norm(body["active_ingredients"]), [])
        if any(d.ingredient_keys != keys for d in ingredient_name if d.catalogue_id != key):
            problems.append("Those ingredients are already used as the name of a different product.")
    elif kind == "allergy_class":
        if action == "add" and key in kb.allergy_classes:
            problems.append(f"There is already an allergy class called {key}. Suggest a change to it instead.")
    else:
        pair = {frozenset(norm(i) for i in body[side].split("+")) for side in ("drug_a", "drug_b")}
        for rule in kb.interactions:
            if rule.rule_id != key and {rule.side_a.ingredient_keys, rule.side_b.ingredient_keys} == pair:
                problems.append(f"{rule.rule_id} already covers {rule.side_a.label} with {rule.side_b.label}. "
                                "Suggest a change to it instead.")
    return list(dict.fromkeys(problems))


def similar_entries(kb: KnowledgeBase, kind: str, key: str | None, body: dict[str, Any]) -> list[str]:
    """Live entries that look like what is being suggested, as a warning against duplicates."""
    found: dict[str, str] = {}
    if kind == "drug":
        for name in (*body.get("brand_names", []), body.get("active_ingredients", "")):
            for candidate in search_catalogue(name, kb, limit=4):
                if candidate.catalogue_id != key and candidate.score >= 0.85:
                    found[candidate.catalogue_id] = ("Similar name or ingredient already listed: "
                                                     f"{candidate.catalogue_id} {candidate.label}")
    else:
        mine = {i.lower() for i in models.ingredients_of(kind, body)}
        if kind == "allergy_class":
            for name, other in kb.allergy_classes.items():
                shared = mine & {k for s in other.triggers for k in s.ingredient_keys}
                if name != key and shared:
                    found[name] = f"Class {name} already includes {', '.join(sorted(shared))}"
        else:
            for rule in kb.interactions:
                if rule.rule_id != key and mine <= (rule.side_a.ingredient_keys | rule.side_b.ingredient_keys):
                    found[rule.rule_id] = (f"Rule {rule.rule_id} already names these: {rule.side_a.label} + "
                                           f"{rule.side_b.label}")
    return list(found.values())[:5]


def _finding_line(finding: dict[str, Any]) -> str:
    level = finding["severity"] or finding["disposition"].replace("_", " ")
    return f"[{level}] {finding['what']}"


def screening_impact(data_dir: Path, before: KnowledgeBase, after: KnowledgeBase) -> dict[str, Any]:
    """Run the screening cases against both knowledge bases and report what differs."""
    try:
        old = run_screening_eval(data_dir, before)
        new = run_screening_eval(data_dir, after)
    except (OSError, ValueError, KeyError) as exc:  # no screening cases in this deployment
        return {"available": False, "reason": str(exc), "cases_run": 0, "changed_cases": []}
    old_cases = {c["case_id"]: c for c in old["cases"]}
    changed = []
    for case in new["cases"]:
        previous = old_cases.get(case["case_id"])
        if previous is None:
            continue
        was = {_finding_line(f) for f in previous["findings"]}
        now = {_finding_line(f) for f in case["findings"]}
        if was != now or previous["outcome"] != case["outcome"]:
            changed.append({"case_id": case["case_id"], "before": previous["outcome"], "after": case["outcome"],
                            "added": sorted(now - was), "removed": sorted(was - now)})
    return {"available": True, "cases_run": new["cases_run"], "changed_cases": changed}


def candidate_entry(kb: KnowledgeBase, base: BaseRows, kind: str, action: str, key: str, body: dict[str, Any] | None,
                    *, entry_id: str = PREVIEW_ID, origin: str = "community",
                    approved_on: str | None = None) -> OverlayEntry:
    """The overlay row a change would write. Whether it replaces or adds depends on the curated files alone."""
    column = {"drug": "catalogue_id", "allergy_class": "allergy_class", "interaction": "rule_id"}[kind]
    curated = {row[column] for row in getattr(base, {"drug": "drugs", "allergy_class": "allergy_classes",
                                                    "interaction": "interactions"}[kind])}
    op = "retire" if action == "retire" else "replace" if key in curated else "add"
    stored = {} if action == "retire" else {k: v for k, v in (body or {}).items() if k != "name"}
    if kind == "allergy_class" and action != "retire":
        stored["name"] = key
    return OverlayEntry(entry_id=entry_id, kind=kind, key=key, op=op, body=stored, origin=origin,
                        approved_on=approved_on or datetime.now(timezone.utc).date().isoformat())


def preview(base: BaseRows, kb: KnowledgeBase, entries: list[OverlayEntry], data_dir: Path, *, kind: str,
            action: str, key: str | None, body: dict[str, Any] | None, origin: str = "community",
            entry_id: str = PREVIEW_ID, known_keys: frozenset[str] = frozenset(),
            with_impact: bool = True) -> Preview:
    """Dry run of one change against the live knowledge base (`kb` built from `base` and `entries`).

    `body` is already parsed by `models.parse_body`. `known_keys` are keys of this kind that exist in history,
    so a retired or left-out entry can be corrected or restored; pass it only for an administrator's own change."""
    if action == "add":
        if kind == "allergy_class":
            key = (body or {}).get("name")
        key = key or PLACEHOLDER_KEYS.get(kind)
    if not key:
        return Preview(False, ["Choose the entry to change."])
    exists = current_body(kb, entries, kind, key) is not None
    if action == "retire" and not exists and key not in known_keys:
        return Preview(False, [f"There is no live entry {key}."])
    if action == "change" and not exists and key not in known_keys:
        return Preview(False, [f"There is no live entry {key} to change. An administrator can restore a removed "
                               "one from its page."])
    if action == "change" and kind == "allergy_class" and body and body.get("name") != key:
        return Preview(False, ["An allergy class cannot be renamed. Retire it and add the new one."])
    if action != "retire":
        assert body is not None
        problems = _conflicts(kb, kind, action, key, body)
        if problems:
            return Preview(False, problems)
    entry = candidate_entry(kb, base, kind, action, key, body, entry_id=entry_id, origin=origin)
    others = [e for e in entries if (e.kind, e.key) != (kind, key)]
    try:
        candidate = build_kb(base, [*others, entry])
    except KnowledgeBaseError as exc:
        message = str(exc).replace(PLACEHOLDER_KEYS.get(kind, "\0"), "the new entry")
        if "ingredient not in catalogue" in message:
            message += ". Add a medicine containing it first, or remove the rules that name it."
        return Preview(False, [message])
    warnings = [] if action == "retire" else similar_entries(kb, kind, key, body or {})
    impact = screening_impact(data_dir, kb, candidate) if with_impact else None
    return Preview(True, [], warnings, impact, candidate)
