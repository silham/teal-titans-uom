"""The community knowledge base through the API and a real Postgres: suggest, review, check, decide, screen,
flag and curate."""

from __future__ import annotations

import asyncio
import os

import pytest

from apihelp import Session, confirm_as_read, create_typed, running
from pharmalens.knowledge import review
from test_consent import OWNER_PASSWORD
from test_workers import second_worker

pytestmark = [pytest.mark.db, pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")]

SUGGESTION = {
    "kind": "interaction", "action": "add",
    "body": {"drug_a": "Metformin", "drug_b": "Amlodipine", "severity": "moderate",
             "mechanism_effect": "Synthetic test mechanism", "recommended_action": "Monitor glucose",
             "source": "Synthetic test reference"},
    "rationale": "Seen repeatedly in clinic (synthetic test).",
    "references": ["https://example.org/study"],
}
NEW_DRUG = {"brand_names": ["Newdol"], "active_ingredients": "Newdrug", "strength": "10 mg", "form": "tablet",
            "drug_class": "Test class", "source": "Synthetic test reference"}


async def verified_clinic(s: Session, number: int):
    """A registered clinic whose owner is a doctor, approved by an admin; returns the owner's client."""
    email = f"doctor{number}@clinic{number}.test"
    response = await s.anonymous.post("/api/organisations/register", data={
        "organisation_kind": "clinic", "organisation_name": f"Clinic {number}", "licence_number": f"CL-{number}",
        "owner_name": f"Doctor {number}", "email": email, "password": OWNER_PASSWORD,
        "professional_kind": "doctor", "professional_number": f"SLMC-{number}",
    }, files={"licence_document": ("licence.pdf", b"%PDF-1.4 synthetic licence", "application/pdf")})
    assert response.status_code == 201, response.text
    code = await s.code_for(email)
    assert (await s.anonymous.post("/api/auth/verify-email", json={"email": email, "code": code})).status_code == 200
    admin = await s.login("admin", "admin-pw-123")
    pending = (await admin.get("/api/admin/registrations")).json()
    licence = next(l["licence_id"] for l in pending["licences"] if l["email"] == email)
    organisation = response.json()["organisation_id"]
    for path in (f"organisations/{organisation}", f"licences/{licence}"):
        assert (await admin.post(f"/api/admin/{path}/review", json={"action": "approve"})).status_code == 200
    return await s.login(email, OWNER_PASSWORD)


async def ok(call, status: int = 200) -> dict:
    response = await call
    assert response.status_code == status, response.text
    return response.json()


async def version(s: Session) -> str:
    return (await s.anonymous.get("/healthz")).json()["kb_version"]


async def screened_refs(s: Session, drugs: list[str]) -> set[str]:
    pid = await create_typed(s.staff, "pt_f005", [
        {"drug_name": d, "strength": strength, "dose": "1", "frequency": "OD"} for d, strength in drugs])
    detail = await s.wait_for(pid, "awaiting_confirmation", "awaiting_decision")
    if detail["prescription"]["status"] == "awaiting_confirmation":
        reply = await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=confirm_as_read(detail))
        assert reply.status_code == 200, reply.text
        detail = await s.wait_for(pid, "awaiting_decision")
    return {ref for finding in detail["findings"] for ref in finding["rule_refs"]}


