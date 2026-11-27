"""Prescriptions, the drug catalogue and bundled samples. Every query is limited to the caller's organisation."""

from __future__ import annotations

import asyncio
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field, ValidationError

from ... import access
from ...agents.medication_identity import search_catalogue
from ...contracts.audit import AuditEvent
from ...contracts.extraction import ExtractedField, ExtractedItem, ExtractionOutput
from ...extraction.base import ProviderError, get_provider
from ...extraction.image import ImageError, prepare_image
from ...graph.payloads import OVERRIDE_REASONS, ConfirmationPayload, DecisionPayload, validate_decision
from ...store import consent as consent_store
from ...store import repo
from ...store import scanner as scanner_store
from ...store.seed import DEMO_ORGANISATIONS
from ..auth import Principal, current_principal, require_member

router = APIRouter(prefix="/api", tags=["prescriptions"])

any_role = require_member("staff", "pharmacist")
pharmacist_only = require_member("pharmacist", licence=True)
User = Principal


def _state(request: Request):
    return request.app.state


def _new_prescription_id() -> str:
    return f"rx_{datetime.now(timezone.utc):%Y%m%d}_{secrets.token_hex(3)}"


@router.get("/meta")
async def meta(request: Request, user: User = Depends(current_principal)) -> dict[str, Any]:
    app = _state(request)
    provider = app.settings.extractor_provider.strip().lower()
    return {
        "kb_version": app.kb.version,
        "extractor": provider,
        "extractor_is_external": provider != "mock",
        "override_reasons": OVERRIDE_REASONS,
        "rule_counts": {"drugs": len(app.kb.drugs), "interactions": len(app.kb.interactions),
                        "allergy_classes": len(app.kb.allergy_classes), "duplicates": len(app.kb.duplicates)},
        "synthetic_data_only": True,
        "demo_organisation": app.settings.seed_demo and user.organisation_id in DEMO_ORGANISATIONS,
    }


# --- catalogue ---------------------------------------------------------------------

@router.get("/drugs")
async def drugs(request: Request, q: str = Query("", max_length=80), user: User = Depends(any_role)) -> list[dict]:
    kb = _state(request).kb
    if not q.strip():
        return []
    out = []
    for candidate in search_catalogue(q, kb, limit=8):
        drug = kb.drugs[candidate.catalogue_id]
        out.append({
            "catalogue_id": drug.catalogue_id, "brand_names": list(drug.brand_names),
            "active_ingredients": drug.active_ingredients, "strength": drug.strength, "form": drug.form,
            "drug_class": drug.drug_class, "score": candidate.score,
        })
    return out


# --- bundled sample prescriptions ---------------------------------------------------

def _samples(app) -> dict[str, dict[str, Any]]:
    """Sample images the offline reader recognises, so a demo needs no files of its own."""
    folder = app.settings.data_dir / "fixtures" / "prescriptions"
    manifest, labels = folder / "manifest.json", folder / "labels.json"
    if not (manifest.is_file() and labels.is_file()):
        return {}
    by_id = {p["prescription_id"]: p for p in json.loads(labels.read_text(encoding="utf-8"))["prescriptions"]}
    out: dict[str, dict[str, Any]] = {}
    for entry in json.loads(manifest.read_text(encoding="utf-8"))["images"].values():
        label = by_id.get(entry["prescription_id"])
        if label and (folder / entry["image"]).is_file():
            lines = ", ".join(f"{i['drug_name']} {i.get('strength') or ''}".strip() for i in label["items"])
            out[entry["image"]] = {"name": entry["image"], "description": lines, "path": folder / entry["image"]}
    return dict(sorted(out.items()))


@router.get("/samples")
async def samples(request: Request, user: User = Depends(any_role)) -> list[dict[str, str]]:
    return [{"name": s["name"], "description": s["description"]} for s in _samples(_state(request)).values()]


@router.get("/samples/{name}")
async def sample_image(name: str, request: Request, user: User = Depends(any_role)) -> FileResponse:
    sample = _samples(_state(request)).get(name)  # lookup by exact name: no path is built from input
    if sample is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sample not found.")
    return FileResponse(sample["path"], media_type="image/png")


# --- prescriptions ----------------------------------------------------------------

