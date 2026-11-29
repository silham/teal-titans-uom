from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

PROJECT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("PHARMALENS_DATA_DIR", PROJECT_DIR.parent / "data"))
sys.path.insert(0, str(PROJECT_DIR))

from pharmalens.contracts import (  # noqa: E402
    ActiveMedication,
    Allergy,
    Condition,
    ExtractedField,
    ExtractedItem,
    ExtractionOutput,
    PatientContext,
)
from pharmalens.kb import load_kb  # noqa: E402
from pharmalens.pipeline import run_screening  # noqa: E402


@pytest.fixture(scope="session")
def data_dir() -> Path:
    return DATA_DIR


@pytest.fixture(scope="session")
def kb(data_dir):
    return load_kb(data_dir)


def make_rx(*lines) -> ExtractionOutput:
    """Each line is (name, strength, dose, frequency); trailing values may be omitted."""
    items = []
    for number, line in enumerate(lines, start=1):
        if isinstance(line, str):
            line = (line,)
        name, strength, dose, frequency = (*line, None, None, None)[:4]
        items.append(
            ExtractedItem(
                line_no=number,
                drug_name=ExtractedField.typed(name),
                strength=ExtractedField.typed(strength),
                dose=ExtractedField.typed(dose),
                frequency=ExtractedField.typed(frequency),
            )
        )
    return ExtractionOutput(prescription_id="rx_test", items=items)


_UNSET = object()


def make_patient(allergies=_UNSET, active=_UNSET, conditions=_UNSET, age=40) -> PatientContext:
    """Defaults to "none recorded" and an adult. Pass None for "not known"."""

    def allergy_list(values):
        return None if values is None else [Allergy(substance=v) for v in values]

    def active_list(values):
        if values is None:
            return None
        out = []
        for value in values:
            if isinstance(value, str):
                value = (value,)
            name, strength, dose, frequency = (*value, None, None, None)[:4]
            out.append(ActiveMedication(name=name, strength=strength, dose=dose, frequency=frequency))
        return out

    def condition_list(values):
        return None if values is None else [Condition(name=v) for v in values]

    return PatientContext(
        patient_id="pt_test",
        age=age,
        allergies=allergy_list([] if allergies is _UNSET else allergies),
        active_medications=active_list([] if active is _UNSET else active),
        conditions=condition_list([] if conditions is _UNSET else conditions),
    )


@pytest.fixture
def screen_rx(kb):
    def _screen(rx_lines, allergies=_UNSET, active=_UNSET, conditions=_UNSET, age=40):
        return run_screening(make_rx(*rx_lines), make_patient(allergies, active, conditions, age), kb).screening

    return _screen


def brand_of(kb, label: str) -> str:
    """A brand name for a rule side such as 'Warfarin' or 'Sulfamethoxazole + Trimethoprim'."""
    drugs = [d for d in kb.drugs.values() if d.active_ingredients == label]
    assert drugs, f"no catalogue product for {label!r}"
    return drugs[0].brand_names[0]


# --- database-backed API tests (skipped unless DATABASE_URL is set) ------------------

@pytest.fixture
def test_database_url() -> str:
    """A fresh database for every test: approving a prescription now writes to the patient's record, so a
    shared database would make one test's dispensing change another test's findings."""
    import psycopg

    base = os.environ.get("DATABASE_URL", "")
    if not base:
        pytest.skip("DATABASE_URL not set")
    root, _, _name = base.rpartition("/")
    try:
        with psycopg.connect(base, autocommit=True, connect_timeout=5) as conn:
            conn.execute("DROP DATABASE IF EXISTS pharmalens_test WITH (FORCE)")
            conn.execute("CREATE DATABASE pharmalens_test")
    except psycopg.OperationalError as exc:
        pytest.skip(f"Postgres not reachable: {exc}")
    return f"{root}/pharmalens_test"


@pytest.fixture
def settings(test_database_url, tmp_path):
    from pharmalens.config import Settings

    return Settings(
        database_url=test_database_url,
        pharmalens_data_dir=DATA_DIR,
        pharmalens_upload_dir=tmp_path / "uploads",
        extractor_provider="mock",
        demo_staff_password="staff-pw",
        demo_pharmacist_password="pharm-pw",
        demo_admin_password="admin-pw-123",
        demo_doctor_password="doctor-pw-123",
        demo_patient_password="patient-pw-123",
        session_secret="test-secret-test-secret-test-secret",
        email_provider="console",
        consent_code_failures_per_nic_day=50,
        monitor_interval_minutes=0,  # tests run the checks themselves
        kb_job_interval_minutes=0,
        kb_evidence_fetch=False,  # no outbound calls from tests
        kb_verifier_provider="mock",
    )
