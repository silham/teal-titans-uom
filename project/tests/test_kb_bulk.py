"""Bulk import of knowledge-base entries from CSV: reading, matching rows to entries and checking the whole
(no database)."""

from __future__ import annotations

import csv
import io

import pytest

from conftest import make_patient, make_rx
from pharmalens.kb.loader import OverlayEntry, build_kb, read_base
from pharmalens.knowledge import bulk, models
from pharmalens.pipeline import run_screening

DRUG_HEADER = "brand_names,active_ingredients,strength,form,drug_class,source"
INTERACTION_HEADER = "drug_a,drug_b,severity,mechanism_effect,recommended_action,source"
NEWDOL = "Newdol,Newdrug,10 mg,tablet,Test class,Test source"
INTERACTION = "Newdrug,Warfarin,major,Raises the level,Monitor closely,Test source"


@pytest.fixture(scope="module")
def base(data_dir):
    return read_base(data_dir)


@pytest.fixture(scope="module")
def kb(base):
    return build_kb(base)


def upload(kind: str, *lines: str, name: str | None = None) -> bulk.Upload:
    return bulk.Upload(kind, name or f"{kind}.csv", ("\n".join(lines) + "\n").encode())


def drugs(*rows: str, header: str = DRUG_HEADER) -> bulk.Upload:
    return upload("drug", header, *rows)


def interactions(*rows: str, header: str = INTERACTION_HEADER) -> bulk.Upload:
    return upload("interaction", header, *rows)


@pytest.fixture
def plan(base, kb, data_dir):
    def run(*uploads, entries=(), current=None, known=None, with_impact=False):
        return bulk.plan_batch(base, current or kb, list(entries), list(uploads), data_dir, known,
                               with_impact=with_impact)
    return run


def messages(result: bulk.Plan) -> str:
    return "\n".join(p.text() for p in result.errors)


# --- reading ---------------------------------------------------------------------

def test_a_spreadsheet_export_with_a_byte_order_mark_and_blank_lines_is_read(plan):
    data = f"﻿{DRUG_HEADER}\r\n\"Newdol; Newdol SR\",Newdrug,10 mg,tablet,Test class,Test source\r\n,,,,,\r\n"
    result = plan(bulk.Upload("drug", "a.csv", data.encode("utf-8")))
    assert result.ok, messages(result)
    assert [(r.line, r.action, r.body["brand_names"]) for r in result.rows] == [(2, "add", ["Newdol", "Newdol SR"])]


@pytest.mark.parametrize("data, expected", [
    (b"", "empty"),
    (b"brand_names,strength\nA,1 mg\n", "Missing column"),
    ((DRUG_HEADER + ",colour\n" + NEWDOL + ",red\n").encode(), "Unknown column(s): colour"),
    ((DRUG_HEADER + "\n").encode(), "no rows"),
    (DRUG_HEADER.encode() + b"\n\xff\xfe,x,1 mg,tablet,c,source\n", "not UTF-8"),
    ((DRUG_HEADER + "\nNewdol,Newdrug,10 mg,tablet,Painkiller, mild,Test source\n").encode(), "Expected 6 values"),
    (b"x" * (bulk.MAX_FILE_BYTES + 1), "larger than"),
])
def test_a_file_that_cannot_be_read_is_refused_with_the_reason(plan, data, expected):
    result = plan(bulk.Upload("drug", "a.csv", data))
    assert not result.ok and expected in messages(result)


def test_a_bad_value_is_reported_against_its_line_and_column(plan):
    result = plan(drugs(NEWDOL, "Other,Otherdrug,10 mg,tablet,Test class,", header=DRUG_HEADER),
                  interactions("Warfarin,Metformin,severe,Raises the level,Monitor,Test source"))
    found = {(p.file, p.line, p.column) for p in result.errors}
    assert ("drug.csv", 3, "source") in found and ("interaction.csv", 2, "severity") in found
    assert result.kb is None


