"""E-prescriptions (phase 4): writing and signing, the patient's one-time code, redeeming at a pharmacy, the
single fill, and the pharmacist's decision going back to the doctor."""

from __future__ import annotations

import os

import psycopg
import pytest

from apihelp import Session, confirm_as_read, running
from pharmalens.store import erx as erx_store
from test_consent import verified_pharmacy
from test_record import consulting_doctor, patient_app
from test_scanner import pair

pytestmark = [pytest.mark.db, pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")]

AMOXIL = {"drug_name": "Amoxil", "strength": "500 mg", "form": "capsule", "dose": "1", "frequency": "TDS",
          "duration": "5 days"}
PANADOL = {"drug_name": "Panadol", "strength": "500 mg", "dose": "2", "frequency": "TDS", "duration": "3 days"}
SCOPE = ["allergies", "active_medications", "history"]


async def signed(s: Session, lines: list[dict] | None = None, **extra):
    """The demo doctor, with consultation consent for pt_f005, signs an e-prescription for them."""
    doctor, app = await consulting_doctor(s, SCOPE)
    response = await doctor.post("/api/erx", json={"patient_id": "pt_f005", "items": lines or [PANADOL], **extra})
    assert response.status_code == 201, response.text
    return doctor, app, response.json()


async def code_for(app, erx_id: str) -> dict:
    response = await app.post(f"/api/me/prescriptions/{erx_id}/code")
    assert response.status_code == 200, response.text
    return response.json()


async def redeem(client, code: str):
    return await client.post("/api/erx/redeem", json={"code": code})


async def start_review(client, erx_id: str, **form) -> str:
    response = await client.post("/api/prescriptions", data={"e_prescription_id": erx_id, **form})
    assert response.status_code == 201, response.text
    return response.json()["prescription_id"]


async def test_a_doctor_screens_the_draft_and_must_answer_alerts_before_signing(settings):
    async with running(settings) as s:
        doctor, app = await consulting_doctor(s, SCOPE)
        draft = {"patient_id": "pt_f005", "items": [AMOXIL]}
        clean = (await doctor.post("/api/erx/check", json=draft)).json()
        assert clean["problems"] == [] and clean["needs_acknowledgement"] == []
        assert clean["screening"]["outcome"] == "no_alert"

        # The doctor records a penicillin allergy; the same draft now raises an alert to answer.
        added = await doctor.post("/api/records/pt_f005/entries",
                                  json={"kind": "allergy", "body": {"substance": "Penicillin", "reaction": "rash"}})
        assert added.status_code == 201, added.text
        checked = (await doctor.post("/api/erx/check", json=draft)).json()
        assert checked["screening"]["outcome"] == "alert" and len(checked["needs_acknowledgement"]) == 1
        refused = await doctor.post("/api/erx", json=draft)
        assert refused.status_code == 422 and "say why you still prescribe" in refused.text.lower()
        finding_id = checked["needs_acknowledgement"][0]
        issued = await doctor.post("/api/erx", json={**draft, "note": "Review in a week.", "acknowledgements": [
            {"finding_id": finding_id, "reason": "Tolerated amoxicillin last year under supervision."}]})
        assert issued.status_code == 201, issued.text
        erx = issued.json()
        assert erx["state"] == "issued" and erx["acknowledgements"][0]["finding_id"] == finding_id
        assert erx["items"][0]["catalogue_id"] and erx["licence_number"] == "DEMO-DOCTOR-001"
        detail = (await doctor.get(f"/api/erx/{erx['e_prescription_id']}")).json()
        assert detail["intact"] is True and detail["can"]["cancel"] is True

        # The patient sees it in the app, without what screening found.
        mine = (await app.get("/api/me/prescriptions")).json()
        assert [m["e_prescription_id"] for m in mine] == [erx["e_prescription_id"]]
        assert mine[0]["items"][0]["drug_name"] == "Amoxil" and "screening" not in mine[0]
        # Their email says a prescription was written, never what is on it.
        notice = [m for m in await s.outbox() if "wrote you a prescription" in m.subject][-1]
        assert "Amoxil" not in notice.body and "Penicillin" not in notice.body


async def test_lines_must_be_exact_before_they_can_be_signed(settings):
    async with running(settings) as s:
        doctor, _ = await consulting_doctor(s, SCOPE)
        loose = [{"drug_name": "Amoxl", "strength": "500 mg", "dose": "1", "frequency": "TDS"},
                 {"drug_name": "Panadol", "strength": "500 mg", "dose": "2"}]
        checked = (await doctor.post("/api/erx/check", json={"patient_id": "pt_f005", "items": loose})).json()
        reasons = {(p["line_no"], p["field"], p["reason"]) for p in checked["problems"]}
        assert (1, "drug_name", "lookalike_drug") in reasons or (1, "drug_name", "not_in_catalogue") in reasons
        assert (2, "frequency", "missing_required") in reasons
        refused = await doctor.post("/api/erx", json={"patient_id": "pt_f005", "items": loose})
        assert refused.status_code == 422 and refused.json()["detail"]["problems"]
        too_long = await doctor.post("/api/erx", json={"patient_id": "pt_f005", "items": [PANADOL], "valid_days": 365})
        assert too_long.status_code == 422


async def test_only_a_licensed_doctor_with_consultation_consent_can_write(settings):
    async with running(settings) as s:
        draft = {"patient_id": "pt_f005", "items": [PANADOL]}
        assert (await s.pharmacist.post("/api/erx/check", json=draft)).status_code == 403
        assert (await s.staff.post("/api/erx", json=draft)).status_code == 403
        doctor = await s.login("doctor", "doctor-pw-123")
        # No consultation consent: the same answer whether or not the patient exists.
        for patient_id in ("pt_f005", "pt_nobody"):
            response = await doctor.post("/api/erx/check", json={**draft, "patient_id": patient_id})
            assert response.status_code == 404 and "consultation consent" in response.text
        assert (await doctor.get("/api/erx")).json() == []
        # A pharmacy cannot see a clinic's e-prescriptions.
        _, _, erx = await signed(s)
        assert (await s.pharmacist.get(f"/api/erx/{erx['e_prescription_id']}")).status_code == 403
        assert (await s.pharmacist.get(f"/api/erx/redeemed/{erx['e_prescription_id']}")).status_code == 404


async def test_signed_content_cannot_change_and_a_changed_one_is_refused(settings):
    async with running(settings) as s:
        _, app, erx = await signed(s)
        db = s.app.state.db
        erx_id = erx["e_prescription_id"]
        with pytest.raises(psycopg.errors.RaiseException):
            await db.execute("""UPDATE e_prescriptions SET items = '[]'::jsonb WHERE e_prescription_id = %s""", (erx_id,))
        with pytest.raises(psycopg.errors.RaiseException):
            await db.execute("DELETE FROM e_prescriptions WHERE e_prescription_id = %s", (erx_id,))
        # Someone with database access gets round the guard: the seal no longer matches, so no pharmacy fills it.
        await db.execute("ALTER TABLE e_prescriptions DISABLE TRIGGER e_prescriptions_guard")
        await db.execute("""UPDATE e_prescriptions SET items = jsonb_set(items, '{0,dose}', '"4"')
                            WHERE e_prescription_id = %s""", (erx_id,))
        await db.execute("ALTER TABLE e_prescriptions ENABLE TRIGGER e_prescriptions_guard")
        code = await code_for(app, erx_id)
        refused = await redeem(s.staff, code["display"])
        assert refused.status_code == 409 and "integrity" in refused.text


async def test_a_pharmacy_redeems_the_code_once_fills_it_once_and_the_doctor_hears_back(settings):
    async with running(settings) as s:
        doctor, app, erx = await signed(s)
        erx_id = erx["e_prescription_id"]
        code = await code_for(app, erx_id)
        assert code["qr"] == f"pharmalens:erx:{code['code']}" and len(code["display"]) == 11

        redeemed = await redeem(s.staff, code["display"].lower())  # read out or typed: case and dash don't matter
        assert redeemed.status_code == 200, redeemed.text
        view = redeemed.json()["e_prescription"]
        assert view["patient_name"] == "Ruwan Jayasinghe" and view["doctor_name"].startswith("Dr.")
        assert "screening" not in view and "acknowledgements" not in view and "patient_id" not in view
        consent = redeemed.json()["consent_request"]
        assert consent["status"] == "approved"  # the demo pharmacy holds standing consent for pt_f005

        again = await redeem(s.staff, code["code"])
        wrong = await redeem(s.staff, "ABCDE-FGHJK")
        assert again.status_code == wrong.status_code == 400 and again.json() == wrong.json()

        pid = await start_review(s.staff, erx_id, consent_request_id=consent["request_id"])
        detail = await s.wait_for(pid, "awaiting_decision", "awaiting_confirmation")
        assert detail["e_prescription"]["e_prescription_id"] == erx_id
        assert [i["extracted"]["drug_name"]["value"] for i in detail["items"]] == ["Panadol"]
        if detail["prescription"]["status"] == "awaiting_confirmation":
            assert (await s.staff.post(f"/api/prescriptions/{pid}/confirmation",
                                       json=confirm_as_read(detail))).status_code == 200
            await s.wait_for(pid, "awaiting_decision")
        decided = await s.pharmacist.post(f"/api/prescriptions/{pid}/decision", json={"action": "approve"})
        assert decided.status_code == 200, decided.text

        detail = (await doctor.get(f"/api/erx/{erx_id}")).json()
        assert detail["state"] == "filled" and detail["filled_by_name"].startswith("Demo Pharmacy")
        assert [o["action"] for o in detail["outcomes"]] == ["approve"]
        assert (await doctor.get("/api/erx")).json()[0]["unseen_outcomes"] == 0  # the doctor has now seen it
        assert any("dispensed an e-prescription" in m.subject for m in await s.outbox())
        mine = (await app.get("/api/me/prescriptions")).json()[0]
        assert mine["state"] == "filled" and mine["filled_by_name"].startswith("Demo Pharmacy")
        assert (await app.post(f"/api/me/prescriptions/{erx_id}/code")).status_code == 409
        # The dispensed medicine is on the patient's record, as from any review with consent.
        record = (await app.get("/api/me/profile")).json()
        assert [i["name"] for d in record["dispensed"] for i in d["items"]] == ["Panadol"]


async def test_two_pharmacies_cannot_both_dispense_and_an_escalation_leaves_it_open(settings):
    async with running(settings) as s:
        doctor, app, erx = await signed(s)
        erx_id = erx["e_prescription_id"]
        _, other = await verified_pharmacy(s, "owner@galle.test")

        # The other pharmacy has no consent: it reviews without the record, using the name on the prescription.
        assert (await redeem(other, (await code_for(app, erx_id))["code"])).status_code == 200
        theirs = await start_review(other, erx_id)
        detail = await s.wait_for(theirs, "awaiting_confirmation", client=other)
        assert detail["prescription"]["patient_name"] == "Ruwan Jayasinghe" and detail["patient"]["access"] != "granted"
        changed = confirm_as_read(detail, allergies=[], active_medications=[])
        changed["items"][0]["dose"] = "4"
        refused = await other.post(f"/api/prescriptions/{theirs}/confirmation", json=changed)
        assert refused.status_code == 422 and "cannot be changed" in refused.text
        assert (await other.post(f"/api/prescriptions/{theirs}/confirmation",
                                 json=confirm_as_read(detail, allergies=[], active_medications=[]))).status_code == 200
        await s.wait_for(theirs, "awaiting_decision", client=other)

        # Meanwhile the demo pharmacy fills it.
        assert (await redeem(s.staff, (await code_for(app, erx_id))["code"])).status_code == 200
        ours = await start_review(s.staff, erx_id, patient_id="pt_f005")
        detail = await s.wait_for(ours, "awaiting_decision", "awaiting_confirmation")
        if detail["prescription"]["status"] == "awaiting_confirmation":
            await s.staff.post(f"/api/prescriptions/{ours}/confirmation", json=confirm_as_read(detail))
            await s.wait_for(ours, "awaiting_decision")
        assert (await s.pharmacist.post(f"/api/prescriptions/{ours}/decision", json={"action": "approve"})).status_code == 200

        late = await other.post(f"/api/prescriptions/{theirs}/decision", json={"action": "approve"})
        assert late.status_code == 409 and "filled" in late.text
        escalated = await other.post(f"/api/prescriptions/{theirs}/decision",
                                     json={"action": "escalate", "note": "Already dispensed elsewhere."})
        assert escalated.status_code == 200
        outcomes = (await doctor.get(f"/api/erx/{erx_id}")).json()["outcomes"]
        assert sorted(o["action"] for o in outcomes) == ["approve", "escalate"]
        assert all(set(f) <= {"type", "disposition", "severity", "resolution", "reason_code"}
                   for o in outcomes for f in o["findings"])


async def test_an_escalation_leaves_the_prescription_open_to_fill(settings):
    async with running(settings) as s:
        doctor, app, erx = await signed(s)
        erx_id = erx["e_prescription_id"]
        redeemed = (await redeem(s.staff, (await code_for(app, erx_id))["code"])).json()
        pid = await start_review(s.staff, erx_id, consent_request_id=redeemed["consent_request"]["request_id"])
        detail = await s.wait_for(pid, "awaiting_decision", "awaiting_confirmation")
        if detail["prescription"]["status"] == "awaiting_confirmation":
            await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=confirm_as_read(detail))
            await s.wait_for(pid, "awaiting_decision")
        assert (await s.pharmacist.post(f"/api/prescriptions/{pid}/decision",
                                        json={"action": "escalate", "note": "Dose query."})).status_code == 200
        detail = (await doctor.get(f"/api/erx/{erx_id}")).json()
        assert detail["state"] == "issued" and detail["outcomes"][0]["note"] == "Dose query."
        assert any("referred an e-prescription back" in m.subject for m in await s.outbox())
        assert (await app.post(f"/api/me/prescriptions/{erx_id}/code")).status_code == 200


