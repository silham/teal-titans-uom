"""End-to-end API tests through the real graph and a real Postgres.

Skipped unless DATABASE_URL points at a reachable server; a scratch database
(`pharmalens_test`) is dropped and recreated for the session.
"""

from __future__ import annotations

import asyncio
import io
import json
import os
from contextlib import asynccontextmanager

import httpx
import psycopg
import pytest
from PIL import Image

from conftest import DATA_DIR
from pharmalens.api.app import create_app
from pharmalens.config import Settings

BASE_URL = os.environ.get("DATABASE_URL", "")
pytestmark = [pytest.mark.db, pytest.mark.skipif(not BASE_URL, reason="DATABASE_URL not set")]

FIXTURE_IMAGES = DATA_DIR / "fixtures" / "prescriptions"


@pytest.fixture(scope="session")
def test_database_url() -> str:
    root, _, _name = BASE_URL.rpartition("/")
    try:
        with psycopg.connect(BASE_URL, autocommit=True, connect_timeout=5) as conn:
            conn.execute("DROP DATABASE IF EXISTS pharmalens_test WITH (FORCE)")
            conn.execute("CREATE DATABASE pharmalens_test")
    except psycopg.OperationalError as exc:
        pytest.skip(f"Postgres not reachable: {exc}")
    return f"{root}/pharmalens_test"


@pytest.fixture
def settings(test_database_url, tmp_path) -> Settings:
    return Settings(
        database_url=test_database_url,
        pharmalens_data_dir=DATA_DIR,
        pharmalens_upload_dir=tmp_path / "uploads",
        extractor_provider="mock",
        demo_staff_password="staff-pw",
        demo_pharmacist_password="pharm-pw",
        session_secret="test-secret-test-secret-test-secret",
    )


class Session:
    """The running app plus one signed-in client per role."""

    def __init__(self, app, staff: httpx.AsyncClient, pharmacist: httpx.AsyncClient, anonymous: httpx.AsyncClient):
        self.app, self.staff, self.pharmacist, self.anonymous = app, staff, pharmacist, anonymous

    async def wait_for(self, prescription_id: str, *statuses: str, timeout: float = 15.0) -> dict:
        deadline = asyncio.get_event_loop().time() + timeout
        while True:
            detail = (await self.staff.get(f"/api/prescriptions/{prescription_id}")).json()
            status = detail["prescription"]["status"]
            if status in statuses:
                return detail
            if status == "failed":
                raise AssertionError(f"run failed: {detail['prescription']['error']}")
            if asyncio.get_event_loop().time() > deadline:
                raise AssertionError(f"still '{status}', expected one of {statuses}")
            await asyncio.sleep(0.05)


@asynccontextmanager
async def running(settings: Settings):
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as staff, \
                httpx.AsyncClient(transport=transport, base_url="http://test") as pharmacist, \
                httpx.AsyncClient(transport=transport, base_url="http://test") as anonymous:
            assert (await staff.post("/api/auth/login", json={"username": "staff", "password": "staff-pw"})).status_code == 200
            assert (await pharmacist.post("/api/auth/login", json={"username": "pharmacist", "password": "pharm-pw"})).status_code == 200
            yield Session(app, staff, pharmacist, anonymous)


def confirm_as_read(detail: dict, **overrides) -> dict:
    """A confirmation payload that accepts every extracted value unchanged."""
    items = []
    for item in detail["items"]:
        source = item["confirmed"] or item["extracted"]
        line = {"line_no": item["line_no"]}
        for name in ("drug_name", "strength", "form", "dose", "frequency", "duration"):
            line[name] = source[name]["value"]
        items.append(line)
    return {"items": items, **overrides}


async def create_typed(client: httpx.AsyncClient, patient_id: str, lines: list[dict]) -> str:
    response = await client.post("/api/prescriptions", data={"patient_id": patient_id, "items": json.dumps(lines)})
    assert response.status_code == 201, response.text
    return response.json()["prescription_id"]