def test_a_strength_screening_cannot_read_is_refused(plan):
    result = plan(drugs("Newdol,Newdrug,a lot,tablet,Test class,Test source"))
    assert "cannot be read" in messages(result) and result.errors[0].line == 2


def test_text_that_looks_like_an_identity_card_number_is_refused(plan):
    result = plan(drugs("Newdol,Newdrug,10 mg,tablet,Test class,Seen in 199012345678"))
    assert not result.ok


# --- matching rows to entries --------------------------------------------------------

def test_importing_the_curated_files_changes_nothing(plan, base, data_dir):
    files = [bulk.Upload(kind, path.name, path.read_bytes()) for kind, path in (
        ("drug", data_dir / "drug_catalogue.csv"), ("interaction", data_dir / "rules" / "interactions.csv"),
        ("allergy_class", data_dir / "rules" / "allergy_classes.csv"))]
    result = plan(*files, with_impact=True)
    assert result.ok, messages(result)
    total = len(base.drugs) + len(base.interactions) + len(base.allergy_classes)
    assert result.counts() == {"add": 0, "replace": 0, "unchanged": total}
    assert result.impact is None


@pytest.mark.parametrize("kind", bulk.KINDS)
def test_an_unedited_template_changes_nothing(plan, kb, kind):
    result = plan(bulk.Upload(kind, "t.csv", ("﻿" + bulk.template(kind, kb)).encode()))
    assert result.ok, messages(result)
    assert result.counts() == {"add": 0, "replace": 0, "unchanged": 1}


def _rewritten(data_dir, relative: str, key: str, column: str, value: str) -> str:
    rows = list(csv.DictReader(io.StringIO((data_dir / relative).read_text(encoding="utf-8"))))
    row = next(r for r in rows if key in r.values())
    row[column] = value
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(row))
    writer.writeheader()
    writer.writerow(row)
    return out.getvalue()


def test_a_row_with_an_id_corrects_that_entry(plan, data_dir):
    text = _rewritten(data_dir, "rules/interactions.csv", "I001", "severity", "contraindicated")
    result = plan(bulk.Upload("interaction", "i.csv", text.encode()))
    assert result.ok, messages(result)
    [row] = result.rows
    assert (row.key, row.action, row.before["severity"]) == ("I001", "replace", "major")


def test_a_rule_for_a_pair_already_covered_replaces_it_whichever_way_round(plan):
    result = plan(interactions("Ibuprofen,Warfarin,moderate,Raises the level,Monitor closely,Test source"))
    assert result.ok, messages(result)
    assert [(r.key, r.action) for r in result.rows] == [("I001", "replace")]


def test_a_product_is_matched_only_when_it_shares_a_name(plan, kb):
    drug = kb.drugs["D001"]
    same = f"{drug.brand_names[0]},{drug.active_ingredients},{drug.strength},{drug.form},Corrected class,Source here"
    other = f"Otherbrand,{drug.active_ingredients},{drug.strength},{drug.form},{drug.drug_class},Source here"
    result = plan(drugs(same, other))
    assert result.ok, messages(result)
    assert [r.action for r in result.rows] == ["replace", "add"]
    assert result.rows[0].key == "D001" and result.rows[1].key.startswith("new-")


def test_a_correction_without_an_optional_column_keeps_what_the_entry_says(plan, kb):
    drug = next(d for d in kb.drugs.values() if d.rxcui)
    row = f"{drug.catalogue_id},{'; '.join(drug.brand_names)},{drug.active_ingredients},{drug.strength},{drug.form},New class,Source here"
    result = plan(drugs(row, header="catalogue_id," + DRUG_HEADER))
    assert result.ok, messages(result)
    assert result.rows[0].body["rxcui"] == drug.rxcui


