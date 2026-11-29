"""Misuse monitoring (phase 5): the rules, access pauses, the admin review, and the advisory AI triage."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from apihelp import Session, confirm_as_read, create_typed, running
from pharmalens.contracts.audit import AuditEvent
from pharmalens.monitoring import triage as triage_mod
from pharmalens.monitoring.engine import record_hits, run_checks
from pharmalens.monitoring.rules import RULES, Hit, Limits, evaluate, member_key
from pharmalens.store import monitoring as store
from pharmalens.store import repo
from pharmalens.store.seed import DEMO_PHARMACY, demo_nic
from test_erx import PANADOL, code_for, redeem, signed
from test_record import consulting_doctor
from test_scanner import pair

pytestmark = [pytest.mark.db, pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")]

# No "night" in these tests unless a test asks for one, whatever time the suite runs.
DAYTIME = Limits(night_start=0, night_end=0)
STAFF_KEY = member_key("staff", DEMO_PHARMACY)


async def admin_client(s: Session):
    return await s.login("admin", "admin-pw-123")


async def run(s: Session, settings, **kwargs):
    return await run_checks(s.app.state.db, settings, s.app.state.notifier, limits=kwargs.pop("limits", DAYTIME),
                            **kwargs)


def unregistered_nic(n: int) -> str:
    return f"1999{n:08d}"


async def probe_nics(s: Session, client, count: int, start: int = 0) -> list[int]:
    codes = []
    for n in range(start, start + count):
        codes.append((await client.post("/api/consent", json={"nic": unregistered_nic(n)})).status_code)
    return codes


async def pause(s: Session, account_id: str, organisation_id: str = DEMO_PHARMACY, rule: str = "refused_codes") -> str:
    """Pause a member through the same path the rules use; returns the alert id."""
    now = datetime.now(timezone.utc)
    await record_hits(s.app.state.db, s.app.state.notifier, [Hit(
        rule, "member", member_key(account_id, organisation_id), "high", {"refused_codes": 30}, now - timedelta(days=1),
        now, account_id=account_id, organisation_id=organisation_id, pause=True)])
    alert = await store.open_alert(s.app.state.db, rule, member_key(account_id, organisation_id))
    assert await store.live_pause(s.app.state.db, account_id, organisation_id) is not None
    return alert["alert_id"]


async def test_nic_probing_raises_an_alert_and_pauses_the_member_until_an_admin_reviews_it(settings):
    async with running(settings) as s:
        # Three instant approvals first (standing consent): approvals cannot hide the probing.
        for patient in ("pt_f005", "pt_f001", "pt_f002"):
            assert (await s.staff.post("/api/consent", json={"nic": demo_nic(patient)})).json()["status"] == "approved"
        codes = await probe_nics(s, s.staff, 40)
        assert codes.count(201) == settings.consent_requests_per_member_hour - 3 and 429 in codes
        summary = await run(s, settings)
        assert summary.raised == 1 and summary.paused == 1
        alert = await store.open_alert(s.app.state.db, "nic_lookups", STAFF_KEY)
        # Look-ups matching nobody count as not approved at once, though they stay pending until they expire.
        assert alert["severity"] == "high" and alert["metrics"]["attempts"] == 43
        assert alert["metrics"]["not_approved"] == 40 and alert["metrics"]["approved"] == 3
        assert alert["metrics"]["unmatched"] == 27 and alert["metrics"]["settled"] == 30
        outbox = await s.outbox()
        assert any(m.to == "staff@demo.pharmalens.test" and "paused" in m.subject for m in outbox)
        assert any(m.to == "admin@demo.pharmalens.test" and "paused" in m.subject for m in outbox)
        admin_mail = next(m for m in outbox if m.to == "admin@demo.pharmalens.test" and "paused" in m.subject)
        assert "Counter staff" not in admin_mail.body and "Demo Pharmacy" not in admin_mail.body

        # Paused: no patient records, but the review still runs, on what the patient says.
        refused = await s.staff.get("/api/records")
        assert refused.status_code == 403 and "paused" in refused.text
        pid = await create_typed(s.staff, "pt_f005", [PANADOL])
        detail = await s.wait_for(pid, "awaiting_confirmation")
        assert detail["patient"]["access"] == "paused"
        assert detail["patient"]["allergies"] is None
        # The pharmacist in the same pharmacy is not paused.
        assert (await s.pharmacist.get("/api/records")).status_code == 200

        # A second run neither raises another alert nor pauses again.
        again = await run(s, settings)
        assert again.raised == 0 and again.paused == 0 and again.updated >= 1

        admin = await admin_client(s)
        listed = (await admin.get("/api/admin/monitoring/alerts")).json()
        assert [a["rule"] for a in listed] == ["nic_lookups"]
        assert listed[0]["account_name"] and listed[0]["pause"]["lifted_at"] is None
        assert listed[0]["triage"]["provider"] == "mock"
        detail = (await admin.get(f"/api/admin/monitoring/alerts/{alert['alert_id']}")).json()
        assert {e["action"] for e in detail["events"]} >= {"consent.requested", "consent.rate_limited"}
        overview = (await admin.get("/api/admin/overview")).json()
        assert overview["alerts_open"] == 1 and overview["alerts_high_open"] == 1 and overview["pauses_live"] == 1

        short = await admin.post(f"/api/admin/monitoring/alerts/{alert['alert_id']}/review",
                                 json={"action": "dismiss", "note": "ok"})
        assert short.status_code == 422
        dismissed = await admin.post(f"/api/admin/monitoring/alerts/{alert['alert_id']}/review",
                                     json={"action": "dismiss", "note": "Training day: the NICs were test numbers."})
        assert dismissed.status_code == 200 and dismissed.json()["pause_lifted"] is True
        assert (await s.staff.get("/api/records")).status_code == 200
        assert "restored" in (await s.outbox())[-1].subject

        # The reviewed events do not raise it again.
        after = await run(s, settings)
        assert after.raised == 0 and after.paused == 0
        assert await store.open_alert(s.app.state.db, "nic_lookups", STAFF_KEY) is None


async def test_every_route_to_patient_records_refuses_a_paused_member(settings):
    async with running(settings) as s:
        doctor_client, app, erx = await signed(s)
        code = (await code_for(app, erx["e_prescription_id"]))["code"]
        phone, _ = await pair(s, s.staff)
        pending = (await s.staff.post("/api/consent", json={"nic": demo_nic("pt_f001")})).json()
        await pause(s, "staff")
        await pause(s, "doctor", "org_demo_clinic")

        staff_routes = [
            s.staff.post("/api/consent", json={"nic": demo_nic("pt_f002")}),
            s.staff.post(f"/api/consent/{pending['request_id']}/otp", json={"code": "123456"}),
            s.staff.get("/api/records"),
            s.staff.get("/api/records/pt_f005"),
            s.staff.post("/api/records/pt_f005/entries", json={"kind": "allergy", "body": {"substance": "Latex"}}),
            redeem(s.staff, code),
            phone.post("/api/scanner/scans/patient-code", json={"code": "pharmalens:consent:ABCDEFGH"}),
            phone.post("/api/scanner/scans/e-prescription", json={"code": code}),
        ]
        doctor_routes = [
            doctor_client.get("/api/records/pt_f005"),
            doctor_client.post("/api/erx/check", json={"patient_id": "pt_f005", "items": [PANADOL]}),
            doctor_client.post("/api/erx", json={"patient_id": "pt_f005", "items": [PANADOL]}),
        ]
        for call in staff_routes + doctor_routes:
            response = await call
            assert response.status_code == 403 and "paused" in response.text, (response.request.url, response.text)
        # The patient's code was not used up by the refused attempts.
        assert (await redeem(s.pharmacist, code)).status_code == 200
        # The doctor's own prescriptions stay open to them.
        assert (await doctor_client.get(f"/api/erx/{erx['e_prescription_id']}")).status_code == 200


async def test_a_paused_pharmacist_can_still_decide_and_the_dispense_is_recorded(settings):
    async with running(settings) as s:
        pid = await create_typed(s.staff, "pt_f005", [PANADOL])
        await s.wait_for(pid, "awaiting_decision")
        await pause(s, "pharmacist")
        decided = await s.pharmacist.post(f"/api/prescriptions/{pid}/decision", json={"action": "approve"})
        assert decided.status_code == 200, decided.text
        await s.wait_for(pid, "approved", client=s.pharmacist)
        row = await s.app.state.db.fetch_one("SELECT added_to_record FROM dispense_records WHERE prescription_id = %s",
                                             (pid,))
        assert row is not None


async def test_monitoring_rows_stay_out_of_the_organisation_and_patient_views(settings):
    async with running(settings) as s:
        await pause(s, "staff")
        pid = await create_typed(s.staff, "pt_f005", [PANADOL])
        await s.wait_for(pid, "awaiting_confirmation")
        org_actions = {r["action"] for r in (await s.pharmacist.get("/api/audit")).json()}
        assert not {a for a in org_actions if a.startswith("monitor.")}
        patient = await s.login("patient", "patient-pw-123")
        history = {r["action"] for r in (await patient.get("/api/me/access-log")).json()}
        assert "patient.read_paused" not in history and not {a for a in history if a.startswith("monitor.")}
        admin_actions = {r["action"] for r in (await (await admin_client(s)).get("/api/admin/audit")).json()}
        assert {"monitor.alert_raised", "monitor.access_paused", "patient.read_paused"} <= admin_actions


async def test_the_other_rules_count_what_they_say(settings):
    async with running(settings) as s:
        db = s.app.state.db

        async def log(action: str, actor: str = "staff", role: str = "staff", **fields) -> None:
            await repo.audit(db, AuditEvent(actor_id=actor, actor_role=role, action=action, **fields))

        for n in range(10):
            await log("patient.read_refused", organisation_id=DEMO_PHARMACY, patient_id="pt_f005")
        for org in ("org_a", "org_b", "org_c", "org_d"):
            await log("patient.read", organisation_id=org, patient_id="pt_f003", after={"purpose": "dispense"})
        for n in range(12):  # twelve patients read for dispensing, no review decided for any of them
            await log("patient.read", actor="pharmacist", role="pharmacist", organisation_id=DEMO_PHARMACY,
                      patient_id=f"pt_f{n + 1:03d}", after={"purpose": "dispense"})
        for n in range(3):
            await log("patient.admin_opened", actor="admin", role="admin", patient_id="pt_f005", note="a reason")
        for n in range(10):
            await log("erx.code_refused", organisation_id=DEMO_PHARMACY, after={"via": "typed"})

        later = datetime.now(timezone.utc) + timedelta(hours=3)  # past the grace for undecided reviews
        hits = {(h.rule, h.subject_key): h for h in await evaluate(db, DAYTIME, later)}
        assert hits[("refused_reads", STAFF_KEY)].metrics == {"refused_reads": 10}
        assert hits[("many_organisations", "pt_f003")].metrics["organisations"] == 5  # the four, and the demo pharmacy
        assert hits[("reads_without_review", DEMO_PHARMACY)].metrics["without_decision"] >= 10
        assert hits[("admin_opens", "admin")].metrics == {"opens": 3, "patients": 1}
        assert hits[("refused_codes", STAFF_KEY)].severity == "medium" and not hits[("refused_codes", STAFF_KEY)].pause
        assert not any(h.pause for h in hits.values())
        # Night: every hour counts as night here.
        night = {h.rule for h in await evaluate(db, Limits(night_start=0, night_end=24, night_events=5), later)}
        assert "out_of_hours" in night
        assert "out_of_hours" not in {h.rule for h in hits.values()}

        # The admin an alert is about cannot review it.
        await run(s, settings, now=later)
        admin = await admin_client(s)
        own = await store.open_alert(db, "admin_opens", "admin")
        refused = await admin.post(f"/api/admin/monitoring/alerts/{own['alert_id']}/review",
                                   json={"action": "confirm", "note": "Looked at my own opens."})
        assert refused.status_code == 403
        assert (await s.staff.get("/api/admin/monitoring/alerts")).status_code == 403


async def test_the_demo_flow_raises_no_alert(settings):
    async with running(settings) as s:
        for patient in ("pt_f005", "pt_f001", "pt_f005"):
            assert (await s.staff.post("/api/consent", json={"nic": demo_nic(patient)})).status_code == 201
        for _ in range(3):
            # Not paracetamol: each course joins the record, and the e-prescription below would be totalled with it.
            pid = await create_typed(s.staff, "pt_f005", [{"drug_name": "Amoxil", "strength": "500 mg", "dose": "1",
                                                           "frequency": "TDS", "duration": "3 days"}])
            await s.wait_for(pid, "awaiting_decision")
            assert (await s.pharmacist.post(f"/api/prescriptions/{pid}/decision",
                                            json={"action": "approve"})).status_code == 200
        walk_in = await create_typed(s.staff, None, [PANADOL], patient_label="Walk-in")
        detail = await s.wait_for(walk_in, "awaiting_confirmation")
        payload = confirm_as_read(detail, allergies=[], active_medications=[])
        assert (await s.staff.post(f"/api/prescriptions/{walk_in}/confirmation", json=payload)).status_code == 200
        doctor, app, erx = await signed(s)
        code = (await code_for(app, erx["e_prescription_id"]))["code"]
        assert (await redeem(s.staff, code)).status_code == 200
        assert (await redeem(s.staff, "AAAAA-AAAAA")).status_code == 400  # one mistyped code
        await (await s.login("patient", "patient-pw-123")).get("/api/me/profile")
        later = datetime.now(timezone.utc) + timedelta(hours=3)
        assert await evaluate(s.app.state.db, DAYTIME, later) == []
        # At night only the (never pausing) out-of-hours hint could appear.
        assert {h.rule for h in await evaluate(s.app.state.db, Limits.from_settings(settings), later)} <= {"out_of_hours"}


class Capturing(triage_mod.TriageProvider):
    name, model = "capture", "test"

    def __init__(self, reply=None, fail: Exception | None = None):
        self.sent: list[str] = []
        self.reply, self.fail = reply, fail

    async def triage(self, facts):
        self.sent.append(facts.model_dump_json())
        if self.fail:
            raise self.fail
        return self.reply(facts) if self.reply else await triage_mod.MockTriage().triage(facts)


async def test_triage_sees_only_counts_and_cannot_change_what_the_rules_decided(settings):
    async with running(settings) as s:
        db = s.app.state.db
        alert_id = await pause(s, "staff")
        await pause(s, "doctor", "org_demo_clinic", rule="nic_lookups")
        before = await db.fetch_all("SELECT alert_id, status, severity, metrics FROM monitor_alerts ORDER BY alert_id")
        pauses_before = await db.fetch_all("SELECT pause_id, lifted_at FROM access_pauses ORDER BY pause_id")
        rule_text = {r.code: r.describe for r in RULES}

        capture = Capturing()
        assert await triage_mod.triage_open_alerts(db, capture, rule_text) == 2
        payload = capture.sent[0]
        for secret in ("staff", "doctor", "Counter staff", "Dr. Demo", "demo.pharmalens.test", DEMO_PHARMACY,
                       "org_demo_clinic", "Demo Pharmacy", "Demo Clinic", alert_id, "pt_f005", demo_nic("pt_f005")):
            assert secret not in payload, secret
        facts = json.loads(payload)
        assert {c["subject"] for c in facts["cases"]} == {"member-1", "member-2"}
        assert (await store.get_alert(db, alert_id))["triage"]["summary"]

        def unruly(facts):
            return triage_mod.TriageOutput(cases=[triage_mod.CaseTriage(case=c.case, priority=9, suggestion="review_now",
                                                                        summary="y" * 900) for c in facts.cases])
        assert await triage_mod.triage_open_alerts(db, Capturing(reply=unruly), rule_text) == 2
        stored = (await store.get_alert(db, alert_id))["triage"]
        assert stored["priority"] == 5 and len(stored["summary"]) == 400

        def nonsense(facts):
            return triage_mod.TriageOutput(cases=[triage_mod.CaseTriage(case="case-99", priority=1,
                                                                        suggestion="likely_benign", summary="made up")])
        for provider in (Capturing(fail=RuntimeError("provider down")), Capturing(reply=nonsense),
                         Capturing(reply=lambda facts: {"cases": [{"case": "case-1", "priority": 0}]})):
            assert await triage_mod.triage_open_alerts(db, provider, rule_text) == 0
        assert await db.fetch_all("SELECT alert_id, status, severity, metrics FROM monitor_alerts ORDER BY alert_id") \
            == before
        assert await db.fetch_all("SELECT pause_id, lifted_at FROM access_pauses ORDER BY pause_id") == pauses_before


async def test_an_admin_can_confirm_and_lift_separately_and_a_lifted_alert_does_not_pause_again(settings):
    async with running(settings) as s:
        await probe_nics(s, s.staff, 42)
        await run(s, settings)
        admin = await admin_client(s)
        pause_row = (await admin.get("/api/admin/monitoring/pauses")).json()[0]
        assert pause_row["account_id"] == "staff" and pause_row["rule"] == "nic_lookups"
        lifted = await admin.post(f"/api/admin/monitoring/pauses/{pause_row['pause_id']}/lift",
                                  json={"note": "Spoke to the owner; staff member retrained."})
        assert lifted.status_code == 200
        # The alert is still open for review; the events before the lift do not pause them again ...
        assert (await run(s, settings)).paused == 0
        assert (await s.staff.get("/api/records")).status_code == 200
        # ... but carrying on afterwards does.
        await probe_nics(s, s.staff, 36, start=100)
        assert (await run(s, settings)).paused == 1
        assert (await s.staff.get("/api/records")).status_code == 403
        pause_row = (await admin.get("/api/admin/monitoring/pauses")).json()[0]
        assert (await admin.post(f"/api/admin/monitoring/pauses/{pause_row['pause_id']}/lift",
                                 json={"note": "Owner confirmed a scripted test; stopped now."})).status_code == 200
        alert = await store.open_alert(s.app.state.db, "nic_lookups", STAFF_KEY)
        confirmed = await admin.post(f"/api/admin/monitoring/alerts/{alert['alert_id']}/review",
                                     json={"action": "confirm", "note": "Probing confirmed; owner informed."})
        assert confirmed.status_code == 200 and confirmed.json()["pause_lifted"] is False
        assert (await admin.get("/api/admin/monitoring/alerts?status=confirmed")).json()[0]["reviewed_by_name"]
        ran = await admin.post("/api/admin/monitoring/run")
        assert ran.status_code == 200 and ran.json()["ran"] is True