async def create_image(client: httpx.AsyncClient, patient_id: str, data: bytes) -> str:
    response = await client.post(
        "/api/prescriptions", data={"patient_id": patient_id}, files={"image": ("rx.png", data, "image/png")}
    )
    assert response.status_code == 201, response.text
    return response.json()["prescription_id"]


async def test_demo_case_from_image_to_override(settings):
    async with running(settings) as s:
        assert (await s.anonymous.get("/healthz")).json()["status"] == "ok"
        pid = await create_image(s.staff, "pt_f001", (FIXTURE_IMAGES / "rx_f001.png").read_bytes())

        # Pause 1: staff confirm the reading. Drug name and strength are always flagged.
        detail = await s.wait_for(pid, "awaiting_confirmation")
        line = detail["items"][0]["extracted"]
        assert line["drug_name"]["value"] == "Amoxil" and line["drug_name"]["raw_text"] == "Amoxil"
        assert "always_confirm_drug" in line["drug_name"]["review_reasons"]
        assert "always_confirm_strength" in line["strength"]["review_reasons"]
        assert line["strength"]["raw_text"] == "500mg"
        assert len(detail["items"][0]["bbox"]) == 4
        assert detail["items"][0]["reconciled"]["subject"] == "Amoxicillin"
        assert detail["can"] == {"confirm": True, "decide": False}
        image = await s.staff.get(f"/api/prescriptions/{pid}/image")
        assert image.status_code == 200 and image.headers["content-type"] == "image/png"

        # A decision is not possible yet, and never by staff.
        assert (await s.pharmacist.post(f"/api/prescriptions/{pid}/decision", json={"action": "approve"})).status_code == 409
        assert (await s.staff.post(f"/api/prescriptions/{pid}/decision", json={"action": "approve"})).status_code == 403

        assert (await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=confirm_as_read(detail))).status_code == 200

        # Pause 2: one major allergy alert with rule, prescription and patient evidence.
        detail = await s.wait_for(pid, "awaiting_decision")
        assert detail["prescription"]["outcome"] == "alert"
        assert len(detail["findings"]) == 1
        finding = detail["findings"][0]
        assert (finding["type"], finding["severity"], finding["rule_refs"]) == ("allergy", "major", ["penicillin"])
        assert finding["sources"] and {e["kind"] for e in finding["evidence"]} == {"rule", "prescription_line", "patient_record"}
        line_evidence = next(e for e in finding["evidence"] if e["kind"] == "prescription_line")
        assert line_evidence["bbox"] == detail["items"][0]["bbox"]
        assert [step["agent"] for step in detail["prescription"]["trace"]][0] == "Prescription Understanding"
        assert {step["agent"] for step in detail["prescription"]["trace"]} == {
            "Prescription Understanding", "Medication Identity", "Patient Context", "Clinical Evidence", "Review Orchestrator",
        }

        # The pharmacist cannot simply approve a major alert, nor override it without a reason.
        url = f"/api/prescriptions/{pid}/decision"
        refused = await s.pharmacist.post(url, json={"action": "approve"})
        assert refused.status_code == 422 and "major or contraindicated" in refused.text
        assert (await s.pharmacist.post(url, json={"action": "override"})).status_code == 422
        other = {"action": "override", "overrides": [{"finding_id": "f1", "reason_code": "other"}]}
        assert (await s.pharmacist.post(url, json=other)).status_code == 422
        assert (await s.wait_for(pid, "awaiting_decision"))["findings"][0]["resolution"] is None

        accepted = await s.pharmacist.post(url, json={
            "action": "override", "note": "Spoke to Dr. Perera.",
            "overrides": [{"finding_id": "f1", "reason_code": "prescriber_confirmed", "note": "Previous reaction was mild; course to continue."}],
        })
        assert accepted.status_code == 200 and accepted.json()["status"] == "approved_with_override"
        detail = await s.wait_for(pid, "approved_with_override")
        assert detail["findings"][0]["resolution"] == "overridden"
        assert detail["findings"][0]["override_reason"] == "prescriber_confirmed"
        assert detail["prescription"]["decision"]["by"] == "pharmacist"
        assert (await s.pharmacist.post(url, json={"action": "approve"})).status_code == 409

        # The audit trail names who did what, in order, and cannot be rewritten.
        audit = (await s.pharmacist.get(f"/api/prescriptions/{pid}/audit")).json()
        actions = [(e["action"], e["actor_id"]) for e in audit]
        assert actions == [
            ("prescription.created", "staff"),
            ("extraction.completed", "system"),
            ("confirmation.requested", "system"),
            ("extraction.confirmed", "staff"),
            ("review.requested", "system"),
            ("finding.overridden", "pharmacist"),
            ("decision.override", "pharmacist"),
        ]
        assert audit[-2]["reason_code"] == "prescriber_confirmed"
        with pytest.raises(psycopg.errors.RaiseException):
            await s.app.state.db.execute("UPDATE audit_log SET actor_id = 'someone-else'")
        with pytest.raises(psycopg.errors.RaiseException):
            await s.app.state.db.execute("DELETE FROM audit_log")
        assert (await s.staff.get("/api/audit")).status_code == 403