async def test_a_suggestion_is_reviewed_checked_approved_and_screens(settings):
    async with running(settings) as s:
        proposer = await s.login("doctor", "doctor-pw-123")
        peers = [await verified_clinic(s, n) for n in (1, 2, 3)]
        admin = await s.login("admin", "admin-pw-123")
        before = await version(s)

        preview = await ok(proposer.post("/api/kb/proposals/preview", json=SUGGESTION))
        assert preview["ok"] and preview["impact"]["cases_run"] > 0
        created = await ok(proposer.post("/api/kb/proposals", json=SUGGESTION), 201)
        pid = created["proposal_id"]
        assert created["status"] == "peer_review" and created["invited"] == 3
        invited = [m for m in await s.outbox() if "needs your review" in m.subject]
        assert sorted(m.to for m in invited) == [f"doctor{n}@clinic{n}.test" for n in (1, 2, 3)]
        assert not any("Metformin" in m.body for m in invited)  # no clinical content in email

        # The proposer cannot review; pharmacists cannot review; nobody decides while review is open.
        vote = {"verdict": "agree"}
        assert (await proposer.post(f"/api/kb/proposals/{pid}/reviews", json=vote)).status_code == 403
        assert (await s.pharmacist.post(f"/api/kb/proposals/{pid}/reviews", json=vote)).status_code == 403
        assert (await s.staff.get(f"/api/kb/proposals/{pid}")).status_code == 403
        early = await admin.post(f"/api/admin/kb/proposals/{pid}/decision", json={"action": "approve"})
        assert early.status_code == 409

        await ok(peers[0].post(f"/api/kb/proposals/{pid}/reviews", json=vote), 201)
        assert (await peers[0].post(f"/api/kb/proposals/{pid}/reviews", json=vote)).status_code == 409
        # Votes and the AI's verdict are hidden from someone who has not voted yet.
        await s.app.state.verification.drain()
        hidden = await ok(peers[1].get(f"/api/kb/proposals/{pid}"))
        assert hidden["reviews"] == [] and "verdict" not in hidden["ai_check"] and hidden["can_review"]
        assert (await peers[1].get("/api/kb/proposals", params={"scope": "to_review"})).json()[0]["proposal_id"] == pid
        no_reason = await peers[1].post(f"/api/kb/proposals/{pid}/reviews", json={"verdict": "disagree"})
        assert no_reason.status_code == 422
        await ok(peers[1].post(f"/api/kb/proposals/{pid}/reviews", json=vote), 201)
        shown = await ok(peers[1].get(f"/api/kb/proposals/{pid}"))
        assert len(shown["reviews"]) == 2 and shown["ai_check"]["verdict"] == "insufficient_evidence"
        closed = await ok(peers[2].post(f"/api/kb/proposals/{pid}/reviews", json=vote), 201)
        assert closed["status"] == "awaiting_admin"
        assert any("ready for you" in m.subject for m in await s.outbox())
        assert await version(s) == before  # nothing changes until the administrator decides

        detail = await ok(admin.get(f"/api/kb/proposals/{pid}"))
        assert detail["preview"]["ok"] and detail["ai_check"]["provider"] == "mock"
        assert detail["proposer_name"] and len(detail["reviews"]) == 3
        assert (await proposer.post(f"/api/admin/kb/proposals/{pid}/decision",
                                    json={"action": "approve"})).status_code == 403
        approved = await ok(admin.post(f"/api/admin/kb/proposals/{pid}/decision", json={
            "action": "approve", "impact_acknowledged": True,
            "body": {**SUGGESTION["body"], "severity": "major"}}))
        assert approved["status"] == "approved" and approved["key"] == "CI001"
        assert await version(s) == approved["kb_version"] != before
        again = await admin.post(f"/api/admin/kb/proposals/{pid}/decision", json={"action": "approve"})
        assert again.status_code == 409
        decided = await ok(admin.get(f"/api/kb/proposals/{pid}"))
        assert decided["admin_edits"]["severity"] == ["moderate", "major"]
        assert any("was approved" in m.body for m in await s.outbox())

        assert "CI001" in await screened_refs(s, [("Glucophage", "500 mg"), ("Norvasc", "5 mg")])
        entry = await ok(s.pharmacist.get("/api/kb/entries/interaction/CI001"))
        assert entry["origin"] == "community" and entry["body"]["severity"] == "major"
        actions = [r["action"] for r in (await admin.get("/api/admin/audit", params={"action": "kb."})).json()]
        for expected in ("kb.proposal.submitted", "kb.review.cast", "kb.proposal.peer_closed",
                         "kb.proposal.approved", "kb.entry.added"):
            assert expected in actions


