"""Identity, organisations, consent and administration, through the API and a real Postgres."""

from __future__ import annotations

import os

import pytest

from apihelp import DEMO_DOMAIN, Session, confirm_as_read, create_typed, running
from pharmalens.store.seed import demo_nic

pytestmark = [pytest.mark.db, pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")]

OWNER_PASSWORD = "owner-password-1"


async def register_pharmacy(s: Session, email: str, name: str = "Galle Road Pharmacy") -> tuple[str, str]:
    """Register a pharmacy whose owner is a pharmacist; returns (organisation_id, licence_id)."""
    response = await s.anonymous.post("/api/organisations/register", data={
        "organisation_kind": "pharmacy", "organisation_name": name, "licence_number": "NMRA-PH-2231",
        "owner_name": "Nadeesha Owner", "email": email, "password": OWNER_PASSWORD,
        "professional_kind": "pharmacist", "professional_number": "SLPC-4410",
    }, files={"licence_document": ("licence.pdf", b"%PDF-1.4 synthetic licence", "application/pdf")})
    assert response.status_code == 201, response.text
    organisation_id = response.json()["organisation_id"]
    code = await s.code_for(email)
    assert (await s.anonymous.post("/api/auth/verify-email", json={"email": email, "code": code})).status_code == 200
    pending = (await (await s.login("admin", "admin-pw-123")).get("/api/admin/registrations")).json()
    licence_id = next(l["licence_id"] for l in pending["licences"] if l["email"] == email)
    return organisation_id, licence_id


async def verified_pharmacy(s: Session, email: str, name: str = "Galle Road Pharmacy"):
    """A registered pharmacy approved by an admin, and its owner's signed-in client."""
    organisation_id, licence_id = await register_pharmacy(s, email, name)
    admin = await s.login("admin", "admin-pw-123")
    assert (await admin.post(f"/api/admin/organisations/{organisation_id}/review", json={"action": "approve"})).status_code == 200
    assert (await admin.post(f"/api/admin/licences/{licence_id}/review", json={"action": "approve"})).status_code == 200
    return organisation_id, await s.login(email, OWNER_PASSWORD)


def comparable(reply: dict) -> dict:
    return {k: v for k, v in reply.items() if k not in ("request_id", "expires_at", "created_at")}


async def test_pharmacy_registration_needs_admin_approval_and_suspension_applies_at_once(settings):
    async with running(settings) as s:
        organisation_id, licence_id = await register_pharmacy(s, "owner1@pharmacy.test")
        owner = await s.login("owner1@pharmacy.test", OWNER_PASSWORD)
        assert (await owner.get("/api/organisations/current")).json()["organisation"]["status"] == "pending"
        refused = await owner.post("/api/consent", json={"nic": demo_nic("pt_f005")})
        assert refused.status_code == 403 and "not been verified" in refused.text
        # The owner can build the team while waiting for review.
        added = await owner.post("/api/organisations/current/members",
                                 json={"email": "early@pharmacy.test", "display_name": "Early Hire", "roles": ["staff"]})
        assert added.status_code == 201

        staff_admin = await s.login("staff", "staff-pw")
        assert (await staff_admin.get("/api/admin/registrations")).status_code == 403
        admin = await s.login("admin", "admin-pw-123")
        rejected = await admin.post(f"/api/admin/organisations/{organisation_id}/review", json={"action": "reject"})
        assert rejected.status_code == 422  # a reason is required
        assert (await admin.post(f"/api/admin/organisations/{organisation_id}/review", json={"action": "approve"})).status_code == 200

        # A pharmacist whose own registration is unverified cannot ask for patient records yet.
        assert (await owner.get("/api/auth/me")).json()["licence_verified"] is False
        unlicensed = await owner.post("/api/consent", json={"nic": demo_nic("pt_f005")})
        assert unlicensed.status_code == 403 and "registration has not been verified" in unlicensed.text
        assert (await admin.post(f"/api/admin/licences/{licence_id}/review", json={"action": "approve"})).status_code == 200
        assert (await owner.get("/api/auth/me")).json()["licence_verified"] is True
        assert (await owner.post("/api/consent", json={"nic": demo_nic("pt_f005")})).status_code == 201

        suspended = await admin.post(f"/api/admin/organisations/{organisation_id}/review",
                                     json={"action": "suspend", "reason": "Licence under investigation"})
        assert suspended.status_code == 200
        blocked = await owner.get("/api/prescriptions")
        assert blocked.status_code == 403 and "suspended" in blocked.text
        assert "suspended" in (await s.outbox())[-1].body


async def test_consent_by_code_lets_a_new_pharmacy_screen_against_the_record(settings):
    async with running(settings) as s:
        _, owner = await verified_pharmacy(s, "owner2@pharmacy.test")
        # The demo patient (pt_f005) has an account, so the request reaches their email.
        created = await owner.post("/api/consent", json={"nic": demo_nic("pt_f005")})
        assert created.status_code == 201 and created.json()["status"] == "pending"
        request_id = created.json()["request_id"]

        # Without approval, starting a review against the request is refused.
        pending = await owner.post("/api/prescriptions", data={"consent_request_id": request_id, "items": "[]"})
        assert pending.status_code == 409

        code = await s.code_for(f"patient@{DEMO_DOMAIN}")
        assert "Galle Road Pharmacy" in (await s.outbox())[-1].body
        wrong = await owner.post(f"/api/consent/{request_id}/otp", json={"code": "000000" if code != "000000" else "111111"})
        assert wrong.status_code == 422
        approved = await owner.post(f"/api/consent/{request_id}/otp", json={"code": code})
        assert approved.status_code == 200, approved.text
        assert approved.json()["status"] == "approved" and approved.json()["patient"]["name"] == "Ruwan Jayasinghe"
        assert (await owner.post(f"/api/consent/{request_id}/otp", json={"code": code})).status_code == 409  # single use
        assert "can now see your allergies, current medicines and medical history" in (await s.outbox())[-1].body

        pid = await create_typed(owner, None, [{"drug_name": "Panadol", "strength": "500 mg", "dose": "2",
                                                "frequency": "TDS"}], consent_request_id=request_id)
        detail = await s.wait_for(pid, "awaiting_decision", client=owner)
        assert detail["patient"]["access"] == "granted" and detail["patient"]["allergies"] == []
        assert detail["prescription"]["patient_name"] == "Ruwan Jayasinghe"

        # The patient sees who read their record.
        patient = await s.login("patient", "patient-pw-123")
        log = (await patient.get("/api/me/access-log")).json()
        assert any(e["action"] == "patient.read" and e["organisation_name"] == "Galle Road Pharmacy" for e in log)


async def test_a_nic_lookup_does_not_reveal_whether_the_person_is_registered(settings):
    async with running(settings) as s:
        _, owner = await verified_pharmacy(s, "owner3@pharmacy.test")
        registered = (await owner.post("/api/consent", json={"nic": demo_nic("pt_f005")})).json()
        unknown = (await owner.post("/api/consent", json={"nic": "200099988877"})).json()
        assert comparable(registered) == comparable(unknown)
        for reply in (registered, unknown):
            status = (await owner.get(f"/api/consent/{reply['request_id']}")).json()
            assert status["status"] == "pending" and status["code_attempts_left"] == 5
        outcomes = {}
        for reply in (registered, unknown):
            answers = [await owner.post(f"/api/consent/{reply['request_id']}/otp", json={"code": "999999"})
                       for _ in range(5)]
            outcomes[reply["request_id"]] = [(a.status_code, a.json()["detail"]) for a in answers]
            assert (await owner.get(f"/api/consent/{reply['request_id']}")).json()["status"] == "locked"
        assert outcomes[registered["request_id"]] == outcomes[unknown["request_id"]]
        assert (await owner.post("/api/consent", json={"nic": "12345"})).status_code == 422

        # The pharmacy's own audit view does not say which NIC matched either.
        consent_rows = [r for r in (await owner.get("/api/audit")).json() if r["action"].startswith("consent.")]
        assert consent_rows and all(r["patient_id"] is None for r in consent_rows)
        assert all("matched" not in (r["after"] or {}) and "outcome" not in (r["after"] or {}) for r in consent_rows)
        by_request = {}
        for row in consent_rows:
            key = (row["after"] or {}).get("request_id")
            by_request.setdefault(key, []).append((row["action"], {k: v for k, v in (row["after"] or {}).items()
                                                                   if k != "request_id"}))
        assert by_request[registered["request_id"]] == by_request[unknown["request_id"]]


async def test_new_requests_cannot_be_used_to_keep_guessing_a_code(settings):
    settings = settings.model_copy(update={"consent_code_failures_per_nic_day": 6, "consent_requests_per_nic_day": 50})
    async with running(settings) as s:
        _, owner = await verified_pharmacy(s, "owner7@pharmacy.test")
        nic = "200011122233"  # unregistered: the limit must behave the same as for a real patient
        first = (await owner.post("/api/consent", json={"nic": nic})).json()["request_id"]
        for _ in range(5):
            await owner.post(f"/api/consent/{first}/otp", json={"code": "999999"})
        second = (await owner.post("/api/consent", json={"nic": nic})).json()["request_id"]
        assert (await owner.post(f"/api/consent/{second}/otp", json={"code": "999999"})).status_code == 422
        capped = await owner.post(f"/api/consent/{second}/otp", json={"code": "999999"})
        assert capped.status_code == 429 and "approve in the PharmaLens app" in capped.text
        # New requests are still possible (the patient can approve them in the app); codes are not.
        third = await owner.post("/api/consent", json={"nic": "2000 1112 2233"})
        assert third.status_code == 201
        assert (await owner.post(f"/api/consent/{third.json()['request_id']}/otp", json={"code": "123456"})).status_code == 429


async def test_a_rejected_licence_upload_leaves_nothing_behind(settings):
    async with running(settings) as s:
        form = {"organisation_kind": "pharmacy", "organisation_name": "Retry Pharmacy", "licence_number": "NMRA-1",
                "owner_name": "Retry Owner", "email": "retry@pharmacy.test", "password": OWNER_PASSWORD,
                "professional_kind": "pharmacist", "professional_number": "SLPC-1"}
        bad = await s.anonymous.post("/api/organisations/register", data=form,
                                     files={"licence_document": ("licence.txt", b"not a document", "text/plain")})
        assert bad.status_code == 422 and "PDF, PNG or JPEG" in bad.text
        retry = await s.anonymous.post("/api/organisations/register", data=form,
                                       files={"licence_document": ("licence.pdf", b"%PDF-1.4 ok", "application/pdf")})
        assert retry.status_code == 201, retry.text


async def test_a_registration_counts_only_for_its_own_kind(settings):
    async with running(settings) as s:
        # The demo doctor is made a pharmacist in a pharmacy: their doctor registration does not let them decide.
        await s.app.state.db.execute(
            "INSERT INTO memberships (account_id, organisation_id, roles, status) "
            "VALUES ('doctor', 'org_demo_pharmacy', ARRAY['pharmacist'], 'active')")
        doctor = s.client()
        await doctor.post("/api/auth/login", json={"identifier": "doctor", "password": "doctor-pw-123",
                                                   "organisation_id": "org_demo_pharmacy"})
        me = (await doctor.get("/api/auth/me")).json()
        assert me["organisation"]["organisation_id"] == "org_demo_pharmacy" and me["licence_verified"] is False
        pid = await create_typed(s.staff, "pt_f005", [{"drug_name": "Panadol", "strength": "500 mg", "dose": "2",
                                                       "frequency": "TDS"}])
        await s.wait_for(pid, "awaiting_decision")
        refused = await doctor.post(f"/api/prescriptions/{pid}/decision", json={"action": "approve"})
        assert refused.status_code == 403
        assert (await doctor.post("/api/consent", json={"nic": demo_nic("pt_f005")})).status_code == 403
        # They can submit a pharmacist registration for review.
        submitted = await doctor.post("/api/organisations/current/licence", data={"kind": "pharmacist", "number": "SLPC-77"})
        assert submitted.status_code == 201
        assert (await doctor.post("/api/organisations/current/licence", data={"kind": "doctor", "number": "x1"})).status_code == 422


async def test_a_counter_report_adds_to_the_record_but_never_replaces_it(settings):
    async with running(settings) as s:
        # pt_f005's record says "no known allergies". At the counter the patient mentions penicillin.
        pid = await create_typed(s.staff, "pt_f005", [{"drug_name": "Zentrolex", "strength": "10 mg"}])
        detail = await s.wait_for(pid, "awaiting_confirmation")
        payload = confirm_as_read(detail, allergies=[{"substance": "Penicillin"}])
        payload["items"][0].update(drug_name="Amoxil", strength="500 mg")
        assert (await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=payload)).status_code == 200
        detail = await s.wait_for(pid, "awaiting_decision")
        assert [f["rule_refs"] for f in detail["findings"]] == [["penicillin"]]
        actions = [e["action"] for e in (await s.staff.get(f"/api/prescriptions/{pid}/audit")).json()]
        assert "patient.allergies_reported" in actions and "record.entry_added" in actions
        # An added allergy only adds caution, so it is recorded, with the pharmacy as its source; the
        # "no known allergies" statement it contradicts is ended, not deleted.
        patient = await s.login("patient", "patient-pw-123")
        profile = (await patient.get("/api/me/profile")).json()
        assert profile["record"]["allergies"] == [{"substance": "Penicillin", "allergy_class": None, "reaction": None}]
        penicillin = next(e for e in profile["entries"] if e["kind"] == "allergy")
        assert (penicillin["source"], penicillin["origin"], penicillin["organisation_name"]) == \
            ("pharmacy", "counter_report", "Demo Pharmacy (synthetic)")
        statement = next(e for e in profile["entries"] if e["kind"] == "no_known_allergies")
        assert statement["status"] == "ended" and statement["superseded_by"] == penicillin["entry_id"]
        message = (await s.outbox())[-1]
        assert message.to == f"patient@{DEMO_DOMAIN}" and "1 allergy" in message.body
        assert "Penicillin" not in message.body  # no health details in email