async def test_clean_typed_entry_skips_confirmation_and_is_approved(settings):
    async with running(settings) as s:
        pid = await create_typed(s.pharmacist, "pt_f005", [
            {"drug_name": "Panadol", "strength": "500 mg", "dose": "2", "frequency": "TDS", "duration": "3 days"},
        ])
        detail = await s.wait_for(pid, "awaiting_decision")
        assert detail["prescription"]["outcome"] == "no_alert" and detail["findings"] == []
        assert not any(e["action"] == "confirmation.requested"
                       for e in (await s.staff.get(f"/api/prescriptions/{pid}/audit")).json())
        response = await s.pharmacist.post(f"/api/prescriptions/{pid}/decision", json={"action": "approve"})
        assert response.json()["status"] == "approved"


async def test_missing_allergy_record_is_requested_then_used(settings):
    async with running(settings) as s:
        pid = await create_typed(s.staff, "pt_f006", [
            {"drug_name": "Amoxil", "strength": "500 mg", "dose": "1", "frequency": "TDS"},
        ])
        detail = await s.wait_for(pid, "awaiting_confirmation")
        assert [r["key"] for r in detail["prescription"]["context_requests"]] == ["allergies"]
        assert detail["patient"]["allergies"] is None

        payload = confirm_as_read(detail, allergies=[{"substance": "Penicillin", "reaction": "rash"}])
        assert (await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=payload)).status_code == 200
        detail = await s.wait_for(pid, "awaiting_decision")
        assert detail["patient"]["allergies"][0]["substance"] == "Penicillin"
        assert [f["rule_refs"] for f in detail["findings"]] == [["penicillin"]]
        audit = (await s.staff.get(f"/api/prescriptions/{pid}/audit")).json()
        assert any(e["action"] == "patient.allergies_recorded" and e["actor_id"] == "staff" for e in audit)


async def test_still_unknown_context_ends_as_requires_review(settings):
    async with running(settings) as s:
        pid = await create_typed(s.staff, "pt_f007", [
            {"drug_name": "Norvasc", "strength": "5 mg", "dose": "1", "frequency": "BD"},
        ])
        detail = await s.wait_for(pid, "awaiting_confirmation")
        await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=confirm_as_read(detail))
        detail = await s.wait_for(pid, "awaiting_decision")
        assert detail["prescription"]["outcome"] == "requires_review"
        assert [f["rule_refs"] for f in detail["findings"]] == [["MC002"]]
        response = await s.pharmacist.post(f"/api/prescriptions/{pid}/decision",
                                           json={"action": "escalate", "note": "Medication history needed."})
        assert response.json()["status"] == "escalated"


