"""Start-up seed data: demo users, the drug catalogue mirror and synthetic patients."""

from __future__ import annotations

from ..api.auth import hash_password
from ..config import Settings
from ..datasets import load_patients, patients_file
from ..kb.loader import KnowledgeBase
from . import repo
from .db import Database

DEMO_USERS = (
    ("staff", "Counter staff (demo)", "staff"),
    ("pharmacist", "Pharmacist (demo)", "pharmacist"),
)


async def seed(db: Database, kb: KnowledgeBase, settings: Settings) -> None:
    passwords = {"staff": settings.demo_staff_password, "pharmacist": settings.demo_pharmacist_password}
    for username, display_name, role in DEMO_USERS:
        await repo.upsert_user(db, username, display_name, role, hash_password(passwords[username]))
    await repo.sync_drugs(db, kb)
    is_fixture = patients_file(settings.data_dir).is_fixture
    for patient in load_patients(settings.data_dir).values():
        # Never overwrite a patient that already exists: staff may have updated their record.
        await repo.insert_patient_if_absent(db, patient, is_fixture)