async def test_expired_codes_and_grants_are_refused(settings):
    async with running(settings) as s:
        _, owner = await verified_pharmacy(s, "owner4@pharmacy.test")
        request_id = (await owner.post("/api/consent", json={"nic": demo_nic("pt_f005")})).json()["request_id"]
        code = await s.code_for(f"patient@{DEMO_DOMAIN}")
        db = s.app.state.db
        await db.execute("UPDATE otp_challenges SET expires_at = now() - interval '1 minute' "
                         "WHERE purpose = 'consent' AND subject_id = %s", (request_id,))
        expired = await owner.post(f"/api/consent/{request_id}/otp", json={"code": code})
        assert expired.status_code == 422 and "expired" in expired.text

        # A grant that has run out is not used: the review falls back to "unknown".
        request_id = (await owner.post("/api/consent", json={"nic": demo_nic("pt_f005")})).json()["request_id"]
        code = await s.code_for(f"patient@{DEMO_DOMAIN}")
        grant_id = (await owner.post(f"/api/consent/{request_id}/otp", json={"code": code})).json()["grant"]["grant_id"]
        await db.execute("UPDATE consent_grants SET expires_at = now() - interval '1 second' WHERE grant_id = %s",
                         (grant_id,))
        pid = await create_typed(owner, None, [{"drug_name": "Panadol", "strength": "500 mg", "dose": "2",
                                                "frequency": "TDS"}], consent_request_id=request_id)
        detail = await s.wait_for(pid, "awaiting_confirmation", client=owner)
        assert detail["patient"]["access"] == "no_consent" and detail["patient"]["allergies"] is None
        audit = (await owner.get(f"/api/prescriptions/{pid}/audit")).json()
        assert any(e["action"] == "patient.read_refused" for e in audit)