async def test_corrected_name_that_still_fails_is_asked_once_more(settings):
    async with running(settings) as s:
        pid = await create_typed(s.staff, "pt_f005", [
            {"drug_name": "Zentrolex", "strength": "10 mg", "dose": "1", "frequency": "BD"},
        ])
        detail = await s.wait_for(pid, "awaiting_confirmation")
        assert "not_in_catalogue" in detail["items"][0]["extracted"]["drug_name"]["review_reasons"]

        payload = confirm_as_read(detail)
        payload["items"][0]["drug_name"] = "Zentrolexa"
        await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=payload)
        await s.app.state.runner.wait(pid)
        detail = await s.wait_for(pid, "awaiting_confirmation")
        assert "still not in the verified catalogue" in detail["prescription"]["confirmation_note"]
        assert detail["items"][0]["extracted"]["drug_name"]["value"] == "Zentrolex"  # as first read
        assert detail["items"][0]["confirmed"]["drug_name"]["value"] == "Zentrolexa"

        await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=confirm_as_read(detail))
        detail = await s.wait_for(pid, "awaiting_decision")
        assert detail["prescription"]["outcome"] == "requires_review"
        assert [f["rule_refs"] for f in detail["findings"]] == [["MC003"]]
        audit = (await s.staff.get(f"/api/prescriptions/{pid}/audit")).json()
        corrected = [e for e in audit if e["action"] == "extraction.corrected"]
        assert corrected and corrected[0]["before"]["value"] == "Zentrolex" and corrected[0]["after"]["value"] == "Zentrolexa"


async def test_correcting_a_misread_name_changes_the_findings(settings):
    async with running(settings) as s:
        pid = await create_typed(s.staff, "pt_f002", [  # patient on warfarin
            {"drug_name": "Brufn", "strength": "400 mg", "dose": "1", "frequency": "TDS"},
        ])
        detail = await s.wait_for(pid, "awaiting_confirmation")
        reconciled = detail["items"][0]["reconciled"]
        assert reconciled["match"] != "exact" and reconciled["candidates"]
        payload = confirm_as_read(detail)
        payload["items"][0]["drug_name"] = "Brufen"
        await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=payload)
        detail = await s.wait_for(pid, "awaiting_decision")
        assert [f["rule_refs"] for f in detail["findings"]] == [["I001"]]


async def test_review_survives_an_api_restart_between_pauses(settings):
    async with running(settings) as s:
        pid = await create_image(s.staff, "pt_f002", (FIXTURE_IMAGES / "rx_f005.png").read_bytes())
        detail = await s.wait_for(pid, "awaiting_confirmation")
        payload = confirm_as_read(detail)
    async with running(settings) as s:  # a new process: nothing in memory
        assert (await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=payload)).status_code == 200
        detail = await s.wait_for(pid, "awaiting_decision")
        assert [f["rule_refs"] for f in detail["findings"]] == [["I001"]]
    async with running(settings) as s:
        response = await s.pharmacist.post(f"/api/prescriptions/{pid}/decision", json={"action": "escalate"})
        assert response.json()["status"] == "escalated"
        assert (await s.wait_for(pid, "escalated"))["findings"][0]["resolution"] == "escalated"


async def test_unrecognised_image_falls_back_to_manual_entry(settings):
    buffer = io.BytesIO()
    Image.new("RGB", (400, 300), (200, 210, 220)).save(buffer, format="PNG")
    async with running(settings) as s:
        pid = await create_image(s.staff, "pt_f005", buffer.getvalue())
        detail = await s.wait_for(pid, "awaiting_confirmation")
        assert detail["items"] == []
        assert "by hand" in detail["prescription"]["extraction"]["unreadable_regions"][0]
        payload = {"items": [{"line_no": 1, "drug_name": "Brufen", "strength": "400 mg", "dose": "1", "frequency": "TDS"},
                             {"line_no": 2, "drug_name": "Voltaren", "strength": "50 mg", "dose": "1", "frequency": "BD"}]}
        assert (await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=payload)).status_code == 200
        detail = await s.wait_for(pid, "awaiting_decision")
        assert [f["rule_refs"] for f in detail["findings"]] == [["DUP003"]]
        assert len(detail["items"]) == 2


