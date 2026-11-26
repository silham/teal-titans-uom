"""What the patient app relies on: token sign-in, phone registration and push on a consent request."""

from __future__ import annotations

import os

import pytest

from apihelp import running
from pharmalens.store.seed import demo_nic

pytestmark = [pytest.mark.db, pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")]

DEVICE = "0f8e6c2a-4b1d-4e7a-9c3b-2d5f6a7b8c9d"


async def app_client(s):
    tokens = (await s.anonymous.post("/api/auth/token", json={"identifier": "patient", "password": "patient-pw-123"})).json()
    return s.client(headers={"Authorization": f"Bearer {tokens['access_token']}"})


async def test_a_consent_request_is_pushed_to_the_patients_phone(settings):
    async with running(settings) as s:
        app = await app_client(s)
        device = await app.post("/api/me/devices", json={"device_id": DEVICE, "platform": "ios", "push_token": "tok-1"})
        assert device.status_code == 200 and device.json()["has_push"] is True
        assert [d["device_id"] for d in (await app.get("/api/me/devices")).json()] == [DEVICE]

        doctor = await s.login("doctor", "doctor-pw-123")
        asked = await doctor.post("/api/consent", json={"nic": demo_nic("pt_f005"), "purpose": "consult"})
        await s.app.state.notifier.drain()
        pushed = s.app.state.notifier.push_sender.outbox
        assert len(pushed) == 1 and pushed[0].tokens == ("tok-1",)
        assert pushed[0].data == {"type": "consent_request", "request_id": asked.json()["request_id"]}
        assert pushed[0].title.startswith("Demo Clinic") and demo_nic("pt_f005") not in str(pushed[0])

        # Signed out on that phone: no more pushes.
        assert (await app.delete(f"/api/me/devices/{DEVICE}")).status_code == 200
        await doctor.post("/api/consent", json={"nic": demo_nic("pt_f005"), "purpose": "consult"})
        await s.app.state.notifier.drain()
        assert len(pushed) == 1
        # An unregistered NIC pushes nothing, like it emails nothing.
        await doctor.post("/api/consent", json={"nic": "199912345678", "purpose": "consult"})
        await s.app.state.notifier.drain()
        assert len(pushed) == 1


async def test_a_device_id_cannot_be_taken_over_and_bad_ids_are_refused(settings):
    async with running(settings) as s:
        app = await app_client(s)
        assert (await app.post("/api/me/devices", json={"device_id": "short", "platform": "ios"})).status_code == 422
        assert (await app.post("/api/me/devices", json={"device_id": DEVICE, "platform": "ios"})).status_code == 200
        # Re-registering the same install updates it.
        again = await app.post("/api/me/devices", json={"device_id": DEVICE, "platform": "ios", "push_token": "tok-2"})
        assert again.status_code == 200 and again.json()["has_push"] is True
        assert (await s.staff.post("/api/me/devices", json={"device_id": DEVICE, "platform": "ios"})).status_code == 403


async def test_an_unverified_account_is_told_why_it_cannot_sign_in(settings):
    async with running(settings) as s:
        registered = await s.anonymous.post("/api/auth/register", json={
            "email": "new.patient@example.test", "password": "a-long-password", "display_name": "New Patient",
            "nic": "199512345678", "date_of_birth": "1995-04-02"})
        assert registered.status_code == 202
        refused = await s.anonymous.post("/api/auth/token", json={"identifier": "new.patient@example.test",
                                                                   "password": "a-long-password"})
        assert refused.status_code == 403 and refused.headers["x-error-code"] == "email_unverified"
        code = await s.code_for("new.patient@example.test")
        assert (await s.anonymous.post("/api/auth/verify-email", json={"email": "new.patient@example.test",
                                                                       "code": code})).json()["status"] == "verified"
        tokens = await s.anonymous.post("/api/auth/token", json={"identifier": "new.patient@example.test",
                                                                  "password": "a-long-password"})
        assert tokens.status_code == 200 and tokens.json()["account"]["kind"] == "patient"
        app = s.client(headers={"Authorization": f"Bearer {tokens.json()['access_token']}"})
        record = (await app.get("/api/me/profile")).json()["record"]
        assert record["allergies"] is None and record["active_medications"] is None  # "not known", not "none"


async def test_a_phone_that_signed_out_can_register_again_for_anyone(settings):
    async with running(settings) as s:
        app = await app_client(s)
        assert (await app.post("/api/me/devices", json={"device_id": DEVICE, "platform": "ios", "push_token": "t1"})).status_code == 200
        assert (await app.delete(f"/api/me/devices/{DEVICE}")).status_code == 200
        # The same patient signs in again on the same phone.
        again = await app.post("/api/me/devices", json={"device_id": DEVICE, "platform": "ios", "push_token": "t2"})
        assert again.status_code == 200 and [d["device_id"] for d in (await app.get("/api/me/devices")).json()] == [DEVICE]
        assert (await app.delete(f"/api/me/devices/{DEVICE}")).status_code == 200

        # Then someone else signs in on that phone.
        await s.anonymous.post("/api/auth/register", json={
            "email": "second@example.test", "password": "a-long-password", "display_name": "Second Patient",
            "nic": "199612345678", "date_of_birth": "1996-01-01"})
        code = await s.code_for("second@example.test")
        await s.anonymous.post("/api/auth/verify-email", json={"email": "second@example.test", "code": code})
        tokens = (await s.anonymous.post("/api/auth/token", json={"identifier": "second@example.test",
                                                                   "password": "a-long-password"})).json()
        second = s.client(headers={"Authorization": f"Bearer {tokens['access_token']}"})
        assert (await second.post("/api/me/devices", json={"device_id": DEVICE, "platform": "ios", "push_token": "t3"})).status_code == 200
        assert (await app.get("/api/me/devices")).json() == []
        # While the second patient is signed in there, the first cannot take the phone over.
        assert (await app.post("/api/me/devices", json={"device_id": DEVICE, "platform": "ios"})).status_code == 409