async def test_without_consent_the_review_runs_on_what_the_patient_says(settings):
    async with running(settings) as s:
        pid = await create_typed(s.staff, None, [{"drug_name": "Amoxil", "strength": "500 mg", "dose": "1",
                                                  "frequency": "TDS"}], patient_label="Walk-in, blue shirt")
        detail = await s.wait_for(pid, "awaiting_confirmation")
        assert detail["patient"]["access"] == "unidentified"
        assert {r["key"] for r in detail["prescription"]["context_requests"]} == {"allergies", "active_medications"}
        assert detail["prescription"]["patient_name"] == "Walk-in, blue shirt"
        payload = confirm_as_read(detail, allergies=[{"substance": "Penicillin"}], active_medications=[])
        assert (await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=payload)).status_code == 200
        detail = await s.wait_for(pid, "awaiting_decision")
        assert [f["rule_refs"] for f in detail["findings"]] == [["penicillin"]]
        actions = [e["action"] for e in (await s.staff.get(f"/api/prescriptions/{pid}/audit")).json()]
        assert "patient.allergies_reported" in actions and "record.entry_added" not in actions


async def test_organisations_cannot_see_each_others_prescriptions_or_patients(settings):
    async with running(settings) as s:
        demo_pid = await create_typed(s.staff, "pt_f005", [{"drug_name": "Panadol", "strength": "500 mg"}])
        _, other = await verified_pharmacy(s, "owner5@pharmacy.test")
        assert (await other.get(f"/api/prescriptions/{demo_pid}")).status_code == 404
        assert (await other.get(f"/api/prescriptions/{demo_pid}/audit")).status_code == 404
        assert all(r["prescription_id"] != demo_pid for r in (await other.get("/api/prescriptions")).json())
        no_grant = await other.post("/api/prescriptions", data={"patient_id": "pt_f001", "items": "[]"})
        assert no_grant.status_code == 404 and "No consent" in no_grant.text
        assert (await other.get("/api/consent/demo/patients")).status_code == 404
        assert len((await s.staff.get("/api/consent/demo/patients")).json()) >= 12


