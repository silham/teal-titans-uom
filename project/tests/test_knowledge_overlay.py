"""The overlay of approved entries over the curated CSV files (no database)."""

from __future__ import annotations

import pytest

from conftest import make_patient, make_rx
from pharmalens.kb.loader import KnowledgeBaseError, OverlayEntry, build_kb, build_tolerant, load_kb, read_base
from pharmalens.knowledge import models, overlay, review
from pharmalens.pipeline import run_screening


@pytest.fixture(scope="module")
def base(data_dir):
    return read_base(data_dir)


def entry(kind: str, key: str, body: dict | None = None, op: str = "add", number: int = 1,
          origin: str = "community") -> OverlayEntry:
    return OverlayEntry(entry_id=f"kbe_{key}_{number}", kind=kind, key=key, op=op,
                        body=models.parse_body(kind, body) if body is not None else {}, origin=origin,
                        approved_on="2026-11-28")


def drug(brand: str, ingredients: str, strength: str = "500 mg", **more) -> dict:
    return {"brand_names": [brand], "active_ingredients": ingredients, "strength": strength, "form": "tablet",
            "drug_class": "Test class", "source": "Test source", **more}


def interaction(a: str, b: str, severity: str = "major") -> dict:
    return {"drug_a": a, "drug_b": b, "severity": severity, "mechanism_effect": "Raises the level",
            "recommended_action": "Monitor closely", "source": "openFDA label"}


def allergy(name: str = "statin", **more) -> dict:
    return {"name": name, "trigger_ingredients": ["Atorvastatin"], "cross_reactive_ingredients": ["Simvastatin"],
            "cross_reactivity_notes": "Shared mechanism", "recommended_action": "Avoid the class",
            "source": "Case series", "aliases": ["statin drugs"], "trigger_severity": "major",
            "trigger_disposition": "alert", "cross_disposition": "requires_review", **more}


def test_no_entries_leaves_the_knowledge_base_and_its_version_as_they_were(base, data_dir):
    assert build_kb(base, []) == load_kb(data_dir)
    assert build_kb(base, []).version == load_kb(data_dir).version


def test_an_entry_changes_the_version_and_the_version_depends_on_its_content(base):
    plain = build_kb(base).version
    one = build_kb(base, [entry("drug", "C0001", drug("Newdol", "Newdrug"))]).version
    other = build_kb(base, [entry("drug", "C0001", drug("Newdol", "Newdrug", "250 mg"))]).version
    assert len({plain, one, other}) == 3


def test_every_curated_entry_can_be_read_out_and_written_back_unchanged(base):
    kb = build_kb(base)
    keys = [*(("drug", k) for k in kb.drugs), *(("allergy_class", k) for k in kb.allergy_classes),
            *(("interaction", r.rule_id) for r in kb.interactions)]
    entries = [entry(kind, key, overlay.current_body(kb, [], kind, key), op="replace") for kind, key in keys]
    rebuilt = build_kb(base, entries)
    assert set(rebuilt.drugs) == set(kb.drugs)
    assert [r.member_ids for r in rebuilt.duplicates] == [r.member_ids for r in kb.duplicates]
    for name, allergy_class in kb.allergy_classes.items():
        after = rebuilt.allergy_classes[name]
        assert (after.triggers, after.cross_reactive) == (allergy_class.triggers, allergy_class.cross_reactive)
        for match in ("trigger", "cross_reactive"):
            was, now = kb.find_policy("allergy", name, match), rebuilt.find_policy("allergy", name, match)
            assert (was is None) == (now is None)
            assert not was or (was.severity, was.disposition) == (now.severity, now.disposition)


