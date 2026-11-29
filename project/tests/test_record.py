"""The patient record as entries with their source, and dispensing records (phase 2)."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from apihelp import DEMO_DOMAIN, Session, confirm_as_read, create_typed, running
from pharmalens.store.db import Database, migration_files
from pharmalens.store.seed import demo_nic

pytestmark = [pytest.mark.db, pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")]

PANADOL = {"drug_name": "Panadol", "strength": "500 mg", "dose": "2", "frequency": "TDS", "duration": "3 days"}


async def patient_app(s: Session):
    tokens = (await s.anonymous.post("/api/auth/token", json={"identifier": "patient",
                                                              "password": "patient-pw-123"})).json()
    return s.client(headers={"Authorization": f"Bearer {tokens['access_token']}"})


async def approved_typed(s: Session, patient_id: str | None, lines: list[dict], **form) -> str:
    pid = await create_typed(s.pharmacist, patient_id, lines, **form)
    detail = await s.wait_for(pid, "awaiting_decision", "awaiting_confirmation", client=s.pharmacist)
    if detail["prescription"]["status"] == "awaiting_confirmation":
        assert (await s.pharmacist.post(f"/api/prescriptions/{pid}/confirmation",
                                        json=confirm_as_read(detail))).status_code == 200
        await s.wait_for(pid, "awaiting_decision", client=s.pharmacist)
    response = await s.pharmacist.post(f"/api/prescriptions/{pid}/decision", json={"action": "approve"})
    assert response.status_code == 200, response.text
    return pid


async def consulting_doctor(s: Session, scope: list[str]):
    """The demo doctor with consultation consent for pt_f005, approved in the patient's app."""
    doctor = await s.login("doctor", "doctor-pw-123")
    asked = await doctor.post("/api/consent", json={"nic": demo_nic("pt_f005"), "purpose": "consult",
                                                    "scope": scope, "duration_hours": 72})
    assert asked.status_code == 201, asked.text
    app = await patient_app(s)
    approved = await app.post(f"/api/me/consent/requests/{asked.json()['request_id']}/approve", json={})
    assert approved.status_code == 200, approved.text
    return doctor, app


async def test_entries_cannot_be_deleted_or_rewritten(settings):
    async with running(settings) as s:
        db = s.app.state.db
        entry = await db.fetch_one("SELECT entry_id FROM profile_entries WHERE patient_id = 'pt_f001' AND kind = 'allergy'")
        with pytest.raises(psycopg.errors.RaiseException):
            await db.execute("DELETE FROM profile_entries WHERE entry_id = %s", (entry["entry_id"],))
        with pytest.raises(psycopg.errors.RaiseException):
            await db.execute("""UPDATE profile_entries SET body = '{"substance": "Nothing"}' WHERE entry_id = %s""",
                             (entry["entry_id"],))
        await db.execute("UPDATE profile_entries SET status = 'ended', end_reason = 'test' WHERE entry_id = %s",
                         (entry["entry_id"],))
        with pytest.raises(psycopg.errors.RaiseException):  # an ended entry stays ended
            await db.execute("UPDATE profile_entries SET status = 'active' WHERE entry_id = %s", (entry["entry_id"],))
        await approved_typed(s, "pt_f005", [PANADOL])
        with pytest.raises(psycopg.errors.RaiseException):
            await db.execute("DELETE FROM dispense_records")
        with pytest.raises(psycopg.errors.RaiseException):
            await db.execute("UPDATE dispense_records SET added_to_record = false")


async def test_a_counter_report_cannot_hide_an_allergy_the_record_lists(settings):
    async with running(settings) as s:
        # pt_f001 is allergic to penicillin. At the counter nobody mentions it.
        pid = await create_typed(s.staff, "pt_f001", [{"drug_name": "Zentrolex", "strength": "10 mg"}])
        detail = await s.wait_for(pid, "awaiting_confirmation")
        payload = confirm_as_read(detail, allergies=[], active_medications=[])
        payload["items"][0].update(drug_name="Amoxil", strength="500 mg")
        assert (await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=payload)).status_code == 200
        detail = await s.wait_for(pid, "awaiting_decision")
        assert [f["rule_refs"] for f in detail["findings"]] == [["penicillin"]]
        assert [a["substance"] for a in detail["patient"]["allergies"]] == ["Penicillin"]
        reported = next(e for e in (await s.staff.get(f"/api/prescriptions/{pid}/audit")).json()
                        if e["action"] == "patient.allergies_reported")
        assert reported["after"]["not_mentioned"] == 1 and "kept for this review" in reported["note"]
        rows = await s.app.state.db.fetch_all(
            "SELECT kind, status FROM profile_entries WHERE patient_id = 'pt_f001' "
            "AND kind IN ('allergy', 'no_known_allergies')")
        assert rows == [{"kind": "allergy", "status": "active"}]  # nothing removed, no "none" statement added


