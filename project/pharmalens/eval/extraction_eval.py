"""Extraction metrics M1 and M2, plus an end-to-end run without human correction.

M2 is defined two ways in the research docs, so both are reported:
  M2a  silent errors / all labelled fields   (evaluation_plan.md; the headline, has the target)
  M2b  silent errors / wrong fields          (vision_extraction.md)
A silent error is a wrong field that no review trigger flagged.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any

from ..config import get_settings
from ..contracts.extraction import ExtractionOutput
from ..datasets import labels_file, load_labels, load_patients, load_test_cases, patients_file, test_cases_file
from ..extraction.base import ProviderError, get_provider
from ..extraction.image import prepare_image
from ..extraction.review_triggers import apply_review_triggers
from ..agents.medication_identity import reconcile_item
from ..kb.glossary import parse_dose, parse_duration_days, parse_frequency
from ..kb.loader import KnowledgeBase, load_kb
from ..kb.strength import parse_strength
from ..pipeline import run_screening
from .metrics import Ratio, ScreeningScore, score_case

FIELDS = ("drug_name", "strength", "form", "dose", "frequency", "duration")
ALWAYS_REASONS = {"always_confirm_drug", "always_confirm_strength"}


def _plain(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


def _name_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9%]+", "", str(value or "").lower())


def field_matches(name: str, got: Any, expected: Any, kb: KnowledgeBase) -> bool:
    """A field is correct when its normalised value means the same as the label.

    A label may be a list of acceptable readings.
    """
    if isinstance(expected, list):
        return any(field_matches(name, got, option, kb) for option in expected)
    if _plain(got) == _plain(expected):
        return True
    if not got or not expected:
        return False
    if name == "drug_name":
        return _name_key(got) == _name_key(expected)
    if name == "strength":
        a, b = parse_strength(str(got)), parse_strength(str(expected))
        return bool(a and b) and [(c.amount_mg, c.per_amount, c.per_unit) for c in a] == [
            (c.amount_mg, c.per_amount, c.per_unit) for c in b]
    if name == "dose":
        a, b = parse_dose(str(got)), parse_dose(str(expected))
        return a[0] is not None and a == b
    if name == "frequency":
        a, b = parse_frequency(str(got), kb.glossary), parse_frequency(str(expected), kb.glossary)
        return "per_day" in a and a.get("per_day") == b.get("per_day") and a.get("as_needed") == b.get("as_needed") \
            and a.get("slot_total") == b.get("slot_total")
    if name == "duration":
        a = parse_duration_days(str(got))
        return a is not None and a == parse_duration_days(str(expected))
    return False


def _read_labels(data_dir: Path, labels_path: Path | None) -> tuple[dict[str, dict], Path, dict[str, Any]]:
    """Labels, the folder their images are in, and a dataset stamp."""
    if labels_path is None:
        source = labels_file(data_dir)
        return load_labels(data_dir), source.path.parent, source.stamp(data_dir)
    raw = labels_path.read_bytes()
    payload = json.loads(raw)
    records = payload["prescriptions"] if isinstance(payload, dict) else payload
    stamp = {"path": str(labels_path), "is_fixture": False, "sha256": hashlib.sha256(raw).hexdigest()[:12]}
    return {r["prescription_id"]: r for r in records}, labels_path.parent, stamp


async def _extract_all(
    labels: dict[str, dict], folder: Path, kb: KnowledgeBase
) -> tuple[dict[str, ExtractionOutput], dict[str, float], list[dict]]:
    settings = get_settings()
    provider = get_provider(settings)
    out: dict[str, ExtractionOutput] = {}
    seconds: dict[str, float] = {}
    errors: list[dict] = []
    for pid, label in labels.items():
        path = folder / label.get("image", "")
        if not path.is_file():
            errors.append({"prescription_id": pid, "cause": "image file missing"})
            continue
        prepared = prepare_image(path.read_bytes(), settings.extraction_max_edge)
        started = time.perf_counter()
        try:
            raw = await provider.extract(
                image=prepared.data, media_type=prepared.media_type, width=prepared.width,
                height=prepared.height, prescription_id=pid, source_image=path.name, kb=kb,
            )
        except ProviderError as exc:
            errors.append({"prescription_id": pid, "cause": f"provider error: {exc}"})
            continue
        out[pid] = apply_review_triggers(raw, kb, "image")
        seconds[pid] = time.perf_counter() - started
    return out, seconds, errors


def _score_extraction(extractions: dict[str, ExtractionOutput], labels: dict[str, dict], kb: KnowledgeBase) -> dict[str, Any]:
    overall, silent_all, silent_wrong = Ratio(), Ratio(), Ratio()
    substantive = Ratio()
    per_field: dict[str, Ratio] = defaultdict(Ratio)
    per_type: dict[str, Ratio] = defaultdict(Ratio)
    failures: list[dict] = []
    lines_read, lines_labelled, with_box = 0, 0, 0
    catalogue = {"exact": 0, "fuzzy": 0, "unresolved": 0}
    readings: dict[str, Any] = {}
    for pid, extraction in extractions.items():
        label = labels[pid]
        got_lines = {item.line_no: item for item in extraction.items}
        lines_read += len(extraction.items)
        lines_labelled += len(label["items"])
        readings[pid] = {"image_quality": extraction.image_quality, "unreadable_regions": extraction.unreadable_regions, "lines": []}
        for item in extraction.items:
            with_box += item.bbox is not None
            match = reconcile_item(item, kb).match if item.drug_name.text else "unresolved"
            catalogue[match] += 1
            readings[pid]["lines"].append({
                "line_no": item.line_no, "catalogue_match": match, "bbox": item.bbox,
                **{name: {"value": getattr(item, name).value, "raw_text": getattr(item, name).raw_text,
                          "needs_review": getattr(item, name).needs_review,
                          "review_reasons": getattr(item, name).review_reasons} for name in FIELDS},
            })
        for expected in label["items"]:
            got = got_lines.get(expected["line_no"])
            for name in FIELDS:
                if expected.get(name) is None:
                    continue
                field = getattr(got, name) if got else None
                correct = bool(field) and field_matches(name, field.value, expected[name], kb)
                flagged = bool(field) and field.needs_review
                overall.add(correct)
                per_field[name].add(correct)
                per_type[label.get("image_type", "unknown")].add(correct)
                silent = not correct and not flagged
                silent_all.add(silent)
                if not correct:
                    silent_wrong.add(silent)
                    failures.append({"prescription_id": pid, "line_no": expected["line_no"], "field": name,
                                     "expected": expected[name], "got": field.value if field else None,
                                     "flagged": flagged, "cause": "extraction error"})
                if field and name in {"drug_name", "strength"}:
                    substantive.add(bool(set(field.review_reasons) - ALWAYS_REASONS))
        extra = set(got_lines) - {i["line_no"] for i in label["items"]}
        for line_no in sorted(extra):
            failures.append({"prescription_id": pid, "line_no": line_no, "field": "*", "expected": None,
                             "got": got_lines[line_no].drug_name.value, "flagged": True, "cause": "extra line read"})
    return {
        "M1_field_accuracy": overall.as_dict(),
        "M1_by_field": {k: v.as_dict() for k, v in per_field.items()},
        "M1_by_image_type": {k: v.as_dict() for k, v in per_type.items()},
        "M2a_silent_errors_over_all_fields": silent_all.as_dict(),
        "M2b_silent_errors_over_wrong_fields": silent_wrong.as_dict(),
        "drug_and_strength_flagged_for_a_substantive_reason": substantive.as_dict(),
        "lines": {"labelled": lines_labelled, "read": lines_read, "with_bounding_box": with_box},
        "catalogue_match_of_lines_read": catalogue,
        "failures": failures,
        "readings": readings,
    }


def run_extraction_eval(
    data_dir: Path, runs: int = 3, end_to_end: bool = False, labels_path: Path | None = None
) -> dict[str, Any]:
    kb = load_kb(data_dir)
    labels, folder, stamp = _read_labels(data_dir, labels_path)
    settings = get_settings()
    run_reports: list[dict[str, Any]] = []
    last: dict[str, ExtractionOutput] = {}
    timings: list[float] = []
    for _ in range(max(1, runs)):
        extractions, seconds, errors = asyncio.run(_extract_all(labels, folder, kb))
        scored = _score_extraction(extractions, labels, kb)
        scored["provider_errors"] = errors
        run_reports.append(scored)
        timings.extend(seconds.values())
        last = extractions

    accuracies = [r["M1_field_accuracy"]["percent"] for r in run_reports if r["M1_field_accuracy"]["percent"] is not None]
    report: dict[str, Any] = {
        "mode": "e2e" if end_to_end else "extraction",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kb_version": kb.version,
        "provider": settings.extractor_provider,
        "model": {"anthropic": settings.anthropic_model, "openai": settings.openai_model,
                  "gemini": settings.gemini_model}.get(settings.extractor_provider.strip().lower()),
        "datasets": {"labels": stamp},
        "images": len(labels),
        "runs": run_reports,
        "M1_range_percent": [min(accuracies), max(accuracies)] if accuracies else None,
        "M7_machine_seconds_extraction": {
            "median": round(median(timings), 3) if timings else None,
            "worst": round(max(timings), 3) if timings else None,
        },
        "limits": [
            *(["Fixture images are rendered from their own labels in a clean printed style, so these figures "
               "say nothing about handwriting or poor photos."] if stamp["is_fixture"] else
              ["Labels were written by engineering from the images and not checked by a pharmacist; "
               "fields the labeller could not read are not scored."]),
            *(["The mock provider recognises fixture images by hash; its accuracy is not a model result."]
              if settings.extractor_provider.strip().lower() == "mock" else []),
            "Human confirmation time (the other half of M7) is not measured here.",
        ],
    }
    if end_to_end:
        patients = load_patients(data_dir)
        score = ScreeningScore()
        ran = 0
        for case in load_test_cases(data_dir):
            extraction = last.get(case.prescription_id)
            if extraction is None or case.patient_id not in patients:
                score.failures.append({"case_id": case.case_id, "cause": "no extraction for this case",
                                       "expected": case.prescription_id, "got": None})
                continue
            score_case(case, run_screening(extraction, patients[case.patient_id], kb).screening, kb.rule_ids(), score)
            ran += 1
        report["end_to_end"] = {
            "note": "Extraction output was passed to screening exactly as read, with no human correction.",
            "cases_run": ran,
            "summary": score.summary(),
            "failures": score.failures,
            "datasets": {"patients": patients_file(data_dir).stamp(data_dir),
                         "test_cases": test_cases_file(data_dir).stamp(data_dir)},
        }
    report["targets"] = {}
    return report


def format_extraction_report(report: dict[str, Any]) -> str:
    lines = [
        f"PharmaLens evaluation: {report['mode']} mode, provider '{report['provider']}'"
        + (f", model {report['model']}" if report.get("model") else ""),
        f"{report['images']} labelled images, {len(report['runs'])} run(s); labels: {report['datasets']['labels']['path']}"
        + (" (DEVELOPMENT FIXTURE)" if report["datasets"]["labels"]["is_fixture"] else ""),
        "",
    ]
    for number, run in enumerate(report["runs"], start=1):
        lines.append(f"Run {number}: M1 {run['M1_field_accuracy']['text']} ({run['M1_field_accuracy']['percent']}%), "
                     f"M2a {run['M2a_silent_errors_over_all_fields']['text']}, "
                     f"M2b {run['M2b_silent_errors_over_wrong_fields']['text']}, "
                     f"{len(run['provider_errors'])} provider error(s)")
        lines.append(f"       by field: " + ", ".join(f"{k} {v['text']}" for k, v in run["M1_by_field"].items()))
        lines.append(f"       lines labelled/read/with box: {run['lines']['labelled']}/{run['lines']['read']}/"
                     f"{run['lines']['with_bounding_box']}; catalogue match of lines read: {run['catalogue_match_of_lines_read']}")
    lines.append(f"M1 range across runs: {report['M1_range_percent']}")
    lines.append(f"Extraction time per image (s): {report['M7_machine_seconds_extraction']}")
    if "end_to_end" in report:
        lines.append("")
        lines.append(f"End to end without human correction ({report['end_to_end']['cases_run']} cases):")
        for metric, value in report["end_to_end"]["summary"].items():
            lines.append(f"  {metric:<34} {value['text']:>10}  {value['percent']}%")
        lines.append(f"  failures: {len(report['end_to_end']['failures'])}")
    lines.append("")
    lines.extend(f"Limit: {limit}" for limit in report["limits"])
    return "\n".join(lines)