async def test_flags_reach_the_admin_and_never_change_screening_by_themselves(settings):
    async with running(settings) as s:
        admin = await s.login("admin", "admin-pw-123")
        doctor = await s.login("doctor", "doctor-pw-123")
        before = await version(s)
        flag = {"target_type": "entry", "kind": "interaction", "key": "I001", "category": "outdated",
                "note": "Please look at this rule again."}
        raised = await ok(s.pharmacist.post("/api/kb/flags", json=flag), 201)
        assert (await s.pharmacist.post("/api/kb/flags", json=flag)).status_code == 409
        await ok(doctor.post("/api/kb/flags", json=flag), 201)
        assert (await s.staff.post("/api/kb/flags", json=flag)).status_code == 403
        missing = await s.pharmacist.post("/api/kb/flags", json={**flag, "key": "I999"})
        assert missing.status_code == 404
        assert await version(s) == before
        assert {"kind": "interaction", "key": "I001"} in (await s.staff.get("/api/kb/flag-targets")).json()
        queue = (await admin.get("/api/admin/kb/flags")).json()
        assert len(queue) == 2 and not queue[0]["high_priority"] and queue[0]["raised_by_name"]
        done = await admin.post(f"/api/admin/kb/flags/{raised['flag_id']}/resolve",
                                json={"action": "dismiss", "resolution": "Checked; the rule stands."})
        assert done.status_code == 200
        mine = (await s.pharmacist.get("/api/kb/flags")).json()
        assert mine[0]["status"] == "dismissed" and "raised_by_name" not in mine[0]
        assert any("flagged was reviewed" in m.body for m in await s.outbox())


async def test_the_admin_adds_corrects_retires_and_restores_entries(settings):
    async with running(settings) as s:
        admin = await s.login("admin", "admin-pw-123")
        assert (await s.pharmacist.post("/api/admin/kb/entries", json={})).status_code == 403
        added = await ok(admin.post("/api/admin/kb/entries", json={
            "kind": "drug", "body": NEW_DRUG, "reason": "New on the market"}), 201)
        assert added["key"] == "C0001"
        found = (await s.staff.get("/api/drugs", params={"q": "Newdol"})).json()
        assert found[0]["catalogue_id"] == "C0001"
        row = await s.app.state.db.fetch_one("SELECT active_ingredients FROM drugs WHERE catalogue_id = 'C0001'")
        assert row["active_ingredients"] == "Newdrug"

        bad = await admin.post("/api/admin/kb/entries", json={
            "kind": "drug", "body": {**NEW_DRUG, "brand_names": ["Panadol"]}, "reason": "Wrong"})
        assert bad.status_code == 422 and "different ingredients" in bad.text

        # Removing a curated rule that screening cases rely on needs the impact to be acknowledged.
        retire = {"reason": "Synthetic test removal"}
        refused = await admin.post("/api/admin/kb/entries/allergy_class/penicillin/retire", json=retire)
        assert refused.status_code == 409 and refused.json()["detail"]["impact"]["changed_cases"]
        gone = await ok(admin.post("/api/admin/kb/entries/allergy_class/penicillin/retire",
                                   json={**retire, "impact_acknowledged": True}))
        listed = await ok(admin.get("/api/kb/entries", params={"origin": "retired"}))
        assert [e["key"] for e in listed["entries"]] == ["penicillin"]
        detail = await ok(admin.get("/api/kb/entries/allergy_class/penicillin"))
        assert detail["retired"] and detail["history"][0]["entry_id"] == gone["entry_id"]
        restored = await ok(admin.put("/api/admin/kb/entries/allergy_class/penicillin", json={
            "reason": "Put it back", "impact_acknowledged": True, "body": {
                "name": "penicillin", "trigger_ingredients": ["Amoxicillin"], "cross_reactive_ingredients": [],
                "cross_reactivity_notes": "Restored for the test", "recommended_action": "Avoid",
                "source": "Synthetic test reference", "trigger_severity": "major"}}))
        assert restored["kb_version"] != gone["kb_version"]

        # A flag answered by a correction is resolved with it.
        raised = await ok(s.pharmacist.post("/api/kb/flags", json={
            "target_type": "entry", "kind": "drug", "key": "C0001", "category": "incorrect",
            "note": "The strength is wrong."}), 201)
        await ok(admin.put("/api/admin/kb/entries/drug/C0001", json={
            "reason": "Strength corrected", "flag_id": raised["flag_id"], "body": {**NEW_DRUG, "strength": "20 mg"}}))
        assert (await s.pharmacist.get("/api/kb/flags")).json()[0]["status"] == "resolved"
        history = (await ok(admin.get("/api/kb/entries/drug/C0001")))["history"]
        assert len(history) == 2 and sum(h["superseded_at"] is None for h in history) == 1
        await s.app.state.verification.drain()
        assert (await ok(admin.get("/api/kb/entries/drug/C0001")))["history"][0]["ai_check"]["status"] == "done"
        assert (await admin.get("/api/admin/kb/problems")).json() == []