class TypedItem(BaseModel):
    drug_name: str = Field(min_length=1, max_length=120)
    strength: str | None = Field(default=None, max_length=60)
    form: str | None = Field(default=None, max_length=40)
    dose: str | None = Field(default=None, max_length=40)
    frequency: str | None = Field(default=None, max_length=60)
    duration: str | None = Field(default=None, max_length=40)
    as_needed: bool = False


def _typed_extraction(prescription_id: str, items: list[TypedItem]) -> ExtractionOutput:
    return ExtractionOutput(
        prescription_id=prescription_id,
        items=[
            ExtractedItem(
                line_no=number,
                drug_name=ExtractedField.typed(item.drug_name.strip()),
                strength=ExtractedField.typed((item.strength or "").strip() or None),
                form=ExtractedField.typed((item.form or "").strip() or None),
                dose=ExtractedField.typed((item.dose or "").strip() or None),
                frequency=ExtractedField.typed((item.frequency or "").strip() or None),
                duration=ExtractedField.typed((item.duration or "").strip() or None),
                as_needed=ExtractedField(value=item.as_needed),
            )
            for number, item in enumerate(items, start=1)
        ],
    )


async def _resolve_patient(app, user: Principal, patient_id: str | None,
                           consent_request_id: str | None) -> tuple[str | None, str | None]:
    """Which patient this review is for, and under which grant. (None, None) means unidentified."""
    if consent_request_id:
        await consent_store.expire_stale_requests(app.db)
        row = await consent_store.get_request(app.db, consent_request_id)
        if row is None or row["organisation_id"] != user.organisation_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Consent request not found.")
        if row["status"] == "pending":
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "The patient has not approved yet. Enter their code, or continue without their record.")
        if row["status"] == "approved" and row["patient_id"]:
            return row["patient_id"], row["grant_id"]
        return None, None
    if patient_id:
        grant = await consent_store.live_grant(app.db, patient_id, user.organisation_id, "dispense")
        if grant is None:  # the same answer whether or not the patient exists
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No consent on record for this patient.")
        return patient_id, grant["grant_id"]
    return None, None