def test_an_added_paracetamol_product_joins_the_duplicate_rule_and_is_cited(base):
    kb = build_kb(base, [entry("drug", "C0001", drug("Calpol Extra", "Paracetamol", "650 mg"))])
    rule = next(r for r in kb.duplicates if r.rule_id == "DUP001")
    assert "C0001" in rule.member_ids
    result = run_screening(make_rx(("Calpol Extra", "650 mg"), ("Panadol", "500 mg")), make_patient(), kb).screening
    finding = next(f for f in result.findings if "DUP001" in f.rule_refs)
    assert any("PharmaLens community entry kbe_C0001_1" in s for s in finding.sources)


def test_an_added_product_joins_a_class_rule_only_when_it_names_it(base):
    outside = build_kb(base, [entry("drug", "C0001", drug("Napra", "Naproxen"))])
    inside = build_kb(base, [entry("drug", "C0001", drug("Napra", "Naproxen", duplicate_groups=["DUP003"]))])
    members = lambda kb: next(r for r in kb.duplicates if r.rule_id == "DUP003").member_ids  # noqa: E731
    assert "C0001" not in members(outside) and "C0001" in members(inside)
    with pytest.raises(KnowledgeBaseError, match="unknown duplicate groups"):
        build_kb(base, [entry("drug", "C0001", drug("Napra", "Naproxen", duplicate_groups=["DUP999"]))])


def test_an_added_interaction_produces_a_finding_that_names_its_source(base):
    kb = build_kb(base, [entry("interaction", "CI001", interaction("Metformin", "Amlodipine"))])
    result = run_screening(make_rx("Glucophage", "Norvasc"), make_patient(), kb).screening
    finding = next(f for f in result.findings if "CI001" in f.rule_refs)
    assert finding.severity == "major" and finding.disposition == "alert"
    assert finding.sources == ["PharmaLens community entry kbe_CI001_1, approved 2026-11-28; openFDA label"]


def test_an_added_allergy_class_screens_with_its_own_severities_and_aliases(base):
    kb = build_kb(base, [entry("allergy_class", "statin", allergy())])
    assert kb.policy("ALGC-statin-T").status == "provisional"
    for recorded in ("statin", "Statin drugs"):
        result = run_screening(make_rx("Lipitor", "Zocor"), make_patient(allergies=[recorded]), kb).screening
        found = {f.match_kind: f for f in result.findings if f.type == "allergy"}
        assert found["trigger"].severity == "major"
        assert found["cross_reactive"].disposition == "requires_review"
        assert found["trigger"].action == "Avoid the class"


def test_an_alias_cannot_take_over_a_medicine_name_or_another_class(base):
    for alias in ("Panadol", "Warfarin", "penicillin"):
        with pytest.raises(KnowledgeBaseError, match="alias"):
            build_kb(base, [entry("allergy_class", "statin", allergy(aliases=[alias]))])


def test_curated_entries_can_be_replaced_and_retired(base):
    body = overlay.current_body(build_kb(base), [], "interaction", "I001")
    softened = build_kb(base, [entry("interaction", "I001", {**body, "severity": "moderate"}, op="replace",
                                     origin="admin")])
    rule = next(r for r in softened.interactions if r.rule_id == "I001")
    assert rule.severity == "moderate" and rule.origin == "admin"
    gone = build_kb(base, [entry("interaction", "I001", op="retire")])
    assert "I001" not in gone.rule_ids()
    no_class = build_kb(base, [entry("allergy_class", "opioid", op="retire")])
    assert "opioid" not in no_class.allergy_classes and "ALGP08" not in no_class.policies


def test_retiring_a_medicine_removes_it_from_duplicate_rules(base):
    kb = build_kb(base, [entry("drug", "D002", op="retire")])  # the paracetamol syrup
    assert "D002" not in kb.drugs
    assert "D002" not in next(r for r in kb.duplicates if r.rule_id == "DUP001").member_ids


def test_an_entry_that_does_not_hold_together_is_refused(base):
    with pytest.raises(KnowledgeBaseError, match="ingredient not in catalogue"):
        build_kb(base, [entry("interaction", "CI001", interaction("Warfarin", "Unobtainium"))])
    with pytest.raises(KnowledgeBaseError, match="ingredient not in catalogue"):
        build_kb(base, [entry("drug", "D033", op="retire")])  # warfarin is still named by interaction rules


