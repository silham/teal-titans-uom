"""Rules-engine tests, keyed to the rule IDs in data/rules/."""

from __future__ import annotations

from itertools import combinations
from pathlib import Path

import pytest

from conftest import DATA_DIR, brand_of
from pharmalens.contracts.finding import SEVERITY_RANK
from pharmalens.kb import load_kb

_KB = load_kb(Path(DATA_DIR))


def refs(result) -> set[str]:
    return {ref for f in result.findings for ref in f.rule_refs}


def by_ref(result, ref):
    hits = [f for f in result.findings if ref in f.rule_refs]
    assert len(hits) == 1, f"expected one finding citing {ref}, got {[f.what for f in result.findings]}"
    return hits[0]


# --- interactions: every rule, both orders -----------------------------------------

@pytest.mark.parametrize("rule", _KB.interactions, ids=lambda r: r.rule_id)
@pytest.mark.parametrize("order", ["a_then_b", "b_then_a"])
def test_interaction_rule_fires(kb, screen_rx, rule, order):
    a, b = brand_of(kb, rule.side_a.label), brand_of(kb, rule.side_b.label)
    lines = [a, b] if order == "a_then_b" else [b, a]
    finding = by_ref(screen_rx(lines), rule.rule_id)
    if finding.rule_refs == [rule.rule_id]:
        assert finding.severity == rule.severity
    else:  # merged with a duplicate rule on the same pair: never less severe than the rule
        assert SEVERITY_RANK[finding.severity] >= SEVERITY_RANK[rule.severity]
    assert finding.disposition == "alert"
    assert "interaction" in finding.types
    assert set(finding.subjects) == {rule.side_a.label, rule.side_b.label}
    assert rule.source in finding.sources


@pytest.mark.parametrize("rule", _KB.interactions, ids=lambda r: r.rule_id)
def test_interaction_fires_against_a_current_medicine(kb, screen_rx, rule):
    a, b = brand_of(kb, rule.side_a.label), brand_of(kb, rule.side_b.label)
    result = screen_rx([b], active=[a])
    finding = by_ref(result, rule.rule_id)
    assert SEVERITY_RANK[finding.severity] >= SEVERITY_RANK[rule.severity]


def test_two_current_medicines_are_not_re_alerted(screen_rx):
    result = screen_rx(["Panadol"], active=["Warfarin", "Aspirin"])
    assert result.outcome == "no_alert" and not result.findings


def test_interaction_with_a_combination_product_side(screen_rx):
    finding = by_ref(screen_rx(["Marevan", "Septrin"]), "I006")
    assert finding.severity == "major"
    assert "Sulfamethoxazole + Trimethoprim" in finding.subjects


# --- allergies ---------------------------------------------------------------------

def _allergy_cases():
    for name, allergy_class in _KB.allergy_classes.items():
        for side in allergy_class.triggers:
            yield pytest.param(name, side.label, "trigger", id=f"{name}-trigger-{side.label}")
        trigger_keys = {s.ingredient_keys for s in allergy_class.triggers}
        for side in allergy_class.cross_reactive:
            if side.ingredient_keys not in trigger_keys:
                yield pytest.param(name, side.label, "cross_reactive", id=f"{name}-cross-{side.label}")


@pytest.mark.parametrize("class_name, label, match_kind", list(_allergy_cases()))
def test_allergy_class_fires(kb, screen_rx, class_name, label, match_kind):
    policy = kb.find_policy("allergy", class_name, match_kind)
    result = screen_rx([brand_of(kb, label)], allergies=[class_name.replace("_", " ")])
    finding = by_ref(result, class_name)
    assert finding.type == "allergy"
    assert finding.match_kind == match_kind
    assert finding.disposition == policy.disposition
    assert finding.severity == policy.severity
    assert finding.subjects == [label]
    assert kb.allergy_classes[class_name].source in finding.sources


def test_demo_case_penicillin_allergy_and_amoxicillin(screen_rx):
    result = screen_rx([("Amoxil", "500 mg", "1", "TDS")], allergies=["Penicillin"])
    assert result.outcome == "alert"
    finding = by_ref(result, "penicillin")
    assert (finding.severity, finding.disposition, finding.match_kind) == ("major", "alert", "trigger")
    kinds = {e.kind for e in finding.evidence}
    assert kinds == {"rule", "prescription_line", "patient_record"}


def test_penicillin_allergy_and_cephalosporin_is_a_moderate_alert(screen_rx):
    finding = by_ref(screen_rx(["Ceporex"], allergies=["Penicillin"]), "penicillin")
    assert (finding.severity, finding.disposition, finding.match_kind) == ("moderate", "alert", "cross_reactive")


def test_opioid_allergy_requires_review_not_an_alert(screen_rx):
    result = screen_rx(["Tramal"], allergies=["Codeine"])
    finding = by_ref(result, "opioid")
    assert finding.disposition == "requires_review" and finding.severity is None
    assert result.outcome == "requires_review"