@router.post("/prescriptions", status_code=status.HTTP_201_CREATED)
async def create_prescription(
    request: Request,
    patient_id: str | None = Form(None, description="A patient this organisation holds consent for"),
    consent_request_id: str | None = Form(None, description="The consent request made for this patient"),
    patient_label: str | None = Form(None, max_length=120, description="How staff refer to an unidentified patient"),
    items: str | None = Form(None, description="JSON list of typed medication lines"),
    image: UploadFile | None = File(None),
    scan_id: str | None = Form(None, description="A prescription photo sent from a paired scanner phone"),
    user: User = Depends(any_role),
) -> dict[str, Any]:
    """Start a review from an image upload or from typed lines (exactly one of the two).

    Without consent the review still runs: the patient is unidentified and the record unknown,
    so missing allergy and medicine information becomes "requires review"."""
    app = _state(request)
    patient_id, grant_id = await _resolve_patient(app, user, patient_id, consent_request_id)
    if [image is not None, items is not None, scan_id is not None].count(True) != 1:
        raise HTTPException(422, "Send an image, a scan from your phone, or typed lines.")
    scan = None
    if scan_id is not None:
        scan = await scanner_store.get_scan(app.db, scan_id, user.organisation_id)
        if scan is None or scan["kind"] != "prescription_image" or not scan["usable"]:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "That scan is not available. It may have been used or expired.")

    prescription_id = _new_prescription_id()
    initial: dict[str, Any] = {"prescription_id": prescription_id, "patient_id": patient_id, "trace": [],
                               "organisation_id": user.organisation_id, "actor": user.actor,
                               "consent_grant_id": grant_id}
    owner = {"organisation_id": user.organisation_id, "consent_grant_id": grant_id,
             "patient_label": (patient_label or "").strip() or None}

    if image is not None or scan is not None:
        # A phone's photo is read by the same provider, under the same daily limit, as an upload.
        try:
            provider = get_provider(app.settings)
        except ProviderError as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
        cap = app.settings.extraction_daily_cap
        if provider.external and cap > 0:
            used = await repo.count_external_extractions_today(app.db, provider.name)
            if used >= cap:
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    f"Today's limit of {cap} automatic readings has been reached. Type the prescription in instead.",
                )
        upload_dir: Path = app.settings.upload_dir
        upload_dir.mkdir(parents=True, exist_ok=True)
        if scan is not None:
            # The phone's photo was checked and resized when it arrived; claim it so it is used once.
            if await scanner_store.finish_scan(app.db, scan["scan_id"], user.organisation_id, "used") is None:
                raise HTTPException(status.HTTP_409_CONFLICT, "That scan was just used or discarded.")
            source = Path(scan["image_path"])
            path = upload_dir / f"{prescription_id}{source.suffix}"
            source.replace(path)
            media_type, width, height = scan["image_media_type"], scan["image_width"], scan["image_height"]
        else:
            try:
                prepared = prepare_image(await image.read(), app.settings.extraction_max_edge)
            except ImageError as exc:
                raise HTTPException(422, str(exc)) from exc
            extension = "png" if prepared.media_type == "image/png" else "jpg"
            path = upload_dir / f"{prescription_id}.{extension}"
            path.write_bytes(prepared.data)
            media_type, width, height = prepared.media_type, prepared.width, prepared.height
        await repo.create_prescription(
            app.db, prescription_id=prescription_id, patient_id=patient_id, entry_mode="image", **owner,
            created_by=user.account_id, extractor=provider.name, image_path=str(path),
            image_media_type=media_type, image_width=width, image_height=height,
        )
        initial["entry_mode"] = "image"
    else:
        try:
            typed = [TypedItem.model_validate(i) for i in json.loads(items or "[]")]
        except (json.JSONDecodeError, ValidationError, TypeError) as exc:
            raise HTTPException(422, "The typed lines are not valid.") from exc
        if not typed:
            raise HTTPException(422, "Add at least one medication line.")
        if len(typed) > 20:
            raise HTTPException(422, "A prescription can have at most 20 lines.")
        await repo.create_prescription(
            app.db, prescription_id=prescription_id, patient_id=patient_id, entry_mode="typed", **owner,
            created_by=user.account_id, extractor=None,
        )
        initial["entry_mode"] = "typed"
        initial["extraction"] = _typed_extraction(prescription_id, typed).model_dump(mode="json")

    await repo.audit(
        app.db,
        AuditEvent(actor_id=user.account_id, actor_role=user.role, action="prescription.created",
                   prescription_id=prescription_id, organisation_id=user.organisation_id, patient_id=patient_id,
                   consent_grant_id=grant_id,
                   after={"patient_id": patient_id, "entry_mode": initial["entry_mode"],
                          "patient_identified": patient_id is not None, "from_scan": scan_id},
                   kb_version=app.kb.version),
    )
    app.runner.start(prescription_id, initial)
    return {"prescription_id": prescription_id, "status": "processing"}


@router.get("/prescriptions")
async def list_prescriptions(
    request: Request, status_filter: str | None = Query(None, alias="status"), user: User = Depends(any_role)
) -> list[dict]:
    statuses = [s for s in (status_filter or "").split(",") if s] or None
    return await repo.list_prescriptions(_state(request).db, user.organisation_id, statuses)


