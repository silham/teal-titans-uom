"""The pharmacy scanner app's own endpoints. Only scanner tokens are accepted here, and scanner tokens
are accepted nowhere else: a paired phone can send scans, never read prescriptions or records.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field

from ... import access, security
from ...extraction.image import ImageError, prepare_image
from ...store import repo
from ...store import scanner as scanner_store
from .. import schemas
from ..auth import ScannerPrincipal, current_scanner
from ..common import app_state, audit, ensure_not_paused
from .consent import check_requester, open_consent_request
from .erx import redeem_code
from .scanning import expire_old_scans

router = APIRouter(prefix="/api/scanner", tags=["scanner"])

PATIENT_CODE_PREFIX = "pharmalens:consent:"


@router.get("/me", response_model=schemas.ScannerMe)
async def me(request: Request, phone: ScannerPrincipal = Depends(current_scanner)) -> dict[str, Any]:
    return {"device_id": phone.device_id, "member_name": phone.member.display_name,
            "organisation_name": phone.member.organisation_name or "", "roles": phone.member.roles}


@router.get("/sessions", response_model=list[schemas.CaptureSessionRef])
async def waiting_sessions(request: Request, phone: ScannerPrincipal = Depends(current_scanner)) -> list[dict]:
    """Pages at the desk waiting for this member's phone, newest first."""
    return await scanner_store.open_sessions_for(app_state(request).db, phone.member.account_id,
                                                 phone.member.organisation_id)


async def _deliver(request: Request, phone: ScannerPrincipal, scan_id: str, purpose: str, session_id: str | None) -> str:
    """To the page that asked for it if it is still waiting, otherwise to the tray."""
    db = app_state(request).db
    if session_id and await scanner_store.fill_session(db, session_id, account_id=phone.member.account_id,
                                                       organisation_id=phone.member.organisation_id, purpose=purpose,
                                                       scan_id=scan_id):
        await scanner_store.link_scan_to_session(db, scan_id, session_id)
        return "desk"
    return "tray"


@router.post("/scans/image", response_model=schemas.ScanSent, status_code=status.HTTP_201_CREATED)
async def send_image(
    request: Request,
    image: UploadFile = File(...),
    session_id: str | None = Form(None),
    quality: str | None = Form(None, description="The phone's own checks, as JSON"),
    phone: ScannerPrincipal = Depends(current_scanner),
) -> dict[str, Any]:
    state = app_state(request)
    await expire_old_scans(request)
    try:
        prepared = prepare_image(await image.read(), state.settings.extraction_max_edge)
    except ImageError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        checks = json.loads(quality) if quality else None
        checks = checks if isinstance(checks, dict) else None
    except json.JSONDecodeError:
        checks = None
    scan_id = security.new_id("scan")
    folder = state.settings.upload_dir / "scans"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{scan_id}.{'png' if prepared.media_type == 'image/png' else 'jpg'}"
    path.write_bytes(prepared.data)
    await scanner_store.create_scan(state.db, scan_id=scan_id, organisation_id=phone.member.organisation_id,
                                    account_id=phone.member.account_id, device_id=phone.device_id,
                                    kind="prescription_image", hours=state.settings.scan_hours, image_path=str(path),
                                    image_media_type=prepared.media_type, image_width=prepared.width,
                                    image_height=prepared.height, quality=checks)
    delivered = await _deliver(request, phone, scan_id, "prescription_image", session_id)
    await audit(request, phone.actor, "scan.received", organisation_id=phone.member.organisation_id,
                entity=f"scan:{scan_id}", after={"kind": "prescription_image", "delivered": delivered})
    return {"scan_id": scan_id, "delivered": delivered,
            "message": "Sent to your screen at the desk." if delivered == "desk"
            else "Sent to the pharmacy's incoming scans. Open it from the queue on the web."}


class PatientCodeBody(BaseModel):
    code: str = Field(min_length=10, max_length=200)
    session_id: str | None = None