async def test_declined_returned_and_withdrawn_suggestions(settings):
    async with running(settings) as s:
        proposer = await s.login("doctor", "doctor-pw-123")
        admin = await s.login("admin", "admin-pw-123")
        # With no other doctor to ask, it goes straight to the administrator.
        alone = await ok(proposer.post("/api/kb/proposals", json=SUGGESTION), 201)
        assert alone["status"] == "awaiting_admin" and alone["invited"] == 0
        no_reason = await admin.post(f"/api/admin/kb/proposals/{alone['proposal_id']}/decision",
                                     json={"action": "return"})
        assert no_reason.status_code == 422
        returned = await ok(admin.post(f"/api/admin/kb/proposals/{alone['proposal_id']}/decision",
                                       json={"action": "return", "reason": "Add a reference"}))
        assert returned["status"] == "returned"

        peer = await verified_clinic(s, 1)
        declined = await ok(proposer.post("/api/kb/proposals", json=SUGGESTION), 201)
        pid = declined["proposal_id"]
        result = await ok(peer.post(f"/api/kb/proposals/{pid}/reviews",
                                    json={"verdict": "disagree", "comment": "Not supported by evidence."}), 201)
        assert result["status"] == "peer_declined"
        anyway = await admin.post(f"/api/admin/kb/proposals/{pid}/decision", json={"action": "approve"})
        assert anyway.status_code == 422
        await ok(proposer.post(f"/api/kb/proposals/{pid}/withdraw"))
        assert (await peer.get(f"/api/kb/proposals/{pid}")).status_code == 404

        waiting = await ok(proposer.post("/api/kb/proposals", json=SUGGESTION), 201)
        db, config = s.app.state.db, s.app.state.settings
        assert await review.run_maintenance(db, config, s.app.state.notifier) == 0
        await db.execute("UPDATE kb_proposals SET created_at = now() - interval '15 days' WHERE proposal_id = %s",
                         (waiting["proposal_id"],))
        assert await review.run_maintenance(db, config, s.app.state.notifier) == 1
        timed_out = await ok(admin.get(f"/api/kb/proposals/{waiting['proposal_id']}"))
        assert (timed_out["status"], timed_out["peer_outcome"]) == ("awaiting_admin", "incomplete")


