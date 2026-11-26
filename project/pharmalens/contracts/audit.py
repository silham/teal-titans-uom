"""Audit event: who did what, when, and with which decision."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class AuditEvent(BaseModel):
    at: datetime | None = None  # set by the database
    actor_id: str  # account id, or "system" for agent steps
    actor_role: str  # staff | pharmacist | doctor | owner | patient | admin | system
    action: str  # e.g. prescription.created, extraction.confirmed, decision.override, patient.read
    prescription_id: str | None = None
    organisation_id: str | None = None
    patient_id: str | None = None
    consent_grant_id: str | None = None
    entity: str | None = None  # e.g. "item:rx:1", "finding:f3"
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    reason_code: str | None = None
    note: str | None = None
    kb_version: str | None = None
