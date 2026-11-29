from __future__ import annotations

import re
import shutil

import pytest

from pharmalens.kb import KnowledgeBaseError, load_kb
from pharmalens.kb.glossary import parse_directions, parse_dose, parse_duration_days, parse_frequency
from pharmalens.kb.strength import assign_ingredients, compare_strength, parse_strength


def test_reference_data_loads(kb):
    assert len(kb.drugs) == 50
    assert len(kb.interactions) == 24
    assert set(kb.allergy_classes) == {
        "penicillin", "cephalosporin", "sulfonamide_antibiotic", "nsaid", "macrolide", "opioid",
    }
    assert len(kb.duplicates) == 7
    assert len(kb.version) == 12


def test_combinations_are_split_into_ingredients(kb):
    assert kb.drugs["D046"].ingredients == ("Codeine", "Paracetamol")
    assert kb.drugs["D015"].ingredient_keys == {"sulfamethoxazole", "trimethoprim"}


def test_duplicate_membership_comes_from_catalogue_ids(kb):
    members = {r.rule_id: r.member_ids for r in kb.duplicates}
    assert members["DUP001"] == {"D001", "D002", "D046"}
    assert members["DUP003"] == {"D034", "D035", "D031"}
    assert members["DUP004"] == {"D024", "D025", "D023"}


def test_every_policy_row_cites_a_source_and_is_marked_provisional(kb):
    for policy in kb.policies.values():
        assert policy.source
        assert policy.status == "provisional"


def _copy_data(data_dir, tmp_path):
    target = tmp_path / "data"
    shutil.copytree(data_dir, target)
    return target


def test_loader_rejects_a_rule_naming_an_unknown_ingredient(data_dir, tmp_path):
    target = _copy_data(data_dir, tmp_path)
    path = target / "rules" / "interactions.csv"
    path.write_text(path.read_text().replace("I001,Warfarin,Ibuprofen", "I001,Warfarin,Notadrug"))
    with pytest.raises(KnowledgeBaseError, match="Notadrug"):
        load_kb(target)


def test_loader_rejects_a_duplicate_rule_without_a_policy(data_dir, tmp_path):
    target = _copy_data(data_dir, tmp_path)
    path = target / "rules" / "engine_policy.csv"
    path.write_text("\n".join(l for l in path.read_text().splitlines() if not l.startswith("DUPP03")) + "\n")
    with pytest.raises(KnowledgeBaseError, match="DUP003"):
        load_kb(target)


# --- condition, contraindication and dose-limit files ---------------------------------

def test_new_rule_files_load(kb):
    assert len(kb.condition_classes) == 13 and len(kb.contraindications) == 26 and len(kb.dose_limits) == 37
    assert kb.condition_aliases["kidney disease"] == "chronic_kidney_disease"
    assert {"CD001", "DL001"} <= kb.rule_ids()


def _rewrite(data_dir, tmp_path, name, old, new):
    target = _copy_data(data_dir, tmp_path)
    path = target / "rules" / name
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))
    return target


@pytest.mark.parametrize(
    "name, old, new, message",
    [
        ("contraindications.csv", "CD001,pregnancy,Warfarin", "CD001,pregnancy,Notadrug", "Notadrug"),
        ("contraindications.csv", "CD001,pregnancy,", "CD001,not_a_class,", "unknown condition class"),
        ("contraindications.csv", "CD001,pregnancy,Warfarin,contraindicated", "CD001,pregnancy,Warfarin,severe",
         "unknown severity"),
        ("contraindications.csv", "CD001,pregnancy,Warfarin,contraindicated,alert",
         "CD001,pregnancy,Warfarin,,alert", "needs a severity"),
        ("contraindications.csv", "CD002,pregnancy", "CD001,pregnancy", "repeated rule ID"),
        ("condition_classes.csv", "child_under_12,Child under 12,,12", "child_under_12,Child under 12,,twelve",
         "whole number"),
        ("dose_limits.csv", "DL002,Ibuprofen", "DL002,Notadrug", "Notadrug"),
        ("dose_limits.csv", "DL002,Ibuprofen,,800,2400", "DL002,Ibuprofen,,,", "no single-dose or daily maximum"),
        ("dose_limits.csv", "DL002,Ibuprofen,,800,2400", "DL002,Ibuprofen,,800,-5", "above zero"),
    ],
)
def test_loader_rejects_bad_condition_and_dose_rows(data_dir, tmp_path, name, old, new, message):
    target = _rewrite(data_dir, tmp_path, name, old, new)
    with pytest.raises(KnowledgeBaseError, match=message):
        load_kb(target)