async def test_an_old_suggestion_cannot_undo_what_the_administrator_did_since(settings):
    async with running(settings) as s:
        proposer = await s.login("doctor", "doctor-pw-123")
        admin = await s.login("admin", "admin-pw-123")
        current = (await ok(admin.get("/api/kb/entries/interaction/I001")))["body"]
        suggestion = {"kind": "interaction", "action": "change", "target_key": "I001",
                      "body": {**current, "severity": "moderate"}, "rationale": "Synthetic test suggestion."}
        first = (await ok(proposer.post("/api/kb/proposals", json=suggestion), 201))["proposal_id"]
        stricter = {"reason": "Raised after review", "impact_acknowledged": True,
                    "body": {**current, "severity": "contraindicated"}}
        await ok(admin.put("/api/admin/kb/entries/interaction/I001", json=stricter))
        warned = await ok(admin.get(f"/api/kb/proposals/{first}"))
        assert "changed since" in warned["preview"]["warnings"][0]
        assert warned["current"]["severity"] == "contraindicated"

        await ok(admin.post("/api/admin/kb/entries/interaction/I001/retire",
                            json={"reason": "Removed for the test", "impact_acknowledged": True}))
        refused = await admin.post(f"/api/admin/kb/proposals/{first}/decision",
                                   json={"action": "approve", "impact_acknowledged": True})
        assert refused.status_code == 422 and "no live entry" in refused.text
        assert (await proposer.post("/api/kb/proposals", json=suggestion)).status_code == 422
        # The administrator's own change can still restore it.
        await ok(admin.put("/api/admin/kb/entries/interaction/I001", json=stricter))


async def test_the_proposer_alone_is_told_why(settings):
    async with running(settings) as s:
        proposer = await s.login("doctor", "doctor-pw-123")
        admin = await s.login("admin", "admin-pw-123")
        pid = (await ok(proposer.post("/api/kb/proposals", json=SUGGESTION), 201))["proposal_id"]
        await ok(admin.post(f"/api/admin/kb/proposals/{pid}/decision",
                            json={"action": "reject", "reason": "Private to the proposer"}))
        assert (await ok(proposer.get(f"/api/kb/proposals/{pid}")))["decision_reason"] == "Private to the proposer"
        assert (await ok(s.pharmacist.get(f"/api/kb/proposals/{pid}")))["decision_reason"] is None


async def test_limits_and_patient_details_are_refused(settings, monkeypatch):
    async with running(settings) as s:
        proposer = await s.login("doctor", "doctor-pw-123")
        leak = await proposer.post("/api/kb/proposals",
                                   json={**SUGGESTION, "rationale": "My patient 199012345678 had this."})
        assert leak.status_code == 422 and "patient details" in leak.text
        flag_leak = await s.pharmacist.post("/api/kb/flags", json={
            "target_type": "entry", "kind": "drug", "key": "D001", "category": "other", "note": "NIC 901234567V"})
        assert flag_leak.status_code == 422
        assert (await s.pharmacist.post("/api/kb/proposals", json=SUGGESTION)).status_code == 403
        unusable = await proposer.post("/api/kb/proposals", json={
            **SUGGESTION, "body": {**SUGGESTION["body"], "drug_b": "Unobtainium"}})
        assert unusable.status_code == 422 and "Unobtainium" in unusable.text
        incomplete = await proposer.post("/api/kb/proposals", json={**SUGGESTION, "body": {"drug_a": "Metformin"}})
        assert incomplete.status_code == 422 and incomplete.json()["detail"]["problems"]

        monkeypatch.setattr(review, "MAX_OPEN_PROPOSALS", 1)
        await ok(proposer.post("/api/kb/proposals", json=SUGGESTION), 201)
        assert (await proposer.post("/api/kb/proposals", json=SUGGESTION)).status_code == 429
        monkeypatch.setattr(review, "MAX_FLAGS_PER_DAY", 1)
        flag = {"target_type": "entry", "kind": "drug", "key": "D001", "category": "other", "note": "Check this."}
        await ok(s.pharmacist.post("/api/kb/flags", json=flag), 201)
        assert (await s.pharmacist.post("/api/kb/flags", json={**flag, "key": "D002"})).status_code == 429