def test_an_unknown_id_is_ignored_with_a_warning(plan):
    result = plan(drugs("C9999," + NEWDOL, header="catalogue_id," + DRUG_HEADER))
    assert result.ok, messages(result)
    assert result.rows[0].action == "add" and any("C9999" in w for w in result.warnings)


def test_a_removed_entry_can_be_restored_by_its_id(base, kb, plan):
    retired = OverlayEntry(entry_id="kbe_gone", kind="interaction", key="I001", op="retire", body={},
                           origin="admin", approved_on="2026-11-28")
    current = build_kb(base, [retired])
    result = plan(interactions("I001,Warfarin,Ibuprofen,major,Bleeding risk,Avoid,Test source",
                               header="rule_id," + INTERACTION_HEADER),
                  entries=[retired], current=current,
                  known={**{k: frozenset() for k in bulk.KINDS}, "interaction": frozenset({"I001"})})
    assert result.ok, messages(result)
    assert [(r.key, r.action) for r in result.rows] == [("I001", "replace")]


@pytest.mark.parametrize("second", [NEWDOL, "Newdol,Otherdrug,5 mg,tablet,Test class,Test source"])
def test_two_rows_of_one_file_cannot_clash(plan, second):
    result = plan(drugs(NEWDOL, second))
    assert not result.ok and {p.line for p in result.errors} & {2, 3}
    assert "new-" not in messages(result)


def test_two_rules_for_one_pair_in_a_file_are_refused(plan):
    result = plan(interactions("Metformin,Amlodipine,major,Raises it,Monitor it,Test source",
                               "Amlodipine,Metformin,moderate,Raises it,Monitor it,Test source"))
    assert not result.ok and "new-" not in messages(result)


# --- the whole import together -----------------------------------------------------------

def test_a_rule_may_name_a_medicine_arriving_in_the_same_import(plan):
    result = plan(interactions(INTERACTION), drugs(NEWDOL), with_impact=True)
    assert result.ok, messages(result)
    assert result.counts()["add"] == 2 and result.impact["cases_run"] > 0
    warfarin = next(d for d in result.kb.drugs.values() if d.active_ingredients == "Warfarin")
    rx = make_rx(("Newdol", "10 mg"), (warfarin.brand_names[0], warfarin.strength))
    findings = run_screening(rx, make_patient(), result.kb).screening.findings
    assert any("new-interaction-2" in f.rule_refs for f in findings)


def test_a_name_no_medicine_contains_is_reported_against_its_row(plan):
    result = plan(interactions(INTERACTION))
    [problem] = result.errors
    assert (problem.line, problem.column) == (2, "drug_a") and "Newdrug" in problem.message


def test_a_new_allergy_class_needs_its_severity_and_may_name_a_new_medicine(plan):
    header = ",".join(bulk.TEMPLATE_ORDER["allergy_class"])
    incomplete = "newclass,Newdrug,,Notes here,Avoid it,Test source,,,,,"
    complete = "newclass,Newdrug,,Notes here,Avoid it,Test source,newdrugs,Major,alert,,"
    assert not plan(upload("allergy_class", header, incomplete), drugs(NEWDOL)).ok
    result = plan(upload("allergy_class", header, complete), drugs(NEWDOL))
    assert result.ok, messages(result)
    assert result.kb.allergy_classes["newclass"].aliases == ("newdrugs",)


def test_an_alias_that_names_a_medicine_is_reported_against_its_row(plan):
    header = ",".join(bulk.TEMPLATE_ORDER["allergy_class"])
    row = "newclass,Newdrug,,Notes here,Avoid it,Test source,Warfarin,major,alert,,"
    [problem] = plan(upload("allergy_class", header, row), drugs(NEWDOL)).errors
    assert problem.line == 2 and "name of a medicine" in problem.message


def test_the_cleaned_rows_are_valid_entries(plan):
    result = plan(drugs(NEWDOL), interactions(INTERACTION))
    for row in result.rows:
        assert models.parse_body(row.kind, row.body) == row.body