async def test_filling_is_atomic_and_safe_to_repeat(settings):
    async with running(settings) as s:
        _, app, erx = await signed(s)
        erx_id = erx["e_prescription_id"]
        db = s.app.state.db
        await redeem(s.staff, (await code_for(app, erx_id))["code"])
        first = await start_review(s.staff, erx_id, patient_id="pt_f005")
        second = await start_review(s.staff, erx_id, patient_id="pt_f005")
        assert await erx_store.fill(db, erx_id, organisation_id="org_demo_pharmacy", prescription_id=first)
        assert await erx_store.fill(db, erx_id, organisation_id="org_demo_pharmacy", prescription_id=first)  # a re-run
        assert not await erx_store.fill(db, erx_id, organisation_id="org_demo_pharmacy", prescription_id=second)
        outcome = {"e_prescription_id": erx_id, "organisation_id": "org_demo_pharmacy", "pharmacist_id": "pharmacist",
                   "action": "approve", "note": None, "findings": []}
        assert await erx_store.record_outcome(db, prescription_id=first, **outcome)
        assert not await erx_store.record_outcome(db, prescription_id=first, **outcome)


async def test_wrong_codes_are_limited(settings):
    settings.erx_code_failures_per_member_hour = 3
    async with running(settings) as s:
        for _ in range(3):
            assert (await redeem(s.staff, "ABCDE-FGHJK")).status_code == 400
        assert (await redeem(s.staff, "ABCDE-FGHJK")).status_code == 429
        # Doctors and clinics cannot redeem at all.
        doctor = await s.login("doctor", "doctor-pw-123")
        assert (await redeem(doctor, "ABCDE-FGHJK")).status_code == 403