async def test_dispensing_is_recorded_and_becomes_a_current_medicine(settings):
    async with running(settings) as s:
        panadol = {**PANADOL, "dose": "1"}  # two courses together stay within the daily maximum
        first = await approved_typed(s, "pt_f005", [panadol])
        detail = (await s.pharmacist.get(f"/api/prescriptions/{first}")).json()
        assert detail["dispense"]["added_to_record"] is True
        assert detail["dispense"]["items"][0]["catalogue_id"] and detail["dispense"]["items"][0]["duration_days"] == 3
        app = await patient_app(s)
        profile = (await app.get("/api/me/profile")).json()
        assert [m["name"] for m in profile["record"]["active_medications"]] == ["Panadol"]
        dispensed = next(e for e in profile["entries"] if e["kind"] == "medication")
        assert (dispensed["source"], dispensed["origin"]) == ("pharmacy", "dispensed")
        until = datetime.fromisoformat(dispensed["valid_until"])
        assert timedelta(days=2) < until - datetime.now(timezone.utc) <= timedelta(days=3)
        assert profile["dispensed"][0]["organisation_name"].startswith("Demo Pharmacy")
        message = (await s.outbox())[-1]
        assert message.to == f"patient@{DEMO_DOMAIN}" and "1 current medicine" in message.body

        # The next prescription for the same product is checked against it, then replaces it.
        second = await create_typed(s.pharmacist, "pt_f005", [panadol])
        detail = await s.wait_for(second, "awaiting_decision", client=s.pharmacist)
        assert [f["rule_refs"] for f in detail["findings"]] == [["DUP901"]]
        assert (await s.pharmacist.post(f"/api/prescriptions/{second}/decision",
                                        json={"action": "approve"})).status_code == 200
        rows = await s.app.state.db.fetch_all(
            """SELECT prescription_id, status, superseded_by IS NOT NULL AS superseded FROM profile_entries
               WHERE patient_id = 'pt_f005' AND origin = 'dispensed' ORDER BY created_at""")
        assert [(r["prescription_id"], r["status"], r["superseded"]) for r in rows] == \
            [(first, "ended", True), (second, "active", False)]


async def test_a_course_that_has_ended_is_no_longer_current(settings):
    async with running(settings) as s:
        await approved_typed(s, "pt_f005", [PANADOL])
        await s.app.state.db.execute("ALTER TABLE profile_entries DISABLE TRIGGER profile_entries_guard")
        await s.app.state.db.execute(
            "UPDATE profile_entries SET valid_until = now() - interval '1 minute' WHERE origin = 'dispensed'")
        await s.app.state.db.execute("ALTER TABLE profile_entries ENABLE TRIGGER profile_entries_guard")
        again = await create_typed(s.pharmacist, "pt_f005", [PANADOL])
        detail = await s.wait_for(again, "awaiting_decision", client=s.pharmacist)
        assert detail["findings"] == []


async def test_without_consent_only_the_pharmacy_keeps_a_dispensing_record(settings):
    async with running(settings) as s:
        unidentified = await approved_typed(s, None, [PANADOL], patient_label="Walk-in 14")
        detail = (await s.pharmacist.get(f"/api/prescriptions/{unidentified}")).json()
        assert detail["dispense"]["added_to_record"] is False

        # The patient stops the pharmacy's consent before the pharmacist decides.
        pid = await create_typed(s.pharmacist, "pt_f005", [PANADOL])
        await s.wait_for(pid, "awaiting_decision", client=s.pharmacist)
        app = await patient_app(s)
        grant = next(g for g in (await app.get("/api/me/consent/grants")).json()
                     if g["organisation_name"].startswith("Demo Pharmacy"))
        assert (await app.post(f"/api/me/consent/grants/{grant['grant_id']}/revoke")).status_code == 200
        assert (await s.pharmacist.post(f"/api/prescriptions/{pid}/decision", json={"action": "approve"})).status_code == 200
        detail = (await s.pharmacist.get(f"/api/prescriptions/{pid}")).json()
        assert detail["dispense"]["added_to_record"] is False
        assert (await app.get("/api/me/profile")).json()["record"]["active_medications"] == []
        recorded = next(e for e in (await s.pharmacist.get(f"/api/prescriptions/{pid}/audit")).json()
                        if e["action"] == "dispense.recorded")
        assert "Not added to the patient's record" in recorded["note"]