async def test_patient_approves_a_doctor_in_the_app_then_revokes(settings):
    async with running(settings) as s:
        doctor = await s.login("doctor", "doctor-pw-123")
        asked = await doctor.post("/api/consent", json={"nic": demo_nic("pt_f005"), "purpose": "consult",
                                                        "scope": ["allergies", "active_medications", "vitals"],
                                                        "duration_hours": 72})
        assert asked.status_code == 201, asked.text
        request_id = asked.json()["request_id"]
        assert (await s.staff.post("/api/consent", json={"nic": demo_nic("pt_f005"), "purpose": "consult"})).status_code == 403

        tokens = (await s.anonymous.post("/api/auth/token", json={"identifier": "patient", "password": "patient-pw-123"})).json()
        app = s.client(headers={"Authorization": f"Bearer {tokens['access_token']}"})
        pending = {p["request_id"]: p for p in (await app.get("/api/me/consent/requests")).json()}
        assert pending[request_id]["organisation_name"].startswith("Demo Clinic")
        assert pending[request_id]["requester_name"] == "Dr. Demo (synthetic)"
        widened = await app.post(f"/api/me/consent/requests/{request_id}/approve", json={"scope": ["history"]})
        assert widened.status_code == 422
        approved = await app.post(f"/api/me/consent/requests/{request_id}/approve", json={"scope": ["allergies"]})
        assert approved.status_code == 200 and approved.json()["scope"] == ["allergies"]
        status = (await doctor.get(f"/api/consent/{request_id}")).json()
        assert status["status"] == "approved" and status["grant"]["scope"] == ["allergies"]

        grants = (await app.get("/api/me/consent/grants")).json()
        clinic_grant = next(g for g in grants if g["organisation_name"].startswith("Demo Clinic"))
        assert (await app.post(f"/api/me/consent/grants/{clinic_grant['grant_id']}/revoke")).status_code == 200
        assert not next(g for g in (await app.get("/api/me/consent/grants")).json()
                        if g["grant_id"] == clinic_grant["grant_id"])["live"]
        assert (await app.get("/api/me/profile")).json()["nic_masked"].endswith(demo_nic("pt_f005")[-4:])
        assert (await app.get("/api/prescriptions")).status_code == 403  # a patient is not a pharmacy