def test_loader_rejects_a_condition_spelling_that_stands_for_two_classes(data_dir, tmp_path):
    target = _rewrite(data_dir, tmp_path, "condition_classes.csv", "asthma; bronchial asthma", "asthma; pregnant")
    with pytest.raises(KnowledgeBaseError, match="already stands for"):
        load_kb(target)


def test_loader_requires_the_new_policies(data_dir, tmp_path):
    target = _copy_data(data_dir, tmp_path)
    path = target / "rules" / "engine_policy.csv"
    path.write_text("\n".join(l for l in path.read_text().splitlines() if not l.startswith("DOSE02")) + "\n")
    with pytest.raises(KnowledgeBaseError, match="DOSE02"):
        load_kb(target)


# --- strength ---------------------------------------------------------------------

@pytest.mark.parametrize(
    "text, expected",
    [
        ("500 mg", [(500, "mg", None, None)]),
        ("0.25 mg", [(0.25, "mg", None, None)]),
        ("120 mg/5 ml", [(120, "mg", 5, "ml")]),
        ("800 mg/160 mg", [(800, "mg", None, None), (160, "mg", None, None)]),
        ("8/500 mg", [(8, "mg", None, None), (500, "mg", None, None)]),
        ("100 mcg/dose", [(100, "mcg", 1, "dose")]),
        ("1 g", [(1, "g", None, None)]),
    ],
)
def test_parse_strength(text, expected):
    parsed = parse_strength(text)
    assert [(c.amount, c.unit, c.per_amount, c.per_unit) for c in parsed] == expected


@pytest.mark.parametrize("text", ["", None, "strong", "mg", "5 ml/120 mg"])
def test_parse_strength_gives_up_rather_than_guess(text):
    assert parse_strength(text) is None


def test_every_catalogue_strength_parses(kb):
    for drug in kb.drugs.values():
        assert parse_strength(drug.strength), drug.catalogue_id


def test_combined_total_is_not_assigned_to_an_ingredient(kb):
    augmentin = kb.drugs["D004"]
    components = assign_ingredients(parse_strength(augmentin.strength), list(augmentin.ingredients))
    assert [c.ingredient for c in components] == [None]
    cocodamol = kb.drugs["D046"]
    components = assign_ingredients(parse_strength(cocodamol.strength), list(cocodamol.ingredients))
    assert [(c.ingredient, c.amount) for c in components] == [("Codeine", 8), ("Paracetamol", 500)]


@pytest.mark.parametrize(
    "prescribed, catalogue, expected",
    [
        ("500 mg", "500 mg", "match"),
        ("250 mg", "500 mg", "differs"),  # a valid strength the catalogue does not list
        ("1 g", "500 mg", "differs"),
        ("250 mcg", "0.25 mg", "match"),
        ("100 mg", "100 mcg", "implausible"),  # mcg/mg slip
        ("50 mg", "5 mg", "implausible"),  # dropped decimal point
        ("strong", "5 mg", "unparseable"),
    ],
)
def test_compare_strength(prescribed, catalogue, expected):
    assert compare_strength(prescribed, catalogue) == expected


# --- directions -------------------------------------------------------------------

