"""Synthetic datasets: patients, test cases and prescription labels.

Teammates own the real files at data/patients.json, data/test_cases.json and
data/prescriptions/labels.json. Until those exist, clearly marked development
fixtures under data/fixtures/ are used instead. Every consumer records which
file (and hash) it read, so results can never be mistaken for the gold set.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .contracts.extraction import ExtractedField, ExtractedItem, ExtractionOutput
from .contracts.patient import PatientContext
from .contracts.testcase import TestCase

_LABEL_FIELDS = ("drug_name", "strength", "form", "dose", "frequency", "duration")


@dataclass(frozen=True)
class DatasetFile:
    path: Path
    is_fixture: bool
    sha256: str
    payload: Any

    def stamp(self, root: Path) -> dict[str, Any]:
        return {"path": str(self.path.relative_to(root)), "is_fixture": self.is_fixture, "sha256": self.sha256[:12]}


def _load(data_dir: Path, real: str, fixture: str) -> DatasetFile:
    real_path, fixture_path = data_dir / real, data_dir / fixture
    path = real_path if real_path.exists() else fixture_path
    raw = path.read_bytes()
    payload = json.loads(raw)
    is_fixture = path == fixture_path or (isinstance(payload, dict) and bool(payload.get("_synthetic_fixture")))
    return DatasetFile(path=path, is_fixture=is_fixture, sha256=hashlib.sha256(raw).hexdigest(), payload=payload)


def _records(payload: Any, key: str) -> list[dict[str, Any]]:
    return payload[key] if isinstance(payload, dict) else payload


def patients_file(data_dir: Path) -> DatasetFile:
    return _load(data_dir, "patients.json", "fixtures/patients.json")


def test_cases_file(data_dir: Path) -> DatasetFile:
    return _load(data_dir, "test_cases.json", "fixtures/test_cases.json")


def labels_file(data_dir: Path) -> DatasetFile:
    return _load(data_dir, "prescriptions/labels.json", "fixtures/prescriptions/labels.json")


test_cases_file.__test__ = False  # type: ignore[attr-defined]  # not a pytest test


def load_patients(data_dir: Path) -> dict[str, PatientContext]:
    records = _records(patients_file(data_dir).payload, "patients")
    return {p["patient_id"]: PatientContext.model_validate(p) for p in records}


def load_test_cases(data_dir: Path) -> list[TestCase]:
    return [TestCase.model_validate(c) for c in _records(test_cases_file(data_dir).payload, "test_cases")]


def load_labels(data_dir: Path) -> dict[str, dict[str, Any]]:
    records = _records(labels_file(data_dir).payload, "prescriptions")
    return {r["prescription_id"]: r for r in records}


def label_to_extraction(label: dict[str, Any]) -> ExtractionOutput:
    """Ground-truth extraction: every field exactly as labelled, nothing flagged."""
    items = []
    for raw in label["items"]:
        fields = {name: ExtractedField.typed(raw.get(name)) for name in _LABEL_FIELDS}
        items.append(
            ExtractedItem(
                line_no=raw["line_no"],
                as_needed=ExtractedField(value=bool(raw.get("as_needed", False))),
                timing=ExtractedField.typed(raw.get("timing")),
                quantity=ExtractedField.typed(raw.get("quantity")),
                **fields,
            )
        )
    return ExtractionOutput(
        prescription_id=label["prescription_id"],
        source_image=label.get("image"),
        prescriber=ExtractedField.typed(label.get("prescriber")),
        date=ExtractedField.typed(label.get("date")),
        items=items,
    )
