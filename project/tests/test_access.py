"""Static and unit checks for the patient-record gate and identifiers (no database needed)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from pharmalens import security

PACKAGE = Path(__file__).resolve().parents[1] / "pharmalens"


def test_only_the_access_module_reads_patient_records_unchecked():
    offenders = []
    for path in PACKAGE.rglob("*.py"):
        relative = path.relative_to(PACKAGE).as_posix()
        if relative in ("access.py", "store/repo.py"):
            continue
        text = path.read_text(encoding="utf-8")
        if "load_patient_record_unchecked" in text or re.search(r"\bget_patient\(", text):
            offenders.append(relative)
    assert offenders == [], f"patient records read outside pharmalens.access: {offenders}"


def test_patient_tables_are_queried_only_in_the_store_and_access_layers():
    offenders = []
    for path in PACKAGE.rglob("*.py"):
        relative = path.relative_to(PACKAGE).as_posix()
        if relative.startswith("store/") or relative == "access.py":
            continue
        text = path.read_text(encoding="utf-8")
        if re.search(r"(FROM|INTO|UPDATE|JOIN)\s+(allergies|active_medications|profile_entries|dispense_records)\b",
                     text, re.IGNORECASE):
            offenders.append(relative)
    assert offenders == [], offenders


def test_only_the_access_module_uses_the_record_entry_store():
    offenders = []
    for path in PACKAGE.rglob("*.py"):
        relative = path.relative_to(PACKAGE).as_posix()
        if relative.startswith("store/") or relative == "access.py":
            continue
        text = path.read_text(encoding="utf-8")
        if re.search(r"from\s+\.+store\s+import\s+[^\n]*\brecord\b|store\.record\b|from\s+\.+store\.record\b", text):
            offenders.append(relative)
    assert offenders == [], f"record entries used outside pharmalens.access: {offenders}"


@pytest.mark.parametrize("raw, expected", [
    ("199012345678", "199012345678"),
    ("1990 1234 5678", "199012345678"),
    ("853400937V", "198534000937"),
    ("853400937v", "198534000937"),
    ("853400937X", "198534000937"),
])
def test_nic_numbers_are_normalised_to_twelve_digits(raw, expected):
    assert security.normalise_nic(raw) == expected


@pytest.mark.parametrize("raw", ["", "12345", "85340093V", "8534009377", "19901234567A", "abcdefghijkl"])
def test_invalid_nic_numbers_are_rejected(raw):
    with pytest.raises(security.InvalidNic):
        security.normalise_nic(raw)


def test_old_and_new_forms_of_one_nic_hash_the_same():
    assert security.nic_hash("k", "853400937V") == security.nic_hash("k", "198534000937")
    assert security.nic_hash("k", "853400937V") != security.nic_hash("other-key", "853400937V")


def test_codes_are_bound_to_their_challenge():
    stored = security.code_hash("secret", "otp_a", "123456")
    assert security.codes_match("secret", "otp_a", "123456", stored)
    assert not security.codes_match("secret", "otp_b", "123456", stored)
    assert not security.codes_match("secret", "otp_a", "123457", stored)


def test_field_cipher_round_trips_and_rejects_tampering():
    cipher = security.FieldCipher("ZGV2LW9ubHktZGF0YS1rZXktY2hhbmdlLW1lLTMyYiE=")
    token = cipher.encrypt("199012345678")
    assert token != "199012345678" and cipher.decrypt(token) == "199012345678"
    assert cipher.decrypt(token[:-4] + "AAAA") is None
    assert security.mask_nic("199012345678") == "••••••••5678"