async def test_requests_are_validated_and_authenticated(settings):
    async with running(settings) as s:
        assert (await s.anonymous.get("/api/prescriptions")).status_code == 401
        assert (await s.anonymous.post("/api/auth/login", json={"username": "staff", "password": "nope"})).status_code == 401
        assert (await s.staff.post("/api/prescriptions", data={"patient_id": "pt_f005"})).status_code == 422
        assert (await s.staff.post("/api/prescriptions", data={"patient_id": "nobody", "items": "[]"})).status_code == 404
        assert (await s.staff.post("/api/prescriptions", data={"patient_id": "pt_f005", "items": "[]"})).status_code == 422
        bad = await s.staff.post("/api/prescriptions", data={"patient_id": "pt_f005"},
                                 files={"image": ("x.png", b"not an image", "image/png")})
        assert bad.status_code == 422
        assert [d["catalogue_id"] for d in (await s.staff.get("/api/drugs", params={"q": "amox"})).json()][0] == "D003"
        assert len((await s.staff.get("/api/patients")).json()) >= 12
        queue = (await s.staff.get("/api/prescriptions", params={"status": "awaiting_decision"})).json()
        assert all(row["status"] == "awaiting_decision" for row in queue)


async def test_fields_the_confirmer_did_not_send_are_left_as_read(settings, monkeypatch):
    """Route, timing, quantity and as-needed must survive a confirmation that omits them."""
    from pharmalens.contracts import ExtractedField, ExtractedItem, ExtractionOutput
    from pharmalens.extraction.base import ExtractionProvider
    from pharmalens.graph import nodes

    class Reader(ExtractionProvider):
        name, external = "mock", False

        async def extract(self, *, prescription_id, source_image, **_):
            return ExtractionOutput(prescription_id=prescription_id, source_image=source_image, items=[ExtractedItem(
                line_no=1,
                drug_name=ExtractedField(value="Brufen", raw_text="Brufen"),
                strength=ExtractedField(value="400 mg", raw_text="400mg"),
                dose=ExtractedField(value="1", raw_text="i"),
                frequency=ExtractedField(value="SOS", raw_text="SOS"),
                route=ExtractedField(value="oral", raw_text=None, confidence="low", review_reasons=["inferred_from_form"]),
                timing=ExtractedField(value="after food", raw_text="PC"),
                quantity=ExtractedField(value="20", raw_text="Disp. 20"),
                as_needed=ExtractedField(value=True),
            )])

    monkeypatch.setattr(nodes, "get_provider", lambda _settings: Reader())
    async with running(settings) as s:
        pid = await create_image(s.staff, "pt_f005", (FIXTURE_IMAGES / "rx_f003.png").read_bytes())
        detail = await s.wait_for(pid, "awaiting_confirmation")
        assert (await s.staff.post(f"/api/prescriptions/{pid}/confirmation", json=confirm_as_read(detail))).status_code == 200
        detail = await s.wait_for(pid, "awaiting_decision")
        confirmed = detail["items"][0]["confirmed"]
        assert confirmed["timing"] == {**confirmed["timing"], "value": "after food", "raw_text": "PC"}
        assert confirmed["route"]["value"] == "oral" and "inferred_from_form" in confirmed["route"]["review_reasons"]
        assert confirmed["quantity"]["value"] == "20"
        assert confirmed["as_needed"]["value"] is True
        audit = (await s.staff.get(f"/api/prescriptions/{pid}/audit")).json()
        assert not [e for e in audit if e["action"].startswith("extraction.corrected")]
        assert next(e for e in audit if e["action"] == "extraction.confirmed")["after"]["corrections"] == 0


async def test_bundled_samples_are_listed_and_served(settings):
    async with running(settings) as s:
        listed = (await s.staff.get("/api/samples")).json()
        assert len(listed) == 26 and listed[0] == {"name": "rx_f001.png", "description": "Amoxil 500 mg"}
        assert (await s.staff.get("/api/samples/rx_f001.png")).headers["content-type"] == "image/png"
        assert (await s.staff.get("/api/samples/..%2Flabels.json")).status_code == 404
        assert (await s.anonymous.get("/api/samples")).status_code == 401
