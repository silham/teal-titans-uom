"""Scanner phones as the pharmacy's web pages see them: pairing, the phones list, capture sessions
and the tray of incoming scans.

A web page opens a capture session and waits (polling); the member's paired phone fills it. A scan
sent with no session waiting lands in the tray. Every query is limited to the member's organisation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ... import security
from ...store import scanner as scanner_store
from ..auth import Principal, require_member
from ..common import app_state, audit

router = APIRouter(prefix="/api/scanning", tags=["scanning"])


def pharmacy_member(principal: Principal = Depends(require_member("staff", "pharmacist"))) -> Principal:
    """Someone who scans: counter staff or a pharmacist, in a pharmacy."""
    if principal.organisation_kind != "pharmacy":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Scanner phones are for pharmacies.")
    return principal


def phone_manager(principal: Principal = Depends(require_member("owner", "staff", "pharmacist"))) -> Principal:
    """Who may see and unpair phones: anyone who scans (their own), and the pharmacy's owners (all)."""
    if principal.organisation_kind != "pharmacy":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Scanner phones are for pharmacies.")
    return principal


async def expire_old_scans(request: Request) -> None:
    for path in await scanner_store.expire_scans(app_state(request).db):
        Path(path).unlink(missing_ok=True)


# --- pairing a phone ---------------------------------------------------------------------

@router.post("/pairings", status_code=status.HTTP_201_CREATED)
async def start_pairing(request: Request, principal: Principal = Depends(pharmacy_member)) -> dict[str, Any]:
    """A one-time code, shown as a QR code, that pairs one phone to this member in this pharmacy."""
    state = app_state(request)
    code = security.new_token()
    pairing_id = security.new_id("pair")
    await scanner_store.create_pairing(state.db, pairing_id=pairing_id, code_hash=security.token_hash(code),
                                       account_id=principal.account_id, organisation_id=principal.organisation_id,
                                       minutes=state.settings.pairing_minutes)
    await audit(request, principal, "device.pairing_started", entity=f"pairing:{pairing_id}")
    row = await scanner_store.get_pairing(state.db, pairing_id)
    return {"pairing_id": pairing_id, "code": code, "qr": f"pharmalens-pair:{code}", "expires_at": row["expires_at"]}


@router.get("/pairings/{pairing_id}")
async def pairing_status(pairing_id: str, request: Request, principal: Principal = Depends(pharmacy_member)) -> dict:
    row = await scanner_store.get_pairing(app_state(request).db, pairing_id)
    if row is None or row["account_id"] != principal.account_id or row["organisation_id"] != principal.organisation_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pairing not found.")
    state = "paired" if row["used_at"] else "waiting" if row["live"] else "expired"
    return {"status": state, "device_id": row["device_id"], "device_label": row["device_label"],
            "expires_at": row["expires_at"]}


@router.get("/devices")
async def list_devices(request: Request, principal: Principal = Depends(phone_manager)) -> list[dict]:
    """An owner sees every paired phone in the pharmacy; other members see their own."""
    own_only = None if "owner" in principal.roles else principal.account_id
    return await scanner_store.scanner_devices(app_state(request).db, principal.organisation_id, own_only)