def test_the_tolerant_build_keeps_the_good_entries_in_any_order(base):
    entries = [
        entry("interaction", "CI001", interaction("Newdrug", "Warfarin")),  # needs the medicine listed after it
        entry("interaction", "CI002", interaction("Warfarin", "Unobtainium")),
        entry("drug", "C0001", drug("Newdol", "Newdrug")),
    ]
    kb, used, left_out = build_tolerant(base, entries)
    assert {e.key for e in used} == {"CI001", "C0001"}
    assert [(e.key, "Unobtainium" in why) for e, why in left_out] == [("CI002", True)]
    assert "CI001" in kb.rule_ids() and "CI002" not in kb.rule_ids()


def run_preview(base, data_dir, **change):
    return overlay.preview(base, build_kb(base), [], data_dir, **change)


def test_preview_refuses_a_name_that_could_be_read_as_another_medicine(base, data_dir):
    result = run_preview(base, data_dir, kind="drug", action="add", key=None,
                         body=models.parse_body("drug", drug("Panadol", "Ibuprofen")))
    assert not result.ok and "different ingredients" in result.problems[0]


def test_preview_refuses_a_product_named_after_an_ingredient_it_lacks(base, data_dir):
    result = run_preview(base, data_dir, kind="drug", action="add", key=None,
                         body=models.parse_body("drug", drug("Clavulanic acid", "Newdrug")))
    assert not result.ok and "does not contain" in result.problems[0]


def test_preview_refuses_a_second_rule_for_one_pair_and_an_unreadable_strength(base, data_dir):
    pair = run_preview(base, data_dir, kind="interaction", action="add", key=None,
                       body=models.parse_body("interaction", interaction("Ibuprofen", "Warfarin")))
    assert not pair.ok and "I001" in pair.problems[0]
    strength = run_preview(base, data_dir, kind="drug", action="add", key=None,
                           body=models.parse_body("drug", drug("Newdol", "Newdrug", "strong")))
    assert not strength.ok and "strength" in strength.problems[0]


def test_preview_reports_the_screening_cases_a_change_would_alter(base, data_dir):
    result = run_preview(base, data_dir, kind="allergy_class", action="retire", key="penicillin", body=None)
    assert result.ok and result.impact["cases_run"] > 0 and result.changes_cases
    changed = result.impact["changed_cases"][0]
    assert changed["removed"] or changed["added"]
    quiet = run_preview(base, data_dir, kind="drug", action="add", key=None,
                        body=models.parse_body("drug", drug("Newdol", "Newdrug")))
    assert quiet.ok and not quiet.changes_cases


@pytest.mark.parametrize("text", ["patient 199012345678 reacted", "NIC 901234567V", "901234567 x"])
def test_national_identity_numbers_are_noticed(text):
    assert review.mentions_nic({"note": [text]})


@pytest.mark.parametrize("text", ["RxCUI 11289", "4000 mg per day", "set 1234567890123", "approved 2026-11-28"])
def test_ordinary_numbers_are_not_taken_for_identity_numbers(text):
    assert not review.mentions_nic(text)


@pytest.mark.parametrize("verdicts,eligible,expected", [
    ([], 0, ("awaiting_admin", "no_reviewers")),
    (["agree", "agree"], 5, None),
    (["agree", "agree", "disagree"], 5, ("awaiting_admin", "agreed")),
    (["disagree", "disagree", "agree"], 5, ("peer_declined", "declined")),
    (["agree", "disagree", "unsure"], 5, None),
    (["agree", "disagree", "unsure"], 3, ("awaiting_admin", "incomplete")),
    (["agree"], 1, ("awaiting_admin", "agreed")),
])
def test_how_votes_close_a_peer_review(verdicts, eligible, expected):
    assert review.tally(verdicts, eligible, quorum=3) == expected