async def test_the_scanner_phone_scans_an_e_prescription_into_the_page_at_the_desk(settings):
    async with running(settings) as s:
        _, app, erx = await signed(s)
        erx_id = erx["e_prescription_id"]
        phone, _ = await pair(s, s.staff)
        session = (await s.staff.post("/api/scanning/sessions", json={"purpose": "e_prescription"})).json()
        sent = await phone.post("/api/scanner/scans/e-prescription",
                                json={"code": (await code_for(app, erx_id))["qr"], "session_id": session["session_id"]})
        assert sent.status_code == 201, sent.text
        assert sent.json()["delivered"] == "desk" and "Panadol" not in sent.text and "Ruwan" not in sent.text
        status = (await s.staff.get(f"/api/scanning/sessions/{session['session_id']}")).json()
        assert status["status"] == "filled" and status["scan"]["e_prescription_id"] == erx_id
        view = (await s.staff.get(f"/api/erx/redeemed/{erx_id}")).json()
        assert view["e_prescription"]["items"][0]["drug_name"] == "Panadol"
        await start_review(s.staff, erx_id, patient_id="pt_f005")
        # With no page waiting, it goes to the tray with its e-prescription.
        sent = await phone.post("/api/scanner/scans/e-prescription", json={"code": (await code_for(app, erx_id))["code"]})
        assert sent.json()["delivered"] == "tray"
        tray = (await s.staff.get("/api/scanning/scans")).json()
        assert [(t["kind"], t["e_prescription_id"]) for t in tray] == [("e_prescription", erx_id)]