async def test_a_change_made_on_one_worker_reaches_the_others_and_survives_a_restart(settings):
    async with running(settings) as s, second_worker(s, settings) as (b, b_staff, _, _):
        admin = await s.login("admin", "admin-pw-123")
        added = await ok(admin.post("/api/admin/kb/entries", json={
            "kind": "drug", "body": NEW_DRUG, "reason": "New on the market"}), 201)
        for _ in range(100):
            if b.state.kb.version == added["kb_version"]:
                break
            await asyncio.sleep(0.05)
        assert b.state.kb.version == added["kb_version"]
        assert (await b_staff.get("/api/drugs", params={"q": "Newdol"})).json()[0]["catalogue_id"] == "C0001"
        async with second_worker(s, settings) as (c, *_):
            assert c.state.kb.version == added["kb_version"]

        # An entry that no longer builds is left out and reported; the server still starts.
        await s.app.state.db.execute(
            """UPDATE kb_entries SET body = jsonb_set(body, '{duplicate_groups}', '["DUP999"]')
               WHERE entry_id = %s""", (added["entry_id"],))
        async with second_worker(s, settings) as (c, *_):
            assert "C0001" not in c.state.kb.drugs
        problem = (await admin.get("/api/admin/kb/problems")).json()
        assert problem[0]["entry_id"] == added["entry_id"] and "DUP999" in problem[0]["problem"]


async def test_two_approvals_at_once_cannot_both_add_the_same_rule(settings):
    async with running(settings) as s:
        admin = await s.login("admin", "admin-pw-123")
        change = {"kind": "interaction", "body": SUGGESTION["body"], "reason": "Twice at once",
                  "impact_acknowledged": True}
        replies = await asyncio.gather(*[admin.post("/api/admin/kb/entries", json=change) for _ in range(3)])
        assert sorted(r.status_code for r in replies) == [201, 422, 422], [r.text for r in replies]


# --- bulk import ----------------------------------------------------------------------------

DRUG_CSV = ("brand_names,active_ingredients,strength,form,drug_class,source\n"
            "Newdol,Newdrug,10 mg,tablet,Test class,Synthetic test reference\n")
RULE_CSV = ("drug_a,drug_b,severity,mechanism_effect,recommended_action,source\n"
            "Newdrug,Metformin,major,Synthetic test mechanism,Monitor closely,Synthetic test reference\n")


def csv_files(**files: str) -> dict:
    return {kind: (f"{kind}.csv", text.encode(), "text/csv") for kind, text in files.items()}