async def test_an_escalated_prescription_is_not_dispensed(settings):
    async with running(settings) as s:
        pid = await create_typed(s.pharmacist, "pt_f005", [PANADOL])
        await s.wait_for(pid, "awaiting_decision", client=s.pharmacist)
        assert (await s.pharmacist.post(f"/api/prescriptions/{pid}/decision",
                                        json={"action": "escalate", "note": "Check with the prescriber."})).status_code == 200
        assert (await s.pharmacist.get(f"/api/prescriptions/{pid}")).json()["dispense"] is None


async def test_the_patient_keeps_their_own_record(settings):
    async with running(settings) as s:
        app = await patient_app(s)
        # "No known allergies" (imported) gives way to an allergy the patient adds.
        added = await app.post("/api/me/entries", json={"kind": "allergy", "body": {"substance": "Latex", "reaction": "rash"}})
        assert added.status_code == 201
        assert (await app.post("/api/me/entries", json={"kind": "no_known_allergies"})).status_code == 409
        assert (await app.post("/api/me/entries", json={"kind": "allergy", "body": {"substance": " latex "}})).status_code == 409
        assert (await app.post("/api/me/entries", json={"kind": "allergy", "body": {}})).status_code == 422
        assert (await app.patch("/api/me/profile", json={"weight_kg": 71.5})).status_code == 200
        assert (await app.patch("/api/me/profile", json={"weight_kg": 70})).status_code == 200
        record = (await app.get("/api/me/profile")).json()["record"]
        assert record["weight_kg"] == 70 and [a["substance"] for a in record["allergies"]] == ["Latex"]

        # An allergy someone else added can be disputed, not removed; it still counts.
        await approved_typed(s, "pt_f005", [PANADOL])
        pid = await create_typed(s.staff, "pt_f005", [{"drug_name": "Zentrolex", "strength": "10 mg"}])
        detail = await s.wait_for(pid, "awaiting_confirmation")
        await s.staff.post(f"/api/prescriptions/{pid}/confirmation",
                           json=confirm_as_read(detail, allergies=[{"substance": "Aspirin"}]))
        await s.wait_for(pid, "awaiting_decision")
        entries = (await app.get("/api/me/profile")).json()["entries"]
        aspirin = next(e for e in entries if e["body"].get("substance") == "Aspirin")
        panadol = next(e for e in entries if e["origin"] == "dispensed")
        assert (await app.post(f"/api/me/entries/{aspirin['entry_id']}/end", json={})).status_code == 403
        assert (await app.post(f"/api/me/entries/{aspirin['entry_id']}/end",
                               json={"entered_in_error": True})).status_code == 403
        assert (await app.post(f"/api/me/entries/{aspirin['entry_id']}/dispute",
                               json={"note": "I have never reacted to aspirin."})).status_code == 200
        # A medicine the patient no longer takes they can end, whoever added it.
        assert (await app.post(f"/api/me/entries/{panadol['entry_id']}/end",
                               json={"reason": "Finished the course."})).status_code == 200
        latex = next(e for e in entries if e["body"].get("substance") == "Latex")
        assert (await app.post(f"/api/me/entries/{latex['entry_id']}/end",
                               json={"entered_in_error": True})).status_code == 200
        profile = (await app.get("/api/me/profile")).json()
        assert [a["substance"] for a in profile["record"]["allergies"]] == ["Aspirin"]
        assert profile["record"]["active_medications"] == []  # the imported "none" shows again
        assert next(e for e in profile["entries"] if e["entry_id"] == aspirin["entry_id"])["dispute_note"]
        assert next(e for e in profile["entries"] if e["entry_id"] == latex["entry_id"])["status"] == "entered_in_error"
        # The pharmacy sees the dispute, not who raised it beyond "the patient".
        view = (await s.staff.get("/api/records/pt_f005")).json()
        shown = next(e for e in view["entries"] if e["entry_id"] == aspirin["entry_id"])
        assert shown["disputed"] and shown["own_organisation"] and "author_name" not in shown
        log = [e["action"] for e in (await app.get("/api/me/access-log")).json()]
        assert "record.entry_added" in log and "dispense.recorded" in log