async def test_patient_registration_reveals_nothing_and_needs_email_verification(settings):
    async with running(settings) as s:
        body = {"email": "kasun@patients.test", "password": "kasun-password", "display_name": "Kasun Perera",
                "nic": "199512345671", "date_of_birth": "1995-04-02", "sex": "M"}
        first = await s.anonymous.post("/api/auth/register", json=body)
        assert first.status_code == 202
        blocked = await s.anonymous.post("/api/auth/login", json={"identifier": body["email"], "password": body["password"]})
        assert blocked.status_code == 403 and "Verify" in blocked.text
        code = await s.code_for(body["email"])
        assert (await s.anonymous.post("/api/auth/verify-email", json={"email": body["email"], "code": code})).status_code == 200
        patient = await s.login(body["email"], body["password"])
        record = (await patient.get("/api/me/profile")).json()["record"]
        assert record["allergies"] is None and record["age"] >= 30  # new records start as "not known"

        # The same NIC again, with another email: same reply, no second account, an explanation by email.
        again = await s.anonymous.post("/api/auth/register", json={**body, "email": "someone@else.test"})
        assert again.status_code == 202 and again.json() == first.json()
        assert "No new account was created" in (await s.outbox())[-1].body
        assert (await s.anonymous.post("/api/auth/register", json={**body, "nic": "123"})).status_code == 422


