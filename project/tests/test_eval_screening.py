from __future__ import annotations

from collections import Counter

from pharmalens.datasets import load_labels, load_patients, load_test_cases
from pharmalens.eval.run import run_screening_eval


def test_fixture_cases_reference_existing_patients_and_prescriptions(data_dir):
    patients, labels = load_patients(data_dir), load_labels(data_dir)
    cases = load_test_cases(data_dir)
    assert 20 <= len(cases) <= 40
    for case in cases:
        assert case.patient_id in patients, case.case_id
        assert case.prescription_id in labels, case.case_id


def test_fixture_mix_follows_the_evaluation_plan(data_dir):
    mix = Counter(case.category for case in load_test_cases(data_dir))
    assert mix["allergy"] >= 4
    assert mix["interaction_major"] >= 5
    assert mix["interaction_moderate"] >= 3
    assert mix["duplicate"] >= 3
    assert mix["missing_context"] >= 3
    assert mix["clean"] >= 5
    assert mix["near_miss"] >= 1


def test_expected_findings_point_at_existing_rules(kb, data_dir):
    known = kb.rule_ids()
    for case in load_test_cases(data_dir):
        for expected in case.expected_findings:
            assert expected.rule_ref in known, (case.case_id, expected.rule_ref)


def test_screening_only_run_meets_every_target(data_dir):
    report = run_screening_eval(data_dir)
    assert report["failures"] == []
    summary = report["summary"]
    assert summary["M3_high_risk_detection"]["percent"] == 100.0
    assert summary["M4_severity_agreement"]["percent"] == 100.0
    assert summary["M5a_unexpected_findings"]["hits"] == 0
    assert summary["M5b_clean_cases_alerted"]["hits"] == 0
    assert summary["M6_evidence_linkage"]["percent"] == 100.0
    assert summary["M8_escalation_on_missing_info"]["percent"] == 100.0
    assert all(t["met"] for t in report["targets"].values())
    assert report["datasets"]["test_cases"]["is_fixture"] is True