@pytest.mark.parametrize(
    "text, per_day",
    [("TDS", 3), ("bd", 2), ("QID", 4), ("OD", 1), ("nocte", 1), ("3/day", 3), ("q8h", 3),
     ("every 6 hours", 4), ("twice daily", 2), ("3 times a day", 3), ("1-0-1", 2), ("1-1-1", 3)],
)
def test_parse_frequency(kb, text, per_day):
    assert parse_frequency(text, kb.glossary)["per_day"] == per_day


def test_unknown_frequency_is_left_unknown(kb):
    assert "per_day" not in parse_frequency("once weekly", kb.glossary)
    assert "per_day" not in parse_frequency("as directed", kb.glossary)


@pytest.mark.parametrize(
    "text, days", [("5 days", 5), ("x 5/7", 5), ("x 2/52", 14), ("x 1/12", 30), ("5d", 5), ("2 weeks", 14), ("cont.", None)]
)
def test_parse_duration(text, days):
    assert parse_duration_days(text) == days


def test_parse_directions_combines_fields(kb):
    d = parse_directions(dose="2", frequency="QDS", duration="3 days", as_needed=None, timing="PC",
                         quantity=None, glossary=kb.glossary)
    assert (d.dose_amount, d.per_day, d.duration_days, d.with_food) == (2, 4, 3, "after")
    slots = parse_directions(dose=None, frequency="1-0-1", duration=None, as_needed=None, timing=None,
                             quantity=None, glossary=kb.glossary)
    assert (slots.dose_amount, slots.per_day) == (1, 2)
    prn = parse_directions(dose="1", frequency="SOS", duration=None, as_needed=None, timing=None,
                           quantity=None, glossary=kb.glossary)
    assert prn.as_needed and prn.per_day is None


@pytest.mark.parametrize(
    "text, parsed",
    [("2", (2, "unit")), ("2 tablets", (2, "unit")), ("10 ml", (10, "ml")), ("2 puffs", (2, "puff")),
     ("400 mg", (400, "mg")), ("400mg.", (400, "mg")), ("1 g", (1000, "mg")), ("1,000 mg", (1000, "mg")),
     ("100 mcg", (0.1, "mg")), ("300 µg", (0.3, "mg")), ("2 x 500 mg", (None, "unclear")),
     ("15 mg/kg", (None, "unclear")), ("5 ml (250 mg)", (None, "unclear")), ("2 gtt", (2, "unit"))],
)
def test_parse_dose(text, parsed):
    assert parse_dose(text) == parsed


# --- glossary ---------------------------------------------------------------------

def test_glossary_covers_every_token_in_the_markdown(kb, data_dir):
    markdown = (data_dir.parent / "docs" / "research" / "abbreviations.md").read_text(encoding="utf-8")
    tokens: set[str] = set()
    for line in markdown.splitlines():
        if not line.startswith("| `"):
            continue
        first_cell = line.split("|")[1]
        tokens.update(re.findall(r"`([^`]+)`", first_cell))
    assert len(tokens) > 60
    categories = tuple({e.category for e in kb.glossary.entries})
    missing = []
    for token in sorted(tokens):
        known = (
            kb.glossary.lookup(token) is not None
            or parse_duration_days(token) is not None
            or "per_day" in parse_frequency(token, kb.glossary)
            or bool(kb.glossary.error_prone_hits(token, categories))
        )
        if not known:
            missing.append(token)
    assert not missing, f"tokens in abbreviations.md missing from abbreviations.json: {missing}"


@pytest.mark.parametrize("raw", ["QD", "1.0 mg", ".5 mg", "50 µg", "10 U", "HS"])
def test_error_prone_notations_are_detected(kb, raw):
    assert kb.glossary.error_prone_hits(raw, ("frequency", "unit", "route", "release"))


@pytest.mark.parametrize("raw", ["TDS", "500 mg", "0.5 mg", "10 mg", "BD x 5/7"])
def test_ordinary_notations_are_not_flagged(kb, raw):
    assert not kb.glossary.error_prone_hits(raw, ("frequency", "unit", "route", "release"))
