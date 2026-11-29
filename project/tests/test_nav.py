"""The navigation counts: each kind of user sees only the numbers that are theirs."""

from __future__ import annotations

import os

import pytest

from apihelp import create_typed, running

pytestmark = [pytest.mark.db, pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")]


async def test_counts_are_scoped_to_the_caller(settings):
    async with running(settings) as s:
        assert (await s.anonymous.get("/api/nav/counts")).status_code == 401
        admin = await s.login("admin", "admin-pw-123")
        assert (await admin.get("/api/nav/counts")).json() == {"registrations": 0, "kb_decide": 0}
        patient_free = (await s.staff.get("/api/nav/counts")).json()
        assert patient_free == {"queue": 0}

        pid = await create_typed(s.staff, "pt_f005", [{"drug_name": "Glucophage", "strength": "500 mg", "dose": "1",
                                                       "frequency": "OD"}])
        status = (await s.wait_for(pid, "awaiting_confirmation", "awaiting_decision"))["prescription"]["status"]
        waiting_for = s.staff if status == "awaiting_confirmation" else s.pharmacist
        assert (await waiting_for.get("/api/nav/counts")).json() == {"queue": 1}

        doctor = await s.login("doctor", "doctor-pw-123")
        assert (await doctor.get("/api/nav/counts")).json() == {"kb_review": 0}


async def test_sign_in_page_learns_whether_there_are_demo_accounts(settings):
    async with running(settings) as s:
        assert (await s.anonymous.get("/api/auth/config")).json() == {"demo_accounts": True}
