"""The pharmacy scanner app: pairing, scanner-only tokens, capture sessions, the tray and patient codes."""

from __future__ import annotations

import json
import os

import httpx
import pytest

from apihelp import FIXTURE_IMAGES, Session, running

pytestmark = [pytest.mark.db, pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")]

SAMPLE = (FIXTURE_IMAGES / "rx_f001.png").read_bytes()
SCANNER_PUBLIC = ("/api/auth/pair", "/api/auth/refresh", "/api/auth/revoke")


async def pair(s: Session, web: httpx.AsyncClient) -> tuple[httpx.AsyncClient, dict]:
    """Pair a phone to the member signed in on `web`; returns the phone's client and its tokens."""
    started = await web.post("/api/scanning/pairings")
    assert started.status_code == 201, started.text
    paired = await s.anonymous.post("/api/auth/pair", json={"code": started.json()["qr"], "platform": "ios",
                                                            "label": "Counter iPhone"})
    assert paired.status_code == 200, paired.text
    tokens = paired.json()
    status = (await web.get(f"/api/scanning/pairings/{started.json()['pairing_id']}")).json()
    assert status["status"] == "paired" and status["device_label"] == "Counter iPhone"
    return s.client(headers={"Authorization": f"Bearer {tokens['access_token']}"}), tokens


async def new_patient(s: Session, email: str, nic: str) -> httpx.AsyncClient:
    await s.anonymous.post("/api/auth/register", json={"email": email, "password": "a-long-password",
                                                       "display_name": "Scan Patient", "nic": nic,
                                                       "date_of_birth": "1990-01-01"})
    await s.anonymous.post("/api/auth/verify-email", json={"email": email, "code": await s.code_for(email)})
    tokens = (await s.anonymous.post("/api/auth/token", json={"identifier": email, "password": "a-long-password"})).json()
    return s.client(headers={"Authorization": f"Bearer {tokens['access_token']}"})


async def test_a_scanner_token_opens_nothing_but_the_scanner_endpoints(settings):
    async with running(settings) as s:
        phone, _ = await pair(s, s.staff)
        assert (await phone.get("/api/scanner/me")).json()["organisation_name"].startswith("Demo Pharmacy")
        checked = 0
        for route_path, operations in s.app.openapi()["paths"].items():
            if route_path.startswith("/api/scanner/") or route_path in SCANNER_PUBLIC:
                continue
            path = route_path.replace("{", "").replace("}", "")  # any id: the point is who is asking
            for method in operations:
                kwargs = {"json": {}} if method in ("post", "patch", "put") else {}
                as_phone = await phone.request(method.upper(), path, **kwargs)
                as_nobody = await s.anonymous.request(method.upper(), path, **kwargs)
                assert as_phone.status_code == as_nobody.status_code, f"{method} {route_path}: {as_phone.status_code}"
                checked += 1
        assert checked > 60
        # And a signed-in member's session cannot use the scanner endpoints.
        assert (await s.staff.get("/api/scanner/me")).status_code in (401, 403)


async def test_pairing_codes_work_once_and_refresh_keeps_the_phone_a_scanner(settings):
    async with running(settings) as s:
        started = (await s.staff.post("/api/scanning/pairings")).json()
        first = await s.anonymous.post("/api/auth/pair", json={"code": started["code"], "platform": "android"})
        assert first.status_code == 200
        again = await s.anonymous.post("/api/auth/pair", json={"code": started["code"], "platform": "android"})
        assert again.status_code == 400
        refreshed = await s.anonymous.post("/api/auth/refresh", json={"refresh_token": first.json()["refresh_token"]})
        assert refreshed.status_code == 200
        phone = s.client(headers={"Authorization": f"Bearer {refreshed.json()['access_token']}"})
        assert (await phone.get("/api/scanner/me")).status_code == 200
        assert (await phone.get("/api/prescriptions")).status_code == 401  # still scanner-only after refresh

        # Unpaired from the web: the phone stops at its next request, and cannot refresh.
        devices = (await s.staff.get("/api/scanning/devices")).json()
        assert [d["platform"] for d in devices] == ["android"]
        assert (await s.staff.delete(f"/api/scanning/devices/{devices[0]['device_id']}")).status_code == 200
        assert (await phone.get("/api/scanner/me")).status_code == 401
        assert (await s.anonymous.post("/api/auth/refresh",
                                       json={"refresh_token": refreshed.json()["refresh_token"]})).status_code == 401


async def test_a_photo_fills_the_page_waiting_at_the_desk_and_starts_a_review(settings):
    async with running(settings) as s:
        assert (await s.staff.post("/api/scanning/sessions", json={"purpose": "prescription_image"})).status_code == 409
        phone, _ = await pair(s, s.staff)
        session = (await s.staff.post("/api/scanning/sessions", json={"purpose": "prescription_image"})).json()
        assert [w["session_id"] for w in (await phone.get("/api/scanner/sessions")).json()] == [session["session_id"]]

        sent = await phone.post("/api/scanner/scans/image", data={
            "session_id": session["session_id"], "quality": json.dumps({"sharpness": 410.2, "glare": 0.01})},
            files={"image": ("rx.png", SAMPLE, "image/png")})
        assert sent.status_code == 201 and sent.json()["delivered"] == "desk"
        status = (await s.staff.get(f"/api/scanning/sessions/{session['session_id']}")).json()
        assert status["status"] == "filled" and status["scan"]["quality"]["sharpness"] == 410.2
        scan_id = status["scan"]["scan_id"]
        assert (await s.staff.get(f"/api/scanning/scans/{scan_id}/image")).status_code == 200

        created = await s.staff.post("/api/prescriptions", data={"patient_id": "pt_f001", "scan_id": scan_id})
        assert created.status_code == 201, created.text
        detail = await s.wait_for(created.json()["prescription_id"], "awaiting_confirmation")
        assert detail["prescription"]["has_image"] and detail["items"][0]["extracted"]["drug_name"]["value"] == "Amoxil"
        again = await s.staff.post("/api/prescriptions", data={"patient_id": "pt_f001", "scan_id": scan_id})
        assert again.status_code == 404  # a scan is used once
        audit = (await s.staff.get(f"/api/prescriptions/{created.json()['prescription_id']}/audit")).json()
        assert audit[0]["after"]["from_scan"] == scan_id


async def test_scans_with_no_page_waiting_go_to_the_pharmacy_tray(settings):
    async with running(settings) as s:
        phone, _ = await pair(s, s.staff)
        # The pharmacist's page is waiting, but a staff member's phone cannot fill it.
        theirs = (await s.pharmacist.post("/api/scanning/sessions", json={"purpose": "prescription_image"}))
        assert theirs.status_code == 409  # the pharmacist has no phone of their own
        sent = await phone.post("/api/scanner/scans/image", files={"image": ("rx.png", SAMPLE, "image/png")})
        assert sent.json()["delivered"] == "tray"
        tray = (await s.pharmacist.get("/api/scanning/scans")).json()
        assert [t["kind"] for t in tray] == ["prescription_image"] and tray[0]["member_name"] == "Counter staff (demo)"
        # Anyone at the pharmacy can start a review from a tray photo.
        started = await s.pharmacist.post("/api/prescriptions", data={"patient_id": "pt_f001", "scan_id": tray[0]["scan_id"]})
        assert started.status_code == 201
        assert (await s.pharmacist.get("/api/scanning/scans")).json() == []
        await phone.post("/api/scanner/scans/image", files={"image": ("rx.png", SAMPLE, "image/png")})
        scan_id = (await s.pharmacist.get("/api/scanning/scans")).json()[0]["scan_id"]
        assert (await s.pharmacist.post(f"/api/scanning/scans/{scan_id}/discard")).status_code == 200
        assert (await s.pharmacist.get("/api/scanning/scans")).json() == []
        assert (await s.pharmacist.get(f"/api/scanning/scans/{scan_id}/image")).status_code == 404
        assert (await phone.post("/api/scanner/scans/image", files={"image": ("x.png", b"not an image", "image/png")})).status_code == 422


async def test_a_patient_code_asks_the_patient_and_reveals_nothing_to_the_phone(settings):
    async with running(settings) as s:
        patient = await new_patient(s, "qr.patient@example.test", "199711112222")
        phone, _ = await pair(s, s.staff)
        session = (await s.staff.post("/api/scanning/sessions", json={"purpose": "patient_code"})).json()

        old = (await patient.post("/api/me/consent/share-code")).json()
        code = (await patient.post("/api/me/consent/share-code")).json()  # a new code ends the old one
        assert code["qr"].startswith("pharmalens:consent:")
        assert (await phone.post("/api/scanner/scans/patient-code", json={"code": old["qr"]})).status_code == 400

        sent = await phone.post("/api/scanner/scans/patient-code",
                                json={"code": code["qr"], "session_id": session["session_id"]})
        assert sent.status_code == 201 and sent.json()["delivered"] == "desk"
        assert "Scan Patient" not in sent.text and "qr.patient" not in sent.text
        assert (await phone.post("/api/scanner/scans/patient-code", json={"code": code["qr"]})).status_code == 400

        status = (await s.staff.get(f"/api/scanning/sessions/{session['session_id']}")).json()
        request_id = status["scan"]["consent_request_id"]
        assert (await s.staff.get(f"/api/consent/{request_id}")).json()["status"] == "pending"
        pending = (await patient.get("/api/me/consent/requests")).json()
        assert [p["request_id"] for p in pending] == [request_id]
        assert pending[0]["organisation_name"].startswith("Demo Pharmacy")
        assert (await patient.post(f"/api/me/consent/requests/{request_id}/approve", json={})).status_code == 200
        approved = (await s.staff.get(f"/api/consent/{request_id}")).json()
        assert approved["status"] == "approved" and approved["patient"]["name"] == "Scan Patient"


async def test_removing_a_member_unpairs_their_phones(settings):
    async with running(settings) as s:
        phone, _ = await pair(s, s.staff)
        assert (await s.pharmacist.delete("/api/organisations/current/members/staff")).status_code == 200
        assert (await phone.get("/api/scanner/me")).status_code == 401


async def test_a_page_that_stopped_waiting_does_not_swallow_a_scan(settings):
    async with running(settings) as s:
        phone, _ = await pair(s, s.staff)
        session = (await s.staff.post("/api/scanning/sessions", json={"purpose": "prescription_image"})).json()
        # The page was closed: it stops checking in.
        await s.app.state.db.execute(
            "UPDATE capture_sessions SET last_seen_at = now() - interval '1 minute' WHERE session_id = %s",
            (session["session_id"],))
        assert (await phone.get("/api/scanner/sessions")).json() == []
        sent = await phone.post("/api/scanner/scans/image", data={"session_id": session["session_id"]},
                                files={"image": ("rx.png", SAMPLE, "image/png")})
        assert sent.json()["delivered"] == "tray"
        assert len((await s.staff.get("/api/scanning/scans")).json()) == 1


async def test_a_photo_sent_to_a_page_that_then_closed_returns_to_the_tray(settings):
    async with running(settings) as s:
        phone, _ = await pair(s, s.staff)
        session = (await s.staff.post("/api/scanning/sessions", json={"purpose": "prescription_image"})).json()
        sent = await phone.post("/api/scanner/scans/image", data={"session_id": session["session_id"]},
                                files={"image": ("rx.png", SAMPLE, "image/png")})
        assert sent.json()["delivered"] == "desk"
        # While the page holds the photo and keeps checking in, it is not in the tray.
        await s.staff.get(f"/api/scanning/sessions/{session['session_id']}")
        assert (await s.staff.get("/api/scanning/scans")).json() == []
        # The page was reloaded or closed without starting a review.
        await s.app.state.db.execute(
            "UPDATE capture_sessions SET last_seen_at = now() - interval '1 minute' WHERE session_id = %s",
            (session["session_id"],))
        tray = (await s.staff.get("/api/scanning/scans")).json()
        assert [t["scan_id"] for t in tray] == [sent.json()["scan_id"]] and tray[0]["returned"] is True


async def test_an_owner_manages_the_pharmacys_phones_and_suspension_stops_them(settings):
    async with running(settings) as s:
        phone, _ = await pair(s, s.staff)
        # The demo pharmacist is the owner: they see the staff member's phone too.
        phones = (await s.pharmacist.get("/api/scanning/devices")).json()
        assert [p["member_name"] for p in phones] == ["Counter staff (demo)"]
        assert (await phone.get("/api/scanner/me")).status_code == 200
        before = phones[0]["last_seen_at"]
        await phone.get("/api/scanner/sessions")
        assert (await s.pharmacist.get("/api/scanning/devices")).json()[0]["last_seen_at"] >= before
        # An owner who neither dispenses nor works the counter can still see and unpair the pharmacy's
        # phones, but cannot pair one for themselves.
        await s.app.state.db.execute(
            "UPDATE memberships SET roles = ARRAY['owner'] WHERE account_id = 'pharmacist' AND organisation_id = 'org_demo_pharmacy'")
        assert len((await s.pharmacist.get("/api/scanning/devices")).json()) == 1
        assert (await s.pharmacist.post("/api/scanning/pairings")).status_code == 403
        admin = await s.login("admin", "admin-pw-123")
        assert (await admin.post("/api/admin/organisations/org_demo_pharmacy/review",
                                 json={"action": "suspend", "reason": "Licence under review"})).status_code == 200
        assert (await phone.get("/api/scanner/me")).status_code == 403
