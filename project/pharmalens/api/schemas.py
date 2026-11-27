"""Response shapes of the endpoints the mobile apps use.

These make the OpenAPI document (docs/openapi.json) a real contract: the Dart client in
mobile/packages/pharmalens_api is checked against it (test/contract_test.dart), and
tests/test_openapi.py fails when the document is out of date. A field not declared here is not
sent, so add it here first.

"Not known" (null) and "none" (an empty list) stay different all the way to the app.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

from ..contracts.patient import PatientContext


class Ok(BaseModel):
    ok: bool = True


class StatusReply(BaseModel):
    status: str
    message: str | None = None


class OrganisationRef(BaseModel):
    organisation_id: str
    name: str | None = None
    kind: str | None = None
    status: str | None = None


class Account(BaseModel):
    account_id: str
    username: str
    display_name: str
    email: str
    kind: Literal["patient", "professional", "admin"]
    role: str
    roles: list[str]
    organisation: OrganisationRef | None = None
    licence_verified: bool
    verified_licences: list[str]
    patient_id: str | None = None
    organisations: list[dict[str, Any]] | None = None  # professionals only: the organisations they can switch to


class TokenPair(BaseModel):
    access_token: str
    token_type: Literal["bearer"]
    expires_in: int  # seconds
    refresh_token: str  # single use: each refresh returns a new one, and reusing an old one signs every device out
    account: Account | None = None  # on sign-in only


class EntryCreated(BaseModel):
    entry_id: str


class OwnEntry(BaseModel):
    """A record entry as its patient sees it: who added it, and what became of it."""
    entry_id: str
    kind: Literal["allergy", "medication", "condition", "vital", "no_known_allergies", "no_current_medications"]
    body: dict[str, Any]
    source: Literal["patient", "doctor", "pharmacy", "import"]
    origin: Literal["self_reported", "counter_report", "dispensed", "clinician", "imported"]
    status: Literal["active", "ended", "entered_in_error"]
    current: bool
    own: bool  # added by the patient (they may remove it; others' entries they dispute)
    created_at: datetime
    valid_until: datetime | None = None
    organisation_name: str | None = None
    author_name: str | None = None
    ended_at: datetime | None = None
    ended_by_role: str | None = None
    end_reason: str | None = None
    superseded_by: str | None = None
    disputed_at: datetime | None = None
    dispute_note: str | None = None


class DispensedItem(BaseModel):
    line_no: int
    name: str | None = None
    strength: str | None = None
    dose: str | None = None
    frequency: str | None = None
    duration: str | None = None
    ingredients: str | None = None


class OwnDispense(BaseModel):
    dispense_id: str
    organisation_name: str
    created_at: datetime
    items: list[DispensedItem]


class Profile(BaseModel):
    record: PatientContext | None
    entries: list[OwnEntry]
    dispensed: list[OwnDispense]
    nic_masked: str | None = None
    account: Account


class PendingRequest(BaseModel):
    request_id: str
    purpose: Literal["dispense", "consult"]
    scope: list[str]
    duration_hours: int
    created_at: datetime
    expires_at: datetime
    organisation_name: str
    organisation_kind: Literal["pharmacy", "clinic"]
    requester_name: str


class ApprovalReply(BaseModel):
    grant_id: str
    scope: list[str]
    duration_hours: int


class Grant(BaseModel):
    grant_id: str
    purpose: Literal["dispense", "consult"]
    scope: list[str]
    method: Literal["app", "otp", "demo"]
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    organisation_name: str
    organisation_kind: Literal["pharmacy", "clinic"]
    live: bool


class AccessLogEntry(BaseModel):
    at: datetime
    action: str
    note: str | None = None
    organisation_name: str | None = None
    actor_name: str | None = None
    actor_role: str


class Device(BaseModel):
    device_id: str
    app: Literal["patient", "scanner"]
    platform: Literal["ios", "android"]
    label: str | None = None
    has_push: bool
    created_at: datetime
    last_seen_at: datetime


# --- the pharmacy scanner app --------------------------------------------------------------

class ScannerPairing(TokenPair):
    """Scanner-only tokens for a newly paired phone."""
    device_id: str
    member_name: str
    organisation_name: str | None = None


class ScannerMe(BaseModel):
    device_id: str
    member_name: str
    organisation_name: str
    roles: list[str]


class CaptureSessionRef(BaseModel):
    """A web page waiting for this phone to scan something."""
    session_id: str
    purpose: Literal["prescription_image", "patient_code"]
    created_at: datetime
    expires_at: datetime


class ScanSent(BaseModel):
    scan_id: str
    delivered: Literal["desk", "tray"]  # to the waiting web page, or to the pharmacy's incoming tray
    message: str


class ShareCode(BaseModel):
    """A one-time code for the patient app to show as a QR code (`pharmalens:consent:<code>`)."""
    code: str
    qr: str
    expires_at: datetime


class EPrescriptionLine(BaseModel):
    line_no: int
    drug_name: str
    strength: str | None = None
    form: str | None = None
    dose: str | None = None
    frequency: str | None = None
    duration: str | None = None
    as_needed: bool = False


class PatientEPrescription(BaseModel):
    """An e-prescription written for the patient. `state` is issued (can be filled), filled, cancelled or expired."""
    e_prescription_id: str
    doctor_name: str
    clinic_name: str
    issued_at: datetime
    expires_at: datetime
    state: Literal["issued", "filled", "cancelled", "expired"]
    items: list[EPrescriptionLine]
    note: str | None = None
    filled_at: datetime | None = None
    filled_by_name: str | None = None
    cancel_reason: str | None = None


class EPrescriptionCode(BaseModel):
    """A one-time code to show at a pharmacy, as a QR code (`qr`) or read out / typed (`display`)."""
    code: str
    display: str
    qr: str
    expires_at: datetime