async def test_admin_sign_in_needs_a_code_and_opening_a_record_needs_a_reason(settings):
    async with running(settings) as s:
        client = s.client()
        first = (await client.post("/api/auth/login", json={"identifier": "admin", "password": "admin-pw-123"})).json()
        assert first["mfa_required"] is True
        assert (await client.get("/api/admin/overview")).status_code == 401
        bad = await client.post("/api/auth/mfa", json={"challenge_id": first["challenge_id"], "code": "000000"})
        assert bad.status_code == 422
        code = await s.code_for(f"admin@{DEMO_DOMAIN}")
        assert (await client.post("/api/auth/mfa", json={"challenge_id": first["challenge_id"], "code": code})).status_code == 200
        assert (await client.get("/api/admin/overview")).json()["organisations_verified"] >= 2
        assert (await client.get("/api/prescriptions")).status_code == 403  # admins do not see clinical work

        assert (await client.post("/api/admin/patients/pt_f005/open", json={"reason": "curious"})).status_code == 422
        opened = await client.post("/api/admin/patients/pt_f005/open",
                                   json={"reason": "Patient complaint ticket 4411: wrong allergy shown"})
        assert opened.status_code == 200 and opened.json()["record"]["patient_id"] == "pt_f005"
        assert "administrator opened your record" in (await s.outbox())[-1].subject
        audit = (await client.get("/api/admin/audit", params={"patient_id": "pt_f005", "action": "patient.admin"})).json()
        assert audit[0]["action"] == "patient.admin_opened" and "4411" in audit[0]["note"]
        assert (await client.post("/api/admin/accounts/admin/status", json={"action": "suspend", "reason": "x"})).status_code == 422

        # Suspending an account signs it out everywhere at once.
        staff = await s.login("staff", "staff-pw")
        assert (await client.post("/api/admin/accounts/staff/status",
                                  json={"action": "suspend", "reason": "Lost device"})).status_code == 200
        assert (await staff.get("/api/prescriptions")).status_code == 401
        assert (await client.post("/api/admin/accounts/staff/status", json={"action": "reinstate"})).status_code == 200


async def test_refresh_tokens_rotate_and_reuse_ends_the_session(settings):
    async with running(settings) as s:
        first = (await s.anonymous.post("/api/auth/token", json={"identifier": "pharmacist", "password": "pharm-pw"})).json()
        app = s.client(headers={"Authorization": f"Bearer {first['access_token']}"})
        assert (await app.get("/api/prescriptions")).status_code == 200
        second = (await s.anonymous.post("/api/auth/refresh", json={"refresh_token": first["refresh_token"]})).json()
        assert second["refresh_token"] != first["refresh_token"]
        # The old refresh token used again looks stolen: the whole family is signed out.
        assert (await s.anonymous.post("/api/auth/refresh", json={"refresh_token": first["refresh_token"]})).status_code == 401
        assert (await s.anonymous.post("/api/auth/refresh", json={"refresh_token": second["refresh_token"]})).status_code == 401
        # A bearer token is not accepted as a cookie and vice versa.
        assert (await s.client(cookies={"pl_session": first["access_token"]}).get("/api/prescriptions")).status_code == 401
        assert (await s.anonymous.post("/api/auth/token", json={"identifier": "admin", "password": "admin-pw-123"})).status_code == 403


async def test_owner_invites_a_member_who_sets_a_password(settings):
    async with running(settings) as s:
        organisation_id, owner = await verified_pharmacy(s, "owner6@pharmacy.test")
        added = await owner.post("/api/organisations/current/members",
                                 json={"email": "counter@pharmacy.test", "display_name": "Counter Person", "roles": ["staff"]})
        assert added.status_code == 201 and added.json()["invited"] is True
        assert (await s.staff.get("/api/organisations/current/members")).status_code == 403  # not an owner
        code = await s.code_for("counter@pharmacy.test")
        assert (await s.anonymous.post("/api/auth/accept-invite", json={
            "email": "counter@pharmacy.test", "code": code, "password": "short"})).status_code == 422
        assert (await s.anonymous.post("/api/auth/accept-invite", json={
            "email": "counter@pharmacy.test", "code": code, "password": "counter-password"})).status_code == 200
        member = await s.login("counter@pharmacy.test", "counter-password")
        me = (await member.get("/api/auth/me")).json()
        assert me["organisation"]["organisation_id"] == organisation_id and me["roles"] == ["staff"]
        members = (await owner.get("/api/organisations/current/members")).json()
        assert {m["email"] for m in members} == {"owner6@pharmacy.test", "counter@pharmacy.test"}