async def _load(request: Request, prescription_id: str, user: Principal) -> dict:
    row = await repo.get_prescription(_state(request).db, prescription_id, user.organisation_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Prescription not found.")
    return row


@router.get("/prescriptions/{prescription_id}")
async def get_prescription(prescription_id: str, request: Request, user: User = Depends(any_role)) -> dict[str, Any]:
    app = _state(request)
    row = await _load(request, prescription_id, user)
    # The patient as read through the consent check when the review ran, not a fresh read.
    snapshot = row.pop("patient_snapshot", None)
    has_image = bool(row.pop("image_path", None))
    return {
        "prescription": {**row, "has_image": has_image},
        "patient": snapshot,
        "items": await repo.list_items(app.db, prescription_id),
        "findings": await repo.list_findings(app.db, prescription_id),
        "dispense": await access.dispense_summary(app.db, prescription_id),
        "can": {
            "confirm": row["status"] == "awaiting_confirmation",
            "decide": row["status"] == "awaiting_decision" and user.licensed_for("pharmacist"),
        },
    }


@router.get("/prescriptions/{prescription_id}/image")
async def get_image(prescription_id: str, request: Request, user: User = Depends(any_role)) -> FileResponse:
    row = await _load(request, prescription_id, user)
    path = row.get("image_path")
    if not path or not Path(path).is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This prescription has no image.")
    return FileResponse(path, media_type=row["image_media_type"], headers={"Cache-Control": "private, max-age=3600"})


@router.post("/prescriptions/{prescription_id}/confirmation")
async def confirm(
    prescription_id: str, body: ConfirmationPayload, request: Request, user: User = Depends(any_role)
) -> dict[str, Any]:
    """Resume the first pause: staff confirm the extracted lines."""
    app = _state(request)
    row = await _load(request, prescription_id, user)
    if row["status"] != "awaiting_confirmation":
        raise HTTPException(status.HTTP_409_CONFLICT, "This prescription is not waiting for confirmation.")
    line_numbers = [item.line_no for item in body.items]
    if len(set(line_numbers)) != len(line_numbers) or any(n < 1 for n in line_numbers):
        raise HTTPException(422, "Line numbers must be unique and positive.")
    if any(not (item.drug_name or "").strip() for item in body.items):
        raise HTTPException(422, "Every line needs a drug name.")
    # Flip the status first so a second click cannot resume the same pause twice.
    await repo.update_prescription(app.db, prescription_id, status="screening")
    # exclude_unset: a field the client did not send must stay as it was read, not be blanked.
    app.runner.resume(prescription_id, {**body.model_dump(mode="json", exclude_unset=True), "_actor": user.actor})
    return {"prescription_id": prescription_id, "status": "screening"}


@router.post("/prescriptions/{prescription_id}/decision")
async def decide(
    prescription_id: str, body: DecisionPayload, request: Request, user: User = Depends(pharmacist_only)
) -> dict[str, Any]:
    """Resume the second pause: the pharmacist's decision. Nothing is dispensed by the system."""
    app = _state(request)
    row = await _load(request, prescription_id, user)
    if row["status"] != "awaiting_decision":
        raise HTTPException(status.HTTP_409_CONFLICT, "This prescription is not waiting for a decision.")
    if app.runner.is_running(prescription_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "A decision is already being recorded.")
    problems = validate_decision(body, await repo.list_findings(app.db, prescription_id))
    if problems:
        raise HTTPException(422, {"message": "Decision not accepted.", "problems": problems})
    app.runner.resume(prescription_id, {**body.model_dump(mode="json"), "_actor": user.actor})
    await app.runner.wait(prescription_id)
    updated = await _load(request, prescription_id, user)
    if updated["status"] == "failed":
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "The decision could not be recorded.")
    return {"prescription_id": prescription_id, "status": updated["status"]}


@router.get("/prescriptions/{prescription_id}/audit")
async def prescription_audit(prescription_id: str, request: Request, user: User = Depends(any_role)) -> list[dict]:
    await _load(request, prescription_id, user)
    return [organisation_view(row) for row in await repo.list_audit(_state(request).db, prescription_id)]


@router.get("/audit")
async def audit_log(request: Request, user: User = Depends(pharmacist_only)) -> list[dict]:
    """This organisation's audit log (administrators see every organisation's in /api/admin/audit)."""
    rows = await repo.list_audit(_state(request).db, None, limit=300, organisation_id=user.organisation_id)
    return [organisation_view(row) for row in rows]


_HIDDEN_FROM_REQUESTER = {"matched", "outcome"}


def organisation_view(row: dict) -> dict:
    """An audit row as the organisation may see it. Consent rows lose anything that would tell the
    requester whether the NIC they typed belongs to a registered patient."""
    if not row["action"].startswith("consent."):
        return row
    after = {k: v for k, v in (row.get("after") or {}).items() if k not in _HIDDEN_FROM_REQUESTER}
    return {**row, "patient_id": None, "after": after or None}


@router.get("/prescriptions/{prescription_id}/events")
async def events(prescription_id: str, request: Request, user: User = Depends(any_role)) -> StreamingResponse:
    """Server-sent progress events for one prescription. Clients also poll as a fallback."""
    app = _state(request)
    await _load(request, prescription_id, user)
    queue = app.runner.subscribe(prescription_id)

    async def stream():
        try:
            yield "retry: 3000\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield f"data: {json.dumps(event)}\n\n"
        finally:
            app.runner.unsubscribe(prescription_id, queue)

    return StreamingResponse(
        stream(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