async def test_a_doctor_reads_and_corrects_the_record_under_consent(settings):
    async with running(settings) as s:
        # A pharmacy adds an allergy at the counter.
        pid = await create_typed(s.staff, "pt_f005", [{"drug_name": "Zentrolex", "strength": "10 mg"}])
        detail = await s.wait_for(pid, "awaiting_confirmation")
        await s.staff.post(f"/api/prescriptions/{pid}/confirmation",
                           json=confirm_as_read(detail, allergies=[{"substance": "Sulfa"}]))
        await s.wait_for(pid, "awaiting_decision")

        doctor = await s.login("doctor", "doctor-pw-123")
        assert (await doctor.get("/api/records/pt_f005")).status_code == 404
        refused = await s.app.state.db.fetch_one(
            "SELECT * FROM audit_log WHERE action = 'patient.read_refused' AND actor_id = 'doctor'")
        assert refused is not None
        doctor, app = await consulting_doctor(s, ["allergies", "active_medications", "history"])
        assert [p["patient_id"] for p in (await doctor.get("/api/records")).json()] == ["pt_f005"]
        view = (await doctor.get("/api/records/pt_f005")).json()
        sulfa = next(e for e in view["entries"] if e["kind"] == "allergy")
        # Another organisation's entry shows its kind of source, never which pharmacy added it.
        assert (sulfa["source"], sulfa["own_organisation"]) == ("pharmacy", False)
        assert "organisation_name" not in sulfa and "Demo Pharmacy" not in str(view)
        assert view["patient"]["weight_kg"] is None and "vital" not in view["can"]["add"]  # vitals not shared

        added = await doctor.post("/api/records/pt_f005/entries", json={"kind": "condition", "body": {"name": "Asthma"}})
        assert added.status_code == 201
        assert (await doctor.post("/api/records/pt_f005/entries",
                                  json={"kind": "vital", "body": {"measure": "weight_kg", "value": 70}})).status_code == 404
        assert "1 condition" in (await s.outbox())[-1].body

        url = f"/api/records/pt_f005/entries/{sulfa['entry_id']}/end"
        assert (await doctor.post(url, json={"reason": "no"})).status_code == 403
        assert (await s.staff.post(url, json={"reason": "Patient says this is wrong."})).status_code == 403
        assert (await doctor.post(url, json={"reason": "Tolerated co-trimoxazole in 2025 without reaction."})).status_code == 200
        profile = (await app.get("/api/me/profile")).json()
        # Removing an allergy does not say the patient has none: the record goes back to "not known".
        assert profile["record"]["allergies"] is None
        ended = next(e for e in profile["entries"] if e["entry_id"] == sulfa["entry_id"])
        assert ended["status"] == "ended" and ended["ended_by_role"] == "doctor" and "co-trimoxazole" in ended["end_reason"]
        assert [c["name"] for c in profile["record"]["conditions"]] == ["Asthma"]

        # Once the patient stops the consent, the record closes again.
        grant = next(g for g in (await app.get("/api/me/consent/grants")).json()
                     if g["organisation_name"].startswith("Demo Clinic") and g["live"])
        await app.post(f"/api/me/consent/grants/{grant['grant_id']}/revoke")
        assert (await doctor.get("/api/records/pt_f005")).status_code == 404
        assert (await doctor.get("/api/records")).json() == []


async def test_a_pharmacy_can_add_but_not_remove(settings):
    async with running(settings) as s:
        assert (await s.staff.post("/api/records/pt_f005/entries",
                                   json={"kind": "condition", "body": {"name": "Diabetes"}})).status_code == 403
        added = await s.staff.post("/api/records/pt_f005/entries",
                                   json={"kind": "allergy", "body": {"substance": "Ibuprofen"}})
        assert added.status_code == 201
        assert (await s.staff.post(f"/api/records/pt_f005/entries/{added.json()['entry_id']}/end",
                                   json={"reason": "Entered by mistake, sorry."})).status_code == 403
        listed = {p["patient_id"] for p in (await s.staff.get("/api/records")).json()}
        assert "pt_f005" in listed and "pt_f001" in listed  # standing demo consent
        assert (await s.staff.get("/api/records/nobody")).status_code == 404


