"""REST endpoints. All paths are under /api; the web app proxies them from the same origin."""

from __future__ import annotations

import asyncio
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field, ValidationError

from ..agents.medication_identity import search_catalogue
from ..contracts.audit import AuditEvent
from ..contracts.extraction import ExtractedField, ExtractedItem, ExtractionOutput
from ..extraction.base import ProviderError, get_provider
from ..extraction.image import ImageError, prepare_image
from ..graph.payloads import OVERRIDE_REASONS, ConfirmationPayload, ConfirmedItem, DecisionPayload, validate_decision
from ..store import repo
from .auth import COOKIE_NAME, User, current_user, issue_token, require_role, verify_password

router = APIRouter(prefix="/api")

any_role = require_role("staff", "pharmacist")
pharmacist_only = require_role("pharmacist")


def _state(request: Request):
    return request.app.state


def _new_prescription_id() -> str:
    return f"rx_{datetime.now(timezone.utc):%Y%m%d}_{secrets.token_hex(3)}"


# --- auth -------------------------------------------------------------------------

class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/auth/login")
async def login(body: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
    app = _state(request)
    row = await repo.get_user(app.db, body.username.strip().lower())
    if row is None or not verify_password(body.password, row["password_hash"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong username or password.")
    user = User(username=row["username"], display_name=row["display_name"], role=row["role"])
    settings = app.settings
    response.set_cookie(
        COOKIE_NAME, issue_token(user, settings.session_secret, settings.session_hours),
        httponly=True, samesite="lax", secure=settings.cookie_secure, max_age=settings.session_hours * 3600, path="/",
    )
    await repo.audit(app.db, AuditEvent(actor_id=user.username, actor_role=user.role, action="auth.login"))
    return user.model_dump()


@router.post("/auth/logout")
async def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/auth/me")
async def me(user: User = Depends(current_user)) -> dict[str, Any]:
    return user.model_dump()


@router.get("/meta")
async def meta(request: Request, user: User = Depends(any_role)) -> dict[str, Any]:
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
    }


# --- patients and catalogue ---------------------------------------------------------

@router.get("/patients")
async def patients(request: Request, user: User = Depends(any_role)) -> list[dict]:
    return await repo.list_patients(_state(request).db)


@router.get("/patients/{patient_id}")
async def patient(patient_id: str, request: Request, user: User = Depends(any_role)) -> dict[str, Any]:
    found = await repo.get_patient(_state(request).db, patient_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found.")
    return found.model_dump()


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


@router.post("/prescriptions", status_code=status.HTTP_201_CREATED)
async def create_prescription(
    request: Request,
    patient_id: str = Form(...),
    items: str | None = Form(None, description="JSON list of typed medication lines"),
    image: UploadFile | None = File(None),
    user: User = Depends(any_role),
) -> dict[str, Any]:
    """Start a review from an image upload or from typed lines (exactly one of the two)."""
    app = _state(request)
    if await repo.get_patient(app.db, patient_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Patient not found.")
    if (image is None) == (items is None):
        raise HTTPException(422, "Send either an image or typed lines.")

    prescription_id = _new_prescription_id()
    initial: dict[str, Any] = {"prescription_id": prescription_id, "patient_id": patient_id, "trace": []}

    if image is not None:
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
        try:
            prepared = prepare_image(await image.read(), app.settings.extraction_max_edge)
        except ImageError as exc:
            raise HTTPException(422, str(exc)) from exc
        upload_dir: Path = app.settings.upload_dir
        upload_dir.mkdir(parents=True, exist_ok=True)
        extension = "png" if prepared.media_type == "image/png" else "jpg"
        path = upload_dir / f"{prescription_id}.{extension}"
        path.write_bytes(prepared.data)
        await repo.create_prescription(
            app.db, prescription_id=prescription_id, patient_id=patient_id, entry_mode="image",
            created_by=user.username, extractor=provider.name, image_path=str(path),
            image_media_type=prepared.media_type, image_width=prepared.width, image_height=prepared.height,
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
            app.db, prescription_id=prescription_id, patient_id=patient_id, entry_mode="typed",
            created_by=user.username, extractor=None,
        )
        initial["entry_mode"] = "typed"
        initial["extraction"] = _typed_extraction(prescription_id, typed).model_dump(mode="json")

    await repo.audit(
        app.db,
        AuditEvent(actor_id=user.username, actor_role=user.role, action="prescription.created",
                   prescription_id=prescription_id, after={"patient_id": patient_id, "entry_mode": initial["entry_mode"]},
                   kb_version=app.kb.version),
    )
    app.runner.start(prescription_id, initial)
    return {"prescription_id": prescription_id, "status": "processing"}


@router.get("/prescriptions")
async def list_prescriptions(
    request: Request, status_filter: str | None = Query(None, alias="status"), user: User = Depends(any_role)
) -> list[dict]:
    statuses = [s for s in (status_filter or "").split(",") if s] or None
    return await repo.list_prescriptions(_state(request).db, statuses)


async def _load(request: Request, prescription_id: str) -> dict:
    row = await repo.get_prescription(_state(request).db, prescription_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Prescription not found.")
    return row


@router.get("/prescriptions/{prescription_id}")
async def get_prescription(prescription_id: str, request: Request, user: User = Depends(any_role)) -> dict[str, Any]:
    app = _state(request)
    row = await _load(request, prescription_id)
    patient_context = await repo.get_patient(app.db, row["patient_id"])
    has_image = bool(row.pop("image_path", None))
    return {
        "prescription": {**row, "has_image": has_image},
        "patient": patient_context.model_dump() if patient_context else None,
        "items": await repo.list_items(app.db, prescription_id),
        "findings": await repo.list_findings(app.db, prescription_id),
        "can": {
            "confirm": row["status"] == "awaiting_confirmation",
            "decide": row["status"] == "awaiting_decision" and user.role == "pharmacist",
        },
    }


@router.get("/prescriptions/{prescription_id}/image")
async def get_image(prescription_id: str, request: Request, user: User = Depends(any_role)) -> FileResponse:
    row = await _load(request, prescription_id)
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
    row = await _load(request, prescription_id)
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
    row = await _load(request, prescription_id)
    if row["status"] != "awaiting_decision":
        raise HTTPException(status.HTTP_409_CONFLICT, "This prescription is not waiting for a decision.")
    if app.runner.is_running(prescription_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "A decision is already being recorded.")
    problems = validate_decision(body, await repo.list_findings(app.db, prescription_id))
    if problems:
        raise HTTPException(422, {"message": "Decision not accepted.", "problems": problems})
    app.runner.resume(prescription_id, {**body.model_dump(mode="json"), "_actor": user.actor})
    await app.runner.wait(prescription_id)
    updated = await _load(request, prescription_id)
    if updated["status"] == "failed":
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "The decision could not be recorded.")
    return {"prescription_id": prescription_id, "status": updated["status"]}


@router.get("/prescriptions/{prescription_id}/audit")
async def prescription_audit(prescription_id: str, request: Request, user: User = Depends(any_role)) -> list[dict]:
    await _load(request, prescription_id)
    return await repo.list_audit(_state(request).db, prescription_id)


@router.get("/audit")
async def audit_log(request: Request, user: User = Depends(pharmacist_only)) -> list[dict]:
    return await repo.list_audit(_state(request).db, None, limit=300)


@router.get("/prescriptions/{prescription_id}/events")
async def events(prescription_id: str, request: Request, user: User = Depends(any_role)) -> StreamingResponse:
    """Server-sent progress events for one prescription. Clients also poll as a fallback."""
    app = _state(request)
    await _load(request, prescription_id)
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
