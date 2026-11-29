"""Start-up seed data: the drug catalogue mirror, synthetic patients and (with SEED_DEMO) the demo
organisations and accounts.

Demo set-up, all synthetic:
  - "Demo Pharmacy" with `staff` (counter staff) and `pharmacist` (owner, verified licence).
  - "Demo Clinic" with `doctor` (owner, verified licence).
  - `admin`, a platform administrator.
  - `patient`, a patient account linked to fixture patient pt_f005.
  - Every synthetic patient gets a made-up NIC, and the demo pharmacy holds standing consent to
    dispense for them, so the original demo works without a consent step.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from .. import access
from ..api.auth import hash_password
from ..config import Settings
from ..datasets import load_patients, patients_file
from ..kb.loader import KnowledgeBase
from ..security import FieldCipher, keyed_hash
from . import consent as consent_store
from . import identity, repo
from .db import Database

DEMO_PHARMACY = "org_demo_pharmacy"
DEMO_CLINIC = "org_demo_clinic"
DEMO_ORGANISATIONS = {DEMO_PHARMACY, DEMO_CLINIC}
DEMO_EMAIL_DOMAIN = "demo.pharmalens.test"
DEMO_PATIENT_ACCOUNT_FOR = "pt_f005"
STANDING_GRANT_HOURS = 24 * 365 * 5


def demo_nic(patient_id: str) -> str:
    """A made-up 12-digit NIC for a synthetic patient, stable across restarts."""
    digits = int(hashlib.sha256(patient_id.encode()).hexdigest(), 16) % 10**8
    return f"1990{digits:08d}"


def demo_nics(data_dir: Path) -> list[dict[str, str]]:
    return [{"patient_id": p.patient_id, "name": p.name or p.patient_id, "nic": demo_nic(p.patient_id)}
            for p in sorted(load_patients(data_dir).values(), key=lambda p: p.patient_id)]


async def seed(db: Database, kb: KnowledgeBase, settings: Settings) -> None:
    await repo.sync_drugs(db, kb)
    if not settings.seed_demo:
        return  # no synthetic patients, demo accounts or guessable demo NICs outside a demo
    is_fixture = patients_file(settings.data_dir).is_fixture
    cipher = FieldCipher(settings.data_encryption_key)
    patients = load_patients(settings.data_dir)
    for patient in patients.values():
        nic = demo_nic(patient.patient_id)
        nic_hash = keyed_hash(settings.nic_hash_key, "nic:" + nic)
        # Never overwrite a patient that already exists: their record may have been updated since.
        await repo.insert_patient_if_absent(db, patient, is_fixture, nic_hash=nic_hash,
                                            nic_encrypted=cipher.encrypt(nic))
        await repo.set_patient_nic(db, patient.patient_id, nic_hash, cipher.encrypt(nic))
    if settings.seed_demo:
        await seed_demo(db, settings, list(patients))


async def seed_demo(db: Database, settings: Settings, patient_ids: list[str]) -> None:
    empty = [who for who in ("staff", "pharmacist", "admin", "doctor", "patient")
             if not getattr(settings, f"demo_{who}_password")]
    if empty:  # in any environment: a demo account with no password on a public host is an open door
        raise RuntimeError("SEED_DEMO is on but DEMO_" + "_PASSWORD, DEMO_".join(w.upper() for w in empty)
                           + "_PASSWORD is empty. Set them, or set SEED_DEMO=false.")
    await identity.create_organisation(db, organisation_id=DEMO_PHARMACY, kind="pharmacy",
                                       name="Demo Pharmacy (synthetic)", licence_number="DEMO-PHARMACY-001",
                                       address="Synthetic demo data", phone=None, status="verified")
    await identity.create_organisation(db, organisation_id=DEMO_CLINIC, kind="clinic",
                                       name="Demo Clinic (synthetic)", licence_number="DEMO-CLINIC-001",
                                       address="Synthetic demo data", phone=None, status="verified")
    accounts = [
        ("staff", "Counter staff (demo)", "professional", settings.demo_staff_password),
        ("pharmacist", "Pharmacist (demo)", "professional", settings.demo_pharmacist_password),
        ("doctor", "Dr. Demo (synthetic)", "professional", settings.demo_doctor_password),
        ("admin", "Administrator (demo)", "admin", settings.demo_admin_password),
        ("patient", "Ruwan Jayasinghe (demo)", "patient", settings.demo_patient_password),
    ]
    for account_id, name, kind, password in accounts:
        await identity.upsert_demo_account(db, account_id=account_id, email=f"{account_id}@{DEMO_EMAIL_DOMAIN}",
                                           display_name=name, kind=kind, password_hash=hash_password(password))
    await identity.upsert_membership(db, "staff", DEMO_PHARMACY, ["staff"])
    await identity.upsert_membership(db, "pharmacist", DEMO_PHARMACY, ["owner", "pharmacist"])
    await identity.upsert_membership(db, "doctor", DEMO_CLINIC, ["owner", "doctor"])
    for licence_id, account_id, kind in (("lic_demo_pharmacist", "pharmacist", "pharmacist"),
                                         ("lic_demo_doctor", "doctor", "doctor")):
        await identity.create_licence(db, licence_id=licence_id, account_id=account_id, kind=kind,
                                      number=f"DEMO-{kind.upper()}-001", document_path=None, document_type=None,
                                      status="verified")
    if DEMO_PATIENT_ACCOUNT_FOR in patient_ids:
        await db.execute("UPDATE patients SET account_id = 'patient' WHERE patient_id = %s AND account_id IS NULL",
                         (DEMO_PATIENT_ACCOUNT_FOR,))
    for patient_id in patient_ids:
        await consent_store.create_grant(db, grant_id=f"cg_demo_{patient_id}", patient_id=patient_id,
                                         organisation_id=DEMO_PHARMACY, purpose="dispense",
                                         scope=list(access.DISPENSE_SCOPE), method="demo",
                                         hours=STANDING_GRANT_HOURS)
    # Standing demo grants made before conditions were screened lack "history"; widen only those, only for the demo.
    await db.execute("UPDATE consent_grants SET scope = %s WHERE method = 'demo' AND NOT ('history' = ANY(scope))",
                     (list(access.DISPENSE_SCOPE),))
    # Prescriptions created before organisations existed belonged to the one demo pharmacy.
    await db.execute("UPDATE prescriptions SET organisation_id = %s WHERE organisation_id IS NULL", (DEMO_PHARMACY,))
