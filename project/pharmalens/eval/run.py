"""Run the evaluation.

    python -m pharmalens.eval.run --mode screening [--out DIR] [--strict]

Screening mode feeds the ground-truth extraction into Reconcile -> Contextualize
-> Screen, which isolates the rules engine from extraction errors.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import get_settings
from ..datasets import (
    label_to_extraction,
    labels_file,
    load_labels,
    load_patients,
    load_test_cases,
    patients_file,
    test_cases_file,
)
from ..kb.loader import KnowledgeBase, load_kb
from ..pipeline import run_screening
from .metrics import ScreeningScore, score_case

# Proposed targets from docs/research/evaluation_plan.md §4 (pending the clinical advisor).
SCREENING_TARGETS = {
    "M3_high_risk_detection": ("min", 100.0),
    "M4_severity_agreement": ("min", 100.0),
    "M5a_unexpected_findings": ("max", 10.0),
    "M5b_clean_cases_alerted": ("max", 0.0),
    "M6_evidence_linkage": ("min", 100.0),
    "M8_escalation_on_missing_info": ("min", 100.0),
}


def run_screening_eval(data_dir: Path, kb: KnowledgeBase | None = None) -> dict[str, Any]:
    """Score the screening cases against `kb`, or the curated knowledge base."""
    kb = kb or load_kb(data_dir)
    patients = load_patients(data_dir)
    labels = load_labels(data_dir)
    cases = load_test_cases(data_dir)
    score = ScreeningScore()
    per_case: list[dict[str, Any]] = []
    for case in cases:
        if case.patient_id not in patients or case.prescription_id not in labels:
            score.failures.append(
                {"case_id": case.case_id, "cause": "test case references a missing patient or prescription",
                 "expected": [case.patient_id, case.prescription_id], "got": None}
            )
            continue
        extraction = label_to_extraction(labels[case.prescription_id])
        result = run_screening(extraction, patients[case.patient_id], kb).screening
        score_case(case, result, kb.rule_ids(), score)
        per_case.append(
            {
                "case_id": case.case_id,
                "category": case.category,
                "expected_outcome": case.expected_outcome,
                "outcome": result.outcome,
                "findings": [f.model_dump(mode="json") for f in result.findings],
            }
        )

    summary = score.summary()
    targets = {}
    for metric, (direction, target) in SCREENING_TARGETS.items():
        percent = summary[metric]["percent"]
        met = None if percent is None else (percent >= target if direction == "min" else percent <= target)
        targets[metric] = {"target": f"{'>=' if direction == 'min' else '<='} {target:g}%", "met": met}

    return {
        "mode": "screening",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kb_version": kb.version,
        "datasets": {
            "patients": patients_file(data_dir).stamp(data_dir),
            "test_cases": test_cases_file(data_dir).stamp(data_dir),
            "labels": labels_file(data_dir).stamp(data_dir),
        },
        "cases_run": len(per_case),
        "summary": summary,
        "targets": targets,
        "failures": score.failures,
        "limits": [
            "Synthetic data only.",
            "Test cases were written by the same team that wrote the rules, so these figures show the "
            "pipeline works, not that the ruleset is clinically complete.",
            "50-drug catalogue; no real pharmacy workflow; no external validation.",
            "Severities for allergy and duplicate rules are provisional (data/rules/engine_policy.csv).",
        ],
        "cases": per_case,
    }


def format_report(report: dict[str, Any]) -> str:
    lines = [
        f"PharmaLens evaluation: {report['mode']} mode",
        f"Knowledge base {report['kb_version']}, {report['cases_run']} cases",
    ]
    for name, stamp in report["datasets"].items():
        tag = "DEVELOPMENT FIXTURE" if stamp["is_fixture"] else "team dataset"
        lines.append(f"  {name}: {stamp['path']} ({tag}, {stamp['sha256']})")
    lines.append("")
    for metric, value in report["summary"].items():
        target = report["targets"].get(metric)
        percent = "n/a" if value["percent"] is None else f"{value['percent']}%"
        suffix = ""
        if target:
            verdict = {True: "met", False: "NOT MET", None: "n/a"}[target["met"]]
            suffix = f"   target {target['target']}: {verdict}"
        lines.append(f"  {metric:<34} {value['text']:>10}  {percent:>7}{suffix}")
    lines.append("")
    if report["failures"]:
        lines.append(f"Failures ({len(report['failures'])}):")
        for failure in report["failures"]:
            lines.append(f"  {failure['case_id']}: {failure['cause']} (expected {failure['expected']!r}, got {failure['got']!r})")
    else:
        lines.append("Failures: none")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["screening", "extraction", "e2e"], default="screening")
    parser.add_argument("--out", type=Path, default=None, help="directory for the JSON result file")
    parser.add_argument("--strict", action="store_true", help="exit 1 when a target is not met")
    parser.add_argument("--runs", type=int, default=3, help="extraction repeats (extraction mode)")
    parser.add_argument("--labels", type=Path, default=None,
                        help="extraction mode: a labels.json next to its images, instead of the default set")
    args = parser.parse_args(argv)

    data_dir = get_settings().data_dir
    if args.mode == "screening":
        report = run_screening_eval(data_dir)
        text = format_report(report)
    else:
        from .extraction_eval import format_extraction_report, run_extraction_eval

        report = run_extraction_eval(data_dir, runs=args.runs, end_to_end=args.mode == "e2e", labels_path=args.labels)
        text = format_extraction_report(report)
    print(text)

    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = args.out / f"{report['mode']}_{stamp}.json"
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nWrote {path}")

    unmet = [m for m, t in report.get("targets", {}).items() if t["met"] is False]
    return 1 if args.strict and unmet else 0


if __name__ == "__main__":
    sys.exit(main())