async def test_migration_moves_an_existing_record_into_entries(settings):
    """A database created before entries existed keeps every allergy, medicine, "none" and measurement."""
    url = settings.database_url
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
        await conn.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY, name TEXT NOT NULL, "
                           "applied_at TIMESTAMPTZ NOT NULL DEFAULT now())")
        for version, path in migration_files():
            if version >= "004":
                break
            await conn.execute(path.read_text(encoding="utf-8"))
            await conn.execute("INSERT INTO schema_migrations (version, name) VALUES (%s, %s)", (version, path.name))
        await conn.execute("""
            INSERT INTO patients (patient_id, name, allergies_known, medications_known, weight_kg, blood_type)
            VALUES ('pt_old1', 'Old One', true, true, 64.5, 'O+'), ('pt_old2', 'Old Two', true, false, NULL, NULL),
                   ('pt_old3', 'Old Three', false, false, NULL, NULL);
            INSERT INTO allergies (patient_id, substance, reaction) VALUES ('pt_old1', 'Penicillin', 'rash');
            INSERT INTO active_medications (patient_id, name, strength) VALUES ('pt_old1', 'Warfarin', '5 mg');""")
    db = Database(url)
    await db.open()
    try:
        assert "004" in await db.migrate()
        rows = await db.fetch_all("SELECT patient_id, kind, body, source FROM profile_entries ORDER BY patient_id, kind")
    finally:
        await db.close()
    assert [(r["patient_id"], r["kind"]) for r in rows] == [
        ("pt_old1", "allergy"), ("pt_old1", "medication"), ("pt_old1", "vital"), ("pt_old1", "vital"),
        ("pt_old2", "no_known_allergies"),
    ]
    assert rows[0]["body"] == {"substance": "Penicillin", "reaction": "rash"} and rows[0]["source"] == "import"
    assert {(r["body"]["measure"], r["body"]["value"]) for r in rows if r["kind"] == "vital"} == \
        {("weight_kg", 64.5), ("blood_type", "O+")}


async def test_record_writes_are_safe_to_repeat(settings):
    """A graph node can run again after a crash: the same prescription never adds or audits twice."""
    from pharmalens import access
    from pharmalens.contracts import Allergy

    async with running(settings) as s:
        db, actor = s.app.state.db, {"id": "pharmacist", "role": "pharmacist"}
        pid = await create_typed(s.pharmacist, "pt_f005", [PANADOL])
        await s.wait_for(pid, "awaiting_decision", client=s.pharmacist)
        items = [{"line_no": 1, "name": "Panadol", "strength": "500 mg", "catalogue_id": "x", "duration_days": 3},
                 {"line_no": 2, "name": " ", "strength": "5 mg"}]
        for _ in range(2):
            kept = await access.record_dispense(db, actor, prescription_id=pid, organisation_id="org_demo_pharmacy",
                                                patient_id="pt_f005", decision="approve", items=items, default_days=30)
            reported = await access.record_counter_report(db, actor, "pt_f005", "allergies", [Allergy(substance="Latex")],
                                                          organisation_id="org_demo_pharmacy", prescription_id=pid)
        assert kept["created"] is False and kept["added"] == [] and reported == []
        count = lambda sql: db.fetch_one(sql, (pid,))  # noqa: E731
        assert (await count("SELECT count(*) AS n FROM dispense_records WHERE prescription_id = %s"))["n"] == 1
        assert (await count("SELECT count(*) AS n FROM profile_entries WHERE prescription_id = %s"))["n"] == 2  # no nameless line
        assert (await count("SELECT count(*) AS n FROM audit_log WHERE prescription_id = %s AND action = 'record.entry_added'"))["n"] == 2
        assert (await count("SELECT count(*) AS n FROM audit_log WHERE prescription_id = %s AND action = 'dispense.recorded'"))["n"] == 1
        assert (await s.pharmacist.get("/api/records/pt_f005")).status_code == 200


async def test_unrecorded_conditions_are_not_known_until_one_is_recorded(settings):
    """pt_f016 has no condition entries: that is never read as "no conditions"."""
    warfarin = {"drug_name": "Marevan", "strength": "5 mg", "dose": "1", "frequency": "OD"}
    async with running(settings) as s:
        async def screened() -> dict:
            pid = await create_typed(s.staff, "pt_f016", [warfarin])
            detail = await s.wait_for(pid, "awaiting_decision", "awaiting_confirmation")
            if detail["prescription"]["status"] == "awaiting_confirmation":
                await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=confirm_as_read(detail))
                detail = await s.wait_for(pid, "awaiting_decision")
            return detail

        before = await screened()
        assert before["patient"]["conditions"] is None
        assert ["MC005"] in [f["rule_refs"] for f in before["findings"]]
        await s.app.state.db.execute(
            "INSERT INTO profile_entries (entry_id, patient_id, kind, body, source, origin) "
            "SELECT 'pe_test_condition', patient_id, 'condition', '{\"name\": \"Asthma\"}', source, origin "
            "FROM profile_entries WHERE patient_id = 'pt_f016' LIMIT 1")
        after = await screened()
        assert [c["name"] for c in after["patient"]["conditions"]] == ["Asthma"]
        assert ["MC005"] not in [f["rule_refs"] for f in after["findings"]]