def test_opioid_allergy_flags_co_codamol_but_not_plain_paracetamol(screen_rx):
    assert "opioid" in refs(screen_rx(["Panadeine"], allergies=["Opioids"]))
    plain = screen_rx(["Panadol"], allergies=["Opioids"])
    assert plain.outcome == "no_alert" and not plain.findings


@pytest.mark.parametrize(
    "drug, allergy",
    [("Lasix", "Sulfa"), ("Hydrochlorothiazide", "Sulfa"), ("Daonil", "Sulfonamide"),
     ("Zithromax", "Penicillin"), ("Ciproxin", "Penicillin"), ("Panadol", "NSAIDs")],
)
def test_near_miss_allergies_stay_silent(screen_rx, drug, allergy):
    result = screen_rx([drug], allergies=[allergy])
    assert result.outcome == "no_alert" and not result.findings


def test_allergy_recorded_by_ingredient_or_brand_maps_to_its_class(screen_rx):
    assert "penicillin" in refs(screen_rx(["Augmentin"], allergies=["Amoxicillin"]))
    assert "penicillin" in refs(screen_rx(["Floxapen"], allergies=["Amoxil"]))
    assert "nsaid" in refs(screen_rx(["Voltaren"], allergies=["Aspirin"]))


def test_allergy_to_an_ingredient_outside_every_class_fires_alg900(screen_rx):
    result = screen_rx(["Glucophage"], allergies=["Metformin"])
    finding = by_ref(result, "ALG900")
    assert (finding.severity, finding.disposition) == ("major", "alert")
    assert not screen_rx(["Panadol"], allergies=["Metformin"]).findings


def test_one_drug_one_allergy_gives_one_finding(screen_rx):
    result = screen_rx(["Amoxil"], allergies=["Penicillin"])
    assert len(result.findings) == 1


def test_allergy_is_not_checked_against_current_medicines(screen_rx):
    result = screen_rx(["Panadol"], allergies=["Penicillin"], active=["Amoxil"])
    assert not result.findings


# --- duplicates --------------------------------------------------------------------

def _duplicate_pairs():
    for rule in _KB.duplicates:
        for a, b in combinations(sorted(rule.member_ids), 2):
            yield pytest.param(rule.rule_id, a, b, id=f"{rule.rule_id}-{a}-{b}")


@pytest.mark.parametrize("rule_id, a, b", list(_duplicate_pairs()))
def test_duplicate_rule_fires_for_each_member_pair(kb, screen_rx, rule_id, a, b):
    # A stated analgesic strength keeps aspirin inside DUP003.
    def line(catalogue_id):
        drug = kb.drugs[catalogue_id]
        return (drug.brand_names[0], "300 mg") if drug.active_ingredients == "Aspirin" else (drug.brand_names[0],)

    finding = by_ref(screen_rx([line(a), line(b)]), rule_id)
    assert "duplicate" in finding.types
    assert finding.disposition == "alert"
    rule = next(r for r in kb.duplicates if r.rule_id == rule_id)
    assert rule.source in finding.sources


def test_dup004_and_i012_merge_into_one_finding(screen_rx):
    result = screen_rx(["Envas", "Cozaar"])
    assert len(result.findings) == 1
    finding = result.findings[0]
    assert set(finding.rule_refs) == {"I012", "DUP004"}
    assert set(finding.types) == {"interaction", "duplicate"}
    assert finding.type == "interaction" and finding.severity == "major"
    assert len(finding.sources) >= 1


def test_lisinopril_and_losartan_fire_through_dup004_alone(screen_rx):
    result = screen_rx(["Zestril", "Cozaar"])
    assert refs(result) == {"DUP004"}


def test_low_dose_aspirin_with_ibuprofen_is_only_the_interaction(screen_rx):
    result = screen_rx([("Aspirin", "75 mg"), "Brufen"])
    assert refs(result) == {"I024"}
    assert result.findings[0].severity == "moderate"


def test_analgesic_dose_aspirin_with_ibuprofen_is_also_a_duplicate(screen_rx):
    result = screen_rx([("Aspirin", "300 mg"), "Brufen"])
    assert refs(result) == {"I024", "DUP003"}
    assert len(result.findings) == 1 and result.findings[0].severity == "major"


def test_aspirin_of_unstated_strength_counts_with_an_uncertainty_note(screen_rx):
    result = screen_rx(["Aspirin", "Brufen"])
    assert refs(result) == {"I024", "DUP003"}
    assert any("not stated" in note for note in result.findings[0].uncertainty)


def test_two_brands_of_the_same_catalogue_product(screen_rx):
    finding = by_ref(screen_rx(["Brufen", "Nurofen"]), "DUP003")
    assert finding.subjects == ["Ibuprofen"]
    assert set(finding.item_ids) == {"rx:1", "rx:2"}


def test_same_ingredient_without_a_curated_rule_fires_dup900(screen_rx):
    assert refs(screen_rx(["Amoxil", "Moxilin"])) == {"DUP900"}
    assert refs(screen_rx(["Amoxil", "Augmentin"])) == {"DUP900"}