@router.post("/scans/patient-code", response_model=schemas.ScanSent, status_code=status.HTTP_201_CREATED)
async def send_patient_code(body: PatientCodeBody, request: Request,
                            phone: ScannerPrincipal = Depends(current_scanner)) -> dict[str, Any]:
    """A patient's one-time code: starts an ordinary consent request, which the patient answers in their app.
    The phone is never told who the patient is."""
    state, member = app_state(request), phone.member
    check_requester(member, "dispense")
    await ensure_not_paused(request, member)
    raw = body.code.strip()
    code = raw.removeprefix(PATIENT_CODE_PREFIX)
    patient_id = await scanner_store.claim_share_code(state.db, security.token_hash(code), member.organisation_id)
    if patient_id is None:
        await audit(request, phone.actor, "scan.patient_code_refused", organisation_id=member.organisation_id)
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "This code has expired or was already used. Ask the patient to show a new one.")
    patient = await repo.find_patient_for_consent(state.db, patient_id)
    if patient is None or not patient["nic_hash"]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This code cannot be used. Ask the patient for their NIC.")
    reply = await open_consent_request(request, member, nic_hash=patient["nic_hash"], patient=patient,
                                       purpose="dispense", scope=list(access.DISPENSE_SCOPE),
                                       hours=state.settings.dispense_grant_hours, started_via="patient_code")
    scan_id = security.new_id("scan")
    await scanner_store.create_scan(state.db, scan_id=scan_id, organisation_id=member.organisation_id,
                                    account_id=member.account_id, device_id=phone.device_id, kind="patient_code",
                                    hours=1, consent_request_id=reply["request_id"])
    delivered = await _deliver(request, phone, scan_id, "patient_code", body.session_id)
    await audit(request, phone.actor, "scan.received", organisation_id=member.organisation_id,
                entity=f"scan:{scan_id}", after={"kind": "patient_code", "delivered": delivered})
    already = reply["status"] == "approved"
    return {"scan_id": scan_id, "delivered": delivered,
            "message": ("Consent is already in force for this patient." if already
                        else "Sent. The patient is asked to allow access in their app.")
            + (" Continue on your screen at the desk." if delivered == "desk" else " It is in the incoming scans on the web.")}


class EPrescriptionCodeBody(BaseModel):
    code: str = Field(min_length=6, max_length=200)
    session_id: str | None = None


@router.post("/scans/e-prescription", response_model=schemas.ScanSent, status_code=status.HTTP_201_CREATED)
async def send_e_prescription_code(body: EPrescriptionCodeBody, request: Request,
                                   phone: ScannerPrincipal = Depends(current_scanner)) -> dict[str, Any]:
    """The code an e-prescription shows in the patient's app. The pharmacy redeems it (once) and the patient is
    asked for dispensing consent; the phone gets a message only, never the prescription."""
    member = phone.member
    view, consent_reply = await redeem_code(request, member, body.code, via="scanner")
    scan_id = security.new_id("scan")
    await scanner_store.create_scan(app_state(request).db, scan_id=scan_id, organisation_id=member.organisation_id,
                                    account_id=member.account_id, device_id=phone.device_id, kind="e_prescription",
                                    hours=1, consent_request_id=consent_reply["request_id"] if consent_reply else None,
                                    e_prescription_id=view["e_prescription_id"])
    delivered = await _deliver(request, phone, scan_id, "e_prescription", body.session_id)
    await audit(request, phone.actor, "scan.received", organisation_id=member.organisation_id,
                entity=f"scan:{scan_id}", after={"kind": "e_prescription", "delivered": delivered})
    asked = consent_reply is not None and consent_reply["status"] != "approved"
    return {"scan_id": scan_id, "delivered": delivered,
            "message": "E-prescription received." + (" The patient is asked to allow access in their app." if asked else "")
            + (" Continue on your screen at the desk." if delivered == "desk" else " It is in the incoming scans on the web.")}


@router.post("/unpair")
async def unpair(request: Request, phone: ScannerPrincipal = Depends(current_scanner)) -> dict[str, str]:
    await scanner_store.revoke_scanner_device(app_state(request).db, phone.device_id)
    await audit(request, phone.actor, "device.unpaired", organisation_id=phone.member.organisation_id,
                entity=f"device:{phone.device_id}", after={"by": "phone"})
    return {"status": "unpaired"}