@router.delete("/devices/{device_id}")
async def unpair_device(device_id: str, request: Request, principal: Principal = Depends(phone_manager)) -> dict:
    db = app_state(request).db
    device = await scanner_store.live_scanner_device(db, device_id)
    if (device is None or device["organisation_id"] != principal.organisation_id
            or (device["account_id"] != principal.account_id and "owner" not in principal.roles)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Phone not found.")
    await scanner_store.revoke_scanner_device(db, device_id)
    await audit(request, principal, "device.unpaired", entity=f"device:{device_id}",
                after={"member": device["account_id"]})
    return {"status": "unpaired"}


# --- capture sessions ----------------------------------------------------------------------

class SessionBody(BaseModel):
    purpose: Literal["prescription_image", "patient_code", "e_prescription"]


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
async def open_session(body: SessionBody, request: Request, principal: Principal = Depends(pharmacy_member)) -> dict:
    state = app_state(request)
    if not await scanner_store.scanner_devices(state.db, principal.organisation_id, principal.account_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "You have no paired phone. Pair one under Phones first.")
    session_id = security.new_id("cap")
    await scanner_store.open_session(state.db, session_id=session_id, organisation_id=principal.organisation_id,
                                     account_id=principal.account_id, purpose=body.purpose,
                                     minutes=state.settings.capture_session_minutes)
    row = await scanner_store.get_session(state.db, session_id)
    return {"session_id": session_id, "purpose": body.purpose, "expires_at": row["expires_at"]}


def scan_public(scan: dict) -> dict[str, Any]:
    return {"scan_id": scan["scan_id"], "kind": scan["kind"], "created_at": scan["created_at"],
            "expires_at": scan["expires_at"], "quality": scan["quality"],
            "consent_request_id": scan["consent_request_id"], "e_prescription_id": scan.get("e_prescription_id"),
            "member_name": scan.get("member_name"),
            "has_image": bool(scan.get("image_width")), "returned": bool(scan.get("returned")),
            "session_id": scan.get("session_id")}


@router.get("/sessions/{session_id}")
async def session_status(session_id: str, request: Request, principal: Principal = Depends(pharmacy_member)) -> dict:
    db = app_state(request).db
    row = await scanner_store.get_session(db, session_id)
    if row is None or row["account_id"] != principal.account_id or row["organisation_id"] != principal.organisation_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    await scanner_store.page_checked_in(db, session_id)  # the page is still open and waiting
    out: dict[str, Any] = {"session_id": session_id, "purpose": row["purpose"], "expires_at": row["expires_at"],
                           "status": row["status"] if row["status"] != "open" or row["waiting"] else "expired"}
    if row["scan_id"]:
        scan = await scanner_store.get_scan(db, row["scan_id"], principal.organisation_id)
        out["scan"] = scan_public(scan) if scan else None
    return out


@router.post("/sessions/{session_id}/cancel")
async def cancel_session(session_id: str, request: Request, principal: Principal = Depends(pharmacy_member)) -> dict:
    await scanner_store.cancel_session(app_state(request).db, session_id, principal.account_id)
    return {"status": "cancelled"}


# --- the tray ------------------------------------------------------------------------------

@router.get("/scans")
async def tray(request: Request, principal: Principal = Depends(pharmacy_member)) -> list[dict]:
    """Scans sent with no page waiting, newest first. Unused scans expire (and their images are deleted)."""
    await expire_old_scans(request)
    return [scan_public(s) for s in await scanner_store.tray(app_state(request).db, principal.organisation_id)]


@router.get("/scans/{scan_id}/image")
async def scan_image(scan_id: str, request: Request, principal: Principal = Depends(pharmacy_member)) -> FileResponse:
    scan = await scanner_store.get_scan(app_state(request).db, scan_id, principal.organisation_id)
    if scan is None or not scan["image_path"] or not scan["usable"] or not Path(scan["image_path"]).is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scan not found.")
    return FileResponse(scan["image_path"], media_type=scan["image_media_type"], headers={"Cache-Control": "private, no-store"})


@router.post("/scans/{scan_id}/discard")
async def discard_scan(scan_id: str, request: Request, principal: Principal = Depends(pharmacy_member)) -> dict:
    scan = await scanner_store.finish_scan(app_state(request).db, scan_id, principal.organisation_id, "discarded")
    if scan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scan not found, or already used.")
    if scan["image_path"]:
        Path(scan["image_path"]).unlink(missing_ok=True)
    await audit(request, principal, "scan.discarded", entity=f"scan:{scan_id}")
    return {"status": "discarded"}


@router.post("/scans/{scan_id}/use")
async def use_patient_code_scan(scan_id: str, request: Request, principal: Principal = Depends(pharmacy_member)) -> dict:
    """Take a scanned patient code or e-prescription out of the tray once a page continues with it.
    (A prescription photo is used by starting a review with it.)"""
    db = app_state(request).db
    scan = await scanner_store.get_scan(db, scan_id, principal.organisation_id)
    if scan is None or scan["kind"] not in ("patient_code", "e_prescription"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Scan not found.")
    await scanner_store.finish_scan(db, scan_id, principal.organisation_id, "used")
    return {"status": "used", "consent_request_id": scan["consent_request_id"],
            "e_prescription_id": scan["e_prescription_id"]}