def test_same_product_as_a_current_medicine_requires_review(screen_rx):
    result = screen_rx(["Panadol"], active=["Paracetamol"])
    finding = by_ref(result, "DUP901")
    assert finding.disposition == "requires_review"
    assert result.outcome == "requires_review"


@pytest.mark.parametrize(
    "new_line, severity, total_note",
    [
        (("Panadeine", "8 mg/500 mg", "2", "QDS"), "major", "8000 mg/day"),  # 4 g + 4 g
        (("Panadeine", "8 mg/500 mg", "1", "BD"), "major", "5000 mg/day"),  # 4 g + 1 g
    ],
)
def test_dup001_reaches_major_at_the_daily_maximum(screen_rx, new_line, severity, total_note):
    result = screen_rx([new_line], active=[("Paracetamol", "500 mg", "2", "QDS")])
    finding = by_ref(result, "DUP001")
    assert finding.severity == severity
    assert total_note in finding.why
    assert "LIM001" in finding.rule_refs


def test_dup001_below_the_daily_maximum_stays_moderate(screen_rx):
    result = screen_rx([("Panadeine", "8 mg/500 mg", "1", "BD")], active=[("Paracetamol", "500 mg", "1", "BD")])
    finding = by_ref(result, "DUP001")
    assert finding.severity == "moderate"
    assert "2000 mg/day" in finding.why and not finding.uncertainty


def test_dup001_with_unknown_directions_says_so(screen_rx):
    result = screen_rx(["Panadeine"], active=["Paracetamol"])
    finding = by_ref(result, "DUP001")
    assert finding.severity == "moderate"
    assert any("could not be calculated" in note for note in finding.uncertainty)


def test_dup001_handles_syrup_concentration(screen_rx):
    # 10 ml of 120 mg/5 ml four times a day = 960 mg; plus 1 g x 4 = 4000 mg.
    result = screen_rx(
        [("Panadol Syrup", "120 mg/5 ml", "10 ml", "QDS"), ("Panadol", "1 g", "1", "QDS")]
    )
    finding = by_ref(result, "DUP001")
    assert "4960 mg/day" in finding.why and finding.severity == "major"


# --- missing context ---------------------------------------------------------------

def test_unknown_allergy_status_requires_review(screen_rx):
    result = screen_rx(["Panadol"], allergies=None)
    assert refs(result) == {"MC001"} and result.outcome == "requires_review"


def test_unknown_current_medicines_require_review(screen_rx):
    result = screen_rx(["Panadol"], active=None)
    assert refs(result) == {"MC002"} and result.outcome == "requires_review"


def test_drug_not_in_catalogue_requires_review(screen_rx):
    result = screen_rx(["Zentrolex"])
    finding = by_ref(result, "MC003")
    assert finding.subjects == ["Zentrolex"] and result.outcome == "requires_review"


def test_misspelt_drug_is_screened_and_also_flagged(screen_rx):
    result = screen_rx(["Amoxcillin"], allergies=["Penicillin"])
    assert refs(result) == {"penicillin", "MC003"}
    assert result.outcome == "alert"


def test_unrecognised_allergy_requires_review(screen_rx):
    result = screen_rx(["Panadol"], allergies=["Shellfish"])
    assert refs(result) == {"MC004"} and result.outcome == "requires_review"


def test_clean_prescription_has_no_findings(screen_rx):
    result = screen_rx([("Amoxil", "500 mg", "1", "TDS"), ("Panadol", "500 mg", "2", "TDS")])
    assert result.outcome == "no_alert" and result.findings == []


# --- general properties ------------------------------------------------------------

def test_every_finding_cites_a_source_and_a_known_rule(kb, screen_rx):
    result = screen_rx(
        ["Amoxil", "Brufen", "Voltaren", "Klacid", "Zentrolex"],
        allergies=["Penicillin", "Shellfish"],
        active=["Warfarin", "Simvastatin"],
    )
    assert len(result.findings) >= 6
    known = kb.rule_ids()
    for finding in result.findings:
        assert finding.sources and all(finding.sources)
        assert finding.rule_refs and set(finding.rule_refs) <= known
        assert finding.what and finding.why and finding.action
        assert finding.kb_version == kb.version


def test_findings_are_ordered_most_severe_first(screen_rx):
    result = screen_rx(
        ["Klacid", "Losec", "Zentrolex"], active=["Simvastatin", "Clopidogrel", "Warfarin"]
    )
    ranks = [(f.disposition, f.severity) for f in result.findings]
    assert ranks[0] == ("alert", "contraindicated")
    assert ranks[-1] == ("requires_review", None)
    assert [f.finding_id for f in result.findings] == [f"f{i}" for i in range(1, len(ranks) + 1)]


def test_screening_is_deterministic(screen_rx):
    lines, kwargs = ["Brufen", "Voltaren", "Klacid"], {"active": ["Warfarin", "Simvastatin"]}
    first = screen_rx(lines, **kwargs).model_dump()
    assert all(screen_rx(lines, **kwargs).model_dump() == first for _ in range(3))