async def test_the_doctor_can_cancel_before_it_is_filled(settings):
    async with running(settings) as s:
        doctor, app, erx = await signed(s)
        erx_id = erx["e_prescription_id"]
        code = await code_for(app, erx_id)
        assert (await doctor.post(f"/api/erx/{erx_id}/cancel", json={"reason": "short"})).status_code == 422
        assert (await doctor.post(f"/api/erx/{erx_id}/cancel",
                                  json={"reason": "Wrong strength; replaced."})).status_code == 200
        mine = (await app.get("/api/me/prescriptions")).json()[0]
        assert mine["state"] == "cancelled" and mine["cancel_reason"] == "Wrong strength; replaced."
        assert (await app.post(f"/api/me/prescriptions/{erx_id}/code")).status_code == 409
        assert (await redeem(s.staff, code["code"])).status_code == 409
        assert (await doctor.post(f"/api/erx/{erx_id}/cancel",
                                  json={"reason": "Wrong strength; replaced."})).status_code == 409


async def test_a_review_that_loses_the_race_inside_the_graph_records_nothing(settings):
    """The API checks before resuming; this is the gap after that check. The losing run fails without a
    dispensing record, a record entry or an outcome for the doctor."""
    async with running(settings) as s:
        _, app, erx = await signed(s)
        erx_id = erx["e_prescription_id"]
        db = s.app.state.db
        await redeem(s.staff, (await code_for(app, erx_id))["code"])
        reviews = [await start_review(s.staff, erx_id, patient_id="pt_f005") for _ in range(2)]
        for pid in reviews:
            detail = await s.wait_for(pid, "awaiting_decision", "awaiting_confirmation")
            if detail["prescription"]["status"] == "awaiting_confirmation":
                await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=confirm_as_read(detail))
                await s.wait_for(pid, "awaiting_decision")
        winner, loser = reviews
        assert (await s.pharmacist.post(f"/api/prescriptions/{winner}/decision", json={"action": "approve"})).status_code == 200
        actor = {"id": "pharmacist", "role": "pharmacist", "organisation_id": "org_demo_pharmacy"}
        assert await s.app.state.runner.claim(loser)
        s.app.state.runner.resume(loser, {"action": "approve", "overrides": [], "note": None, "_actor": actor})
        await s.app.state.runner.wait(loser)
        row = await db.fetch_one("SELECT status, error FROM prescriptions WHERE prescription_id = %s", (loser,))
        assert row["status"] == "failed" and "filled by another review" in row["error"]
        assert await db.fetch_one("SELECT 1 FROM dispense_records WHERE prescription_id = %s", (loser,)) is None
        assert await db.fetch_one("SELECT 1 FROM profile_entries WHERE prescription_id = %s", (loser,)) is None
        assert await db.fetch_one("SELECT 1 FROM e_prescription_outcomes WHERE prescription_id = %s", (loser,)) is None
        assert (await erx_store.get(db, erx_id))["filled_prescription_id"] == winner


async def test_the_patient_sees_who_opened_their_prescription_and_the_pharmacy_never_sees_their_id(settings):
    async with running(settings) as s:
        _, app, erx = await signed(s)
        await redeem(s.staff, (await code_for(app, erx["e_prescription_id"]))["code"])
        log = (await app.get("/api/me/access-log")).json()
        actions = [entry["action"] for entry in log]
        assert "erx.redeemed" in actions and "erx.issued" in actions
        redeemed = next(entry for entry in log if entry["action"] == "erx.redeemed")
        assert redeemed["organisation_name"].startswith("Demo Pharmacy")
        pharmacy_audit = (await s.pharmacist.get("/api/audit")).json()
        assert [r["patient_id"] for r in pharmacy_audit if r["action"].startswith("erx.")] == [None]
