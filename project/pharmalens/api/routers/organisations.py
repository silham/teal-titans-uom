"""Pharmacy and clinic sign-up, and the organisation's own team."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field

from ... import security
from ...store import identity
from ...store import scanner as scanner_store
from ..auth import Principal, hash_password, password_problem, require_signed_in_member
from ..common import Email, _email, app_state, audit, issue_code

router = APIRouter(prefix="/api/organisations", tags=["organisations"])


def owner_only(principal: Principal = Depends(require_signed_in_member)) -> Principal:
    """An owner may manage the team while the organisation waits for review, but not once it is
    rejected or suspended."""
    if "owner" not in principal.roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This action needs the owner role.")
    if principal.account_status != "active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account is not active.")
    if principal.organisation_status not in ("pending", "verified"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Your organisation is {principal.organisation_status}.")
    return principal

_DOCUMENT_TYPES = {b"%PDF": ("application/pdf", "pdf"), b"\x89PNG": ("image/png", "png"),
                   b"\xff\xd8\xff": ("image/jpeg", "jpg")}
ROLES = ("owner", "pharmacist", "staff", "doctor")


def _document_kind(data: bytes) -> tuple[str, str] | None:
    for magic, kind in _DOCUMENT_TYPES.items():
        if data.startswith(magic):
            return kind
    return None


async def read_licence_document(request: Request, upload: UploadFile | None) -> tuple[bytes, tuple[str, str]] | None:
    """Read and check an uploaded licence document. Call before creating anything, so a bad file
    leaves nothing half-made."""
    if upload is None:
        return None
    settings = app_state(request).settings
    data = await upload.read(settings.licence_upload_max_bytes + 1)
    if not data:
        return None
    if len(data) > settings.licence_upload_max_bytes:
        raise HTTPException(422, "The licence document is larger than 10 MB.")
    kind = _document_kind(data)
    if kind is None:
        raise HTTPException(422, "Upload the licence as a PDF, PNG or JPEG.")
    return data, kind


def store_licence_document(request: Request, licence_id: str,
                           document: tuple[bytes, tuple[str, str]] | None) -> tuple[str | None, str | None]:
    if document is None:
        return None, None
    data, (media_type, extension) = document
    folder: Path = app_state(request).settings.upload_dir / "licences"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{licence_id}.{extension}"
    path.write_bytes(data)
    return str(path), media_type


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register(
    request: Request,
    organisation_kind: Literal["pharmacy", "clinic"] = Form(...),
    organisation_name: str = Form(..., min_length=2, max_length=160),
    licence_number: str = Form(..., min_length=2, max_length=60, description="Pharmacy or clinic registration number"),
    address: str = Form("", max_length=300),
    phone: str = Form("", max_length=30),
    owner_name: str = Form(..., min_length=2, max_length=120),
    email: str = Form(..., max_length=254),
    password: str = Form(..., max_length=200),
    professional_kind: Literal["pharmacist", "doctor", "none"] = Form("none"),
    professional_number: str = Form("", max_length=60, description="SLMC or pharmacist registration number"),
    licence_document: UploadFile | None = File(None),
) -> dict[str, Any]:
    """Register a pharmacy or clinic. It stays 'pending' until a PharmaLens administrator checks the licence."""
    state = app_state(request)
    try:
        email = _email(email)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    problem = password_problem(password)
    if problem:
        raise HTTPException(422, problem)
    if professional_kind != "none" and not professional_number.strip():
        raise HTTPException(422, "Enter your registration number.")
    if organisation_kind == "clinic" and professional_kind == "pharmacist":
        raise HTTPException(422, "A clinic's owner registers as a doctor or with no professional role.")
    if await identity.find_account_by_email(state.db, email) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists. Sign in instead.")
    document = await read_licence_document(request, licence_document) if professional_kind != "none" else None

    account_id, organisation_id = security.new_id("acc"), security.new_id("org")
    await identity.create_account(state.db, account_id=account_id, email=email, display_name=owner_name,
                                  kind="professional", status="pending_email", password_hash=hash_password(password),
                                  phone=phone or None)
    await identity.create_organisation(state.db, organisation_id=organisation_id, kind=organisation_kind,
                                       name=organisation_name, licence_number=licence_number,
                                       address=address or None, phone=phone or None)
    roles = ["owner"] + ([professional_kind] if professional_kind != "none" else [])
    await identity.upsert_membership(state.db, account_id, organisation_id, roles)
    licence_id = None
    if professional_kind != "none":
        licence_id = security.new_id("lic")
        path, media_type = store_licence_document(request, licence_id, document)
        await identity.create_licence(state.db, licence_id=licence_id, account_id=account_id, kind=professional_kind,
                                      number=professional_number, document_path=path, document_type=media_type)
    _, code = await issue_code(request, "email_verify", account_id, minutes=30)
    state.notifier.email(email, "Verify your PharmaLens email address",
                         f"Your code is {code}. It expires in 30 minutes.\n\n"
                         f"{organisation_name} has been registered and will be checked by a PharmaLens administrator "
                         "before it can request access to patient records.")
    await audit(request, {"id": account_id, "role": "owner"}, "organisation.registered",
                organisation_id=organisation_id,
                after={"kind": organisation_kind, "name": organisation_name, "licence_number": licence_number,
                       "professional_licence": licence_id})
    return {"organisation_id": organisation_id, "status": "pending",
            "message": "Check your email for a code to verify your address. An administrator will then review "
                       "the registration."}


@router.get("/current")
async def current(request: Request, principal: Principal = Depends(require_signed_in_member)) -> dict[str, Any]:
    db = app_state(request).db
    organisation = await identity.get_organisation(db, principal.organisation_id)
    licences = await db.fetch_all(
        "SELECT licence_id, kind, number, status, status_reason FROM professional_licences WHERE account_id = %s",
        (principal.account_id,))
    return {"organisation": organisation, "my_roles": principal.roles, "my_licences": licences}


@router.get("/current/members")
async def members(request: Request, principal: Principal = Depends(owner_only)) -> list[dict]:
    return await identity.members_of(app_state(request).db, principal.organisation_id)


class NewMember(BaseModel):
    email: Email
    display_name: str = Field(min_length=2, max_length=120)
    roles: list[Literal["owner", "pharmacist", "staff", "doctor"]] = Field(min_length=1)
    registration_number: str | None = Field(default=None, max_length=60)


@router.post("/current/members", status_code=status.HTTP_201_CREATED)
async def add_member(body: NewMember, request: Request, principal: Principal = Depends(owner_only)) -> dict[str, Any]:
    state = app_state(request)
    roles = sorted(set(body.roles))
    professional = [r for r in roles if r in ("pharmacist", "doctor")]
    if professional and not (body.registration_number or "").strip():
        raise HTTPException(422, "Enter the member's registration number.")
    if "pharmacist" in roles and principal.organisation_kind != "pharmacy":
        raise HTTPException(422, "Pharmacists are added to pharmacies.")
    if "doctor" in roles and principal.organisation_kind != "clinic":
        raise HTTPException(422, "Doctors are added to clinics.")

    account = await identity.find_account_by_email(state.db, body.email)
    if account is not None and account["kind"] != "professional":
        raise HTTPException(status.HTTP_409_CONFLICT, "That email belongs to a different kind of account.")
    invited = account is None
    if invited:
        account_id = security.new_id("acc")
        await identity.create_account(state.db, account_id=account_id, email=body.email,
                                      display_name=body.display_name, kind="professional", status="invited",
                                      password_hash=None)
    else:
        account_id = account["account_id"]
    await identity.upsert_membership(state.db, account_id, principal.organisation_id, roles, principal.account_id)
    for kind in professional:
        await identity.create_licence(state.db, licence_id=security.new_id("lic"), account_id=account_id, kind=kind,
                                      number=body.registration_number or "", document_path=None, document_type=None)
    if invited:
        _, code = await issue_code(request, "invite", account_id, minutes=60 * 72)
        state.notifier.email(body.email, f"You have been added to {principal.organisation_name} on PharmaLens",
                             f"{principal.display_name} added you to {principal.organisation_name}.\n"
                             f"To set your password, use this code with your email address: {code}\n"
                             "The code is valid for 3 days.")
    else:
        state.notifier.email(body.email, f"You have been added to {principal.organisation_name} on PharmaLens",
                             f"{principal.display_name} added you to {principal.organisation_name}. "
                             "Sign in and choose it from the organisation menu.")
    await audit(request, principal, "organisation.member_added", entity=f"account:{account_id}",
                after={"roles": roles, "invited": invited})
    return {"account_id": account_id, "roles": roles, "invited": invited,
            "note": "Pharmacists and doctors can make clinical decisions once an administrator verifies their "
                    "registration." if professional else None}


@router.delete("/current/members/{account_id}")
async def remove_member(account_id: str, request: Request, principal: Principal = Depends(owner_only)) -> dict[str, str]:
    db = app_state(request).db
    team = await identity.members_of(db, principal.organisation_id)
    owners = [m for m in team if "owner" in m["roles"]]
    if account_id == principal.account_id and len(owners) <= 1:
        raise HTTPException(422, "Add another owner before removing yourself.")
    if not await identity.remove_membership(db, account_id, principal.organisation_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found.")
    phones = await scanner_store.revoke_member_scanners(db, account_id, principal.organisation_id)
    await audit(request, principal, "organisation.member_removed", entity=f"account:{account_id}",
                after={"phones_unpaired": len(phones)})
    return {"status": "removed"}


@router.post("/current/licence", status_code=status.HTTP_201_CREATED)
async def submit_licence(
    request: Request,
    kind: Literal["pharmacist", "doctor"] = Form(...),
    number: str = Form(..., min_length=2, max_length=60),
    licence_document: UploadFile | None = File(None),
    principal: Principal = Depends(require_signed_in_member),
) -> dict[str, Any]:
    """Submit (or resubmit after a rejection) your own professional registration for review."""
    if kind not in principal.roles:
        raise HTTPException(422, f"You do not have the {kind} role in this organisation.")
    if kind in principal.verified_licences:
        raise HTTPException(status.HTTP_409_CONFLICT, "Your registration is already verified.")
    document = await read_licence_document(request, licence_document)
    licence_id = security.new_id("lic")
    path, media_type = store_licence_document(request, licence_id, document)
    await identity.create_licence(app_state(request).db, licence_id=licence_id, account_id=principal.account_id,
                                  kind=kind, number=number, document_path=path, document_type=media_type)
    await audit(request, principal, "licence.submitted", entity=f"licence:{licence_id}",
                after={"kind": kind, "number": number.strip(), "document": path is not None})
    return {"licence_id": licence_id, "status": "pending"}