async def test_an_import_is_previewed_then_applied_as_one_revision(settings):
    async with running(settings) as s:
        admin = await s.login("admin", "admin-pw-123")
        files = csv_files(drugs=DRUG_CSV, interactions=RULE_CSV)
        doctor = await s.login("doctor", "doctor-pw-123")
        for client in (doctor, s.pharmacist):
            assert (await client.post("/api/admin/kb/import/preview", files=files)).status_code == 403
            assert (await client.post("/api/admin/kb/import", files=files, data={
                "reason": "Trying it", "kb_version": "x"})).status_code == 403
        assert (await admin.post("/api/admin/kb/import/preview")).status_code == 422
        template = await admin.get("/api/admin/kb/import/templates/interaction.csv")
        assert template.status_code == 200 and "attachment" in template.headers["content-disposition"]

        before = await version(s)
        revision = (await s.app.state.db.fetch_one("SELECT revision FROM kb_revision"))["revision"]
        preview = await ok(admin.post("/api/admin/kb/import/preview", files=files))
        assert preview["ok"] and preview["counts"] == {"add": 2, "replace": 0, "unchanged": 0}
        assert preview["kb_version"] == before == await version(s)  # a preview writes nothing

        form = {"reason": "First catalogue import", "kb_version": preview["kb_version"], "impact_acknowledged": "true"}
        applied = await ok(admin.post("/api/admin/kb/import", files=files, data=form), 201)
        assert await version(s) == applied["kb_version"] != before
        assert (await s.app.state.db.fetch_one("SELECT revision FROM kb_revision"))["revision"] == revision + 1
        entry = await ok(admin.get("/api/kb/entries/interaction/CI001"))
        assert entry["origin"] == "admin" and applied["import_id"] in entry["history"][0]["reason"]
        assert "CI001" in await screened_refs(s, [("Newdol", "10 mg"), ("Glucophage", "500 mg")])

        [listed] = await ok(admin.get("/api/admin/kb/imports"))
        assert listed["import_id"] == applied["import_id"] and listed["counts"]["add"] == 2
        log = (await admin.get("/api/admin/audit", params={"action": "kb."})).json()
        assert sum(e["action"] == "kb.entry.added" for e in log) == 2
        assert sum(e["action"] == "kb.import.applied" for e in log) == 1

        # The same files again: the preview shows nothing to do, and applying it is refused.
        again = await ok(admin.post("/api/admin/kb/import/preview", files=files))
        assert again["counts"] == {"add": 0, "replace": 0, "unchanged": 2}
        nothing = await admin.post("/api/admin/kb/import", files=files,
                                   data={**form, "kb_version": again["kb_version"]})
        assert nothing.status_code == 422


async def test_an_import_is_all_or_nothing_and_not_applied_to_a_changed_knowledge_base(settings):
    async with running(settings) as s:
        admin = await s.login("admin", "admin-pw-123")
        before = await version(s)
        bad = csv_files(drugs=DRUG_CSV, interactions=RULE_CSV.replace("Metformin", "Nosuchdrug"))
        preview = await ok(admin.post("/api/admin/kb/import/preview", files=bad))
        assert not preview["ok"] and preview["errors"][0]["line"] == 2
        refused = await admin.post("/api/admin/kb/import", files=bad,
                                   data={"reason": "Should fail", "kb_version": before})
        assert refused.status_code == 422 and refused.json()["detail"]["problems"]
        assert await version(s) == before

        files = csv_files(drugs=DRUG_CSV)
        preview = await ok(admin.post("/api/admin/kb/import/preview", files=files))
        await ok(admin.post("/api/admin/kb/entries", json={
            "kind": "drug", "reason": "Added meanwhile",
            "body": {**NEW_DRUG, "brand_names": ["Elsewhere"], "active_ingredients": "Elsedrug"}}), 201)
        stale = await admin.post("/api/admin/kb/import", files=files,
                                 data={"reason": "Old preview", "kb_version": preview["kb_version"]})
        assert stale.status_code == 409 and "changed" in stale.text
        assert await ok(admin.get("/api/admin/kb/imports")) == []


async def test_an_import_that_changes_screening_must_be_acknowledged(settings):
    async with running(settings) as s:
        admin = await s.login("admin", "admin-pw-123")
        rows = s.app.state.knowledge.snapshot.kb.interactions
        text = "rule_id,drug_a,drug_b,severity,mechanism_effect,recommended_action,source\n" + "".join(
            f"{r.rule_id},{r.side_a.label},{r.side_b.label},moderate,Synthetic change,Monitor closely,Synthetic test\n"
            for r in rows)
        files = csv_files(interactions=text)
        preview = await ok(admin.post("/api/admin/kb/import/preview", files=files))
        assert preview["impact"]["changed_cases"]
        form = {"reason": "Downgrade everything", "kb_version": preview["kb_version"]}
        refused = await admin.post("/api/admin/kb/import", files=files, data=form)
        assert refused.status_code == 409 and refused.json()["detail"]["impact"]["changed_cases"]
        assert await version(s) == preview["kb_version"]
        await ok(admin.post("/api/admin/kb/import", files=files, data={**form, "impact_acknowledged": "true"}), 201)
