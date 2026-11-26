"""Repositories. Every write is an idempotent upsert or replace, so a graph node can re-run safely.

Patient records are read only through `pharmalens.access`, which checks consent and
writes the audit row; the unchecked loader here is for that module alone (a test
fails if anything else calls it).
"""

from __future__ import annotations

from typing import Any

from psycopg.types.json import Jsonb

from ..contracts.audit import AuditEvent
from ..contracts.finding import Finding
from ..contracts.patient import ActiveMedication, Allergy, PatientContext
from ..kb.loader import KnowledgeBase
from .db import Database

FINAL_STATUSES = ("approved", "approved_with_override", "escalated")

_PRESCRIPTION_COLUMNS = {
    "status", "extractor", "extraction", "context_requests", "confirmation_note", "medications",
    "trace", "outcome", "decision", "kb_version", "error", "image_path", "image_media_type",
    "image_width", "image_height", "patient_snapshot",
}
_JSON_COLUMNS = {"extraction", "context_requests", "medications", "trace", "decision", "patient_snapshot"}


# --- drugs ------------------------------------------------------------------------

async def sync_drugs(db: Database, kb: KnowledgeBase) -> None:
    async with db.pool.connection() as conn, conn.transaction():
        await conn.execute("DELETE FROM drugs")
        for drug in kb.drugs.values():
            await conn.execute(
                """INSERT INTO drugs (catalogue_id, brand_names, active_ingredients, strength, form,
                                      rxcui_ingredient, drug_class, source)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (drug.catalogue_id, list(drug.brand_names), drug.active_ingredients, drug.strength,
                 drug.form, drug.rxcui, drug.drug_class, drug.source),
            )


# --- patients ---------------------------------------------------------------------

async def insert_patient_if_absent(
    db: Database, patient: PatientContext, is_fixture: bool, *, nic_hash: str | None = None,
    nic_encrypted: str | None = None, account_id: str | None = None,
) -> bool:
    async with db.pool.connection() as conn, conn.transaction():
        cursor = await conn.execute(
            """INSERT INTO patients (patient_id, name, age, sex, allergies_known, medications_known, is_fixture,
                                     nic_hash, nic_encrypted, account_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (patient_id) DO NOTHING""",
            (patient.patient_id, patient.name or patient.patient_id, patient.age, patient.sex,
             patient.allergies is not None, patient.active_medications is not None, is_fixture,
             nic_hash, nic_encrypted, account_id),
        )
        if cursor.rowcount == 0:
            return False
        for allergy in patient.allergies or []:
            await conn.execute(
                "INSERT INTO allergies (patient_id, substance, allergy_class, reaction) VALUES (%s, %s, %s, %s)",
                (patient.patient_id, allergy.substance, allergy.allergy_class, allergy.reaction),
            )
        for med in patient.active_medications or []:
            await conn.execute(
                "INSERT INTO active_medications (patient_id, name, strength, dose, frequency) VALUES (%s, %s, %s, %s, %s)",
                (patient.patient_id, med.name, med.strength, med.dose, med.frequency),
            )
    return True


async def set_patient_nic(db: Database, patient_id: str, nic_hash: str, nic_encrypted: str) -> None:
    await db.execute(
        "UPDATE patients SET nic_hash = %s, nic_encrypted = %s WHERE patient_id = %s AND nic_hash IS NULL",
        (nic_hash, nic_encrypted, patient_id),
    )


async def find_patient_by_nic_hash(db: Database, nic_hash: str) -> dict | None:
    """Identity columns only (no clinical data): used to route a consent request."""
    return await db.fetch_one(
        """SELECT p.patient_id, p.name, p.account_id, a.email, a.status AS account_status
           FROM patients p LEFT JOIN accounts a USING (account_id) WHERE p.nic_hash = %s""",
        (nic_hash,),
    )


async def get_patient_identity(db: Database, patient_id: str) -> dict | None:
    return await db.fetch_one(
        """SELECT p.patient_id, p.name, p.account_id, p.nic_encrypted, a.email, a.status AS account_status
           FROM patients p LEFT JOIN accounts a USING (account_id) WHERE p.patient_id = %s""",
        (patient_id,),
    )


async def get_patient_by_account(db: Database, account_id: str) -> dict | None:
    return await db.fetch_one("SELECT patient_id FROM patients WHERE account_id = %s", (account_id,))


async def load_patient_record_unchecked(db: Database, patient_id: str) -> dict | None:
    """Every stored field of a patient. Only `pharmalens.access` may call this."""
    row = await db.fetch_one("SELECT * FROM patients WHERE patient_id = %s", (patient_id,))
    if row is None:
        return None
    row["allergies"] = await db.fetch_all(
        "SELECT substance, allergy_class, reaction FROM allergies WHERE patient_id = %s ORDER BY id", (patient_id,)
    )
    row["active_medications"] = await db.fetch_all(
        "SELECT name, strength, dose, frequency FROM active_medications WHERE patient_id = %s ORDER BY id",
        (patient_id,),
    )
    return row


async def update_patient_vitals(db: Database, patient_id: str, **fields: Any) -> None:
    allowed = {"weight_kg", "height_cm", "blood_type", "date_of_birth", "sex"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    assignments = ", ".join(f"{name} = %s" for name in fields)
    await db.execute(f"UPDATE patients SET {assignments} WHERE patient_id = %s", (*fields.values(), patient_id))


async def set_allergies(db: Database, patient_id: str, allergies: list[Allergy]) -> None:
    async with db.pool.connection() as conn, conn.transaction():
        await conn.execute("DELETE FROM allergies WHERE patient_id = %s", (patient_id,))
        for allergy in allergies:
            await conn.execute(
                "INSERT INTO allergies (patient_id, substance, allergy_class, reaction) VALUES (%s, %s, %s, %s)",
                (patient_id, allergy.substance, allergy.allergy_class, allergy.reaction),
            )
        await conn.execute("UPDATE patients SET allergies_known = true WHERE patient_id = %s", (patient_id,))


async def set_active_medications(db: Database, patient_id: str, meds: list[ActiveMedication]) -> None:
    async with db.pool.connection() as conn, conn.transaction():
        await conn.execute("DELETE FROM active_medications WHERE patient_id = %s", (patient_id,))
        for med in meds:
            await conn.execute(
                "INSERT INTO active_medications (patient_id, name, strength, dose, frequency) VALUES (%s, %s, %s, %s, %s)",
                (patient_id, med.name, med.strength, med.dose, med.frequency),
            )
        await conn.execute("UPDATE patients SET medications_known = true WHERE patient_id = %s", (patient_id,))


# --- prescriptions ----------------------------------------------------------------

async def create_prescription(
    db: Database, *, prescription_id: str, patient_id: str | None, organisation_id: str, entry_mode: str,
    created_by: str, extractor: str | None, consent_grant_id: str | None = None, patient_label: str | None = None,
    image_path: str | None = None, image_media_type: str | None = None,
    image_width: int | None = None, image_height: int | None = None,
) -> None:
    await db.execute(
        """INSERT INTO prescriptions (prescription_id, patient_id, organisation_id, consent_grant_id, patient_label,
                                      entry_mode, status, created_by, extractor,
                                      image_path, image_media_type, image_width, image_height,
                                      timings)
           VALUES (%s, %s, %s, %s, %s, %s, 'processing', %s, %s, %s, %s, %s, %s,
                   jsonb_build_object('created', now()))""",
        (prescription_id, patient_id, organisation_id, consent_grant_id, patient_label, entry_mode, created_by,
         extractor, image_path, image_media_type, image_width, image_height),
    )


async def update_prescription(db: Database, prescription_id: str, **fields: Any) -> None:
    unknown = set(fields) - _PRESCRIPTION_COLUMNS
    if unknown:
        raise ValueError(f"unknown prescription columns: {sorted(unknown)}")
    if not fields:
        return
    assignments = ", ".join(f"{name} = %s" for name in fields)
    values = [Jsonb(v) if name in _JSON_COLUMNS and v is not None else v for name, v in fields.items()]
    await db.execute(
        f"UPDATE prescriptions SET {assignments}, updated_at = now() WHERE prescription_id = %s",
        (*values, prescription_id),
    )


async def mark_timing(db: Database, prescription_id: str, key: str) -> None:
    """Record the first time a stage was reached (used for metric M7)."""
    await db.execute(
        """UPDATE prescriptions SET timings = jsonb_build_object(%s::text, now()) || timings
           WHERE prescription_id = %s""",
        (key, prescription_id),
    )


# The patient's name comes from the consented snapshot, else the label staff typed: never from the patient table,
# so a prescription without consent shows no more than the pharmacy already knew.
_PATIENT_NAME = "COALESCE(p.patient_snapshot->>'name', p.patient_label)"


async def get_prescription(db: Database, prescription_id: str, organisation_id: str | None = None) -> dict | None:
    """With organisation_id, only that organisation's prescription is returned."""
    if organisation_id is None:
        return await db.fetch_one(
            f"SELECT p.*, {_PATIENT_NAME} AS patient_name FROM prescriptions p WHERE p.prescription_id = %s",
            (prescription_id,),
        )
    return await db.fetch_one(
        f"""SELECT p.*, {_PATIENT_NAME} AS patient_name FROM prescriptions p
            WHERE p.prescription_id = %s AND p.organisation_id = %s""",
        (prescription_id, organisation_id),
    )


async def list_prescriptions(
    db: Database, organisation_id: str, statuses: list[str] | None = None, limit: int = 100
) -> list[dict]:
    where, params = "WHERE p.organisation_id = %s", [organisation_id]
    if statuses:
        where += " AND p.status = ANY(%s)"
        params.append(statuses)
    return await db.fetch_all(
        f"""SELECT p.prescription_id, p.patient_id, {_PATIENT_NAME} AS patient_name, p.entry_mode, p.status,
                   p.outcome, p.created_by, p.created_at, p.updated_at, p.error,
                   (SELECT count(*) FROM prescription_items i WHERE i.prescription_id = p.prescription_id) AS item_count,
                   (SELECT count(*) FROM findings f WHERE f.prescription_id = p.prescription_id
                        AND f.disposition = 'alert') AS alert_count,
                   (SELECT count(*) FROM findings f WHERE f.prescription_id = p.prescription_id
                        AND f.disposition = 'requires_review') AS review_count,
                   (SELECT max(CASE f.severity WHEN 'contraindicated' THEN 3 WHEN 'major' THEN 2
                                               WHEN 'moderate' THEN 1 ELSE 0 END)
                      FROM findings f WHERE f.prescription_id = p.prescription_id
                        AND f.disposition = 'alert') AS top_severity_rank
            FROM prescriptions p
            {where} ORDER BY p.created_at DESC LIMIT %s""",
        (*params, limit),
    )


async def count_external_extractions_today(db: Database, extractor: str) -> int:
    row = await db.fetch_one(
        """SELECT count(*) AS n FROM prescriptions
           WHERE entry_mode = 'image' AND extractor = %s AND created_at >= date_trunc('day', now())""",
        (extractor,),
    )
    return int(row["n"]) if row else 0


async def list_unfinished(db: Database) -> list[dict]:
    """Runs that were mid-flight (not waiting on a person) when the API last stopped."""
    return await db.fetch_all(
        "SELECT prescription_id FROM prescriptions WHERE status IN ('processing', 'screening')"
    )


# --- items ------------------------------------------------------------------------

async def replace_items(db: Database, prescription_id: str, items: list[dict], keep_extracted: bool) -> None:
    """Replace a prescription's lines.

    Each item is {line_no, extracted, confirmed, reconciled, bbox}. With
    keep_extracted, the as-read value of an existing line is never overwritten.
    """
    async with db.pool.connection() as conn, conn.transaction():
        existing: dict[int, Any] = {}
        if keep_extracted:
            cursor = await conn.execute(
                "SELECT line_no, extracted FROM prescription_items WHERE prescription_id = %s", (prescription_id,)
            )
            existing = {row["line_no"]: row["extracted"] for row in await cursor.fetchall()}
        await conn.execute("DELETE FROM prescription_items WHERE prescription_id = %s", (prescription_id,))
        for item in items:
            extracted = existing.get(item["line_no"], item["extracted"])
            await conn.execute(
                """INSERT INTO prescription_items (prescription_id, line_no, extracted, confirmed, reconciled, bbox)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (prescription_id, item["line_no"], Jsonb(extracted),
                 Jsonb(item["confirmed"]) if item.get("confirmed") is not None else None,
                 Jsonb(item["reconciled"]) if item.get("reconciled") is not None else None,
                 item.get("bbox")),
            )


async def set_reconciled(db: Database, prescription_id: str, by_line: dict[int, dict]) -> None:
    async with db.pool.connection() as conn, conn.transaction():
        for line_no, reconciled in by_line.items():
            await conn.execute(
                "UPDATE prescription_items SET reconciled = %s WHERE prescription_id = %s AND line_no = %s",
                (Jsonb(reconciled), prescription_id, line_no),
            )


async def list_items(db: Database, prescription_id: str) -> list[dict]:
    return await db.fetch_all(
        """SELECT line_no, extracted, confirmed, reconciled, bbox FROM prescription_items
           WHERE prescription_id = %s ORDER BY line_no""",
        (prescription_id,),
    )


# --- findings ---------------------------------------------------------------------

async def replace_findings(db: Database, prescription_id: str, findings: list[Finding]) -> None:
    async with db.pool.connection() as conn, conn.transaction():
        await conn.execute("DELETE FROM findings WHERE prescription_id = %s", (prescription_id,))
        for position, finding in enumerate(findings):
            await conn.execute(
                """INSERT INTO findings (prescription_id, finding_id, position, type, disposition, severity,
                                         rule_refs, subjects, body)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (prescription_id, finding.finding_id, position, finding.type, finding.disposition,
                 finding.severity, finding.rule_refs, finding.subjects, Jsonb(finding.model_dump(mode="json"))),
            )


async def list_findings(db: Database, prescription_id: str) -> list[dict]:
    rows = await db.fetch_all(
        """SELECT body, resolution, override_reason, override_note FROM findings
           WHERE prescription_id = %s ORDER BY position""",
        (prescription_id,),
    )
    return [
        {**row["body"], "resolution": row["resolution"], "override_reason": row["override_reason"],
         "override_note": row["override_note"]}
        for row in rows
    ]


async def resolve_finding(
    db: Database, prescription_id: str, finding_id: str, resolution: str,
    reason: str | None = None, note: str | None = None,
) -> None:
    await db.execute(
        """UPDATE findings SET resolution = %s, override_reason = %s, override_note = %s
           WHERE prescription_id = %s AND finding_id = %s""",
        (resolution, reason, note, prescription_id, finding_id),
    )


# --- audit ------------------------------------------------------------------------

async def audit(db: Database, event: AuditEvent) -> None:
    await db.execute(
        """INSERT INTO audit_log (actor_id, actor_role, action, prescription_id, entity, before, after,
                                  reason_code, note, kb_version, organisation_id, patient_id, consent_grant_id)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (event.actor_id, event.actor_role, event.action, event.prescription_id, event.entity,
         Jsonb(event.before) if event.before is not None else None,
         Jsonb(event.after) if event.after is not None else None,
         event.reason_code, event.note, event.kb_version,
         event.organisation_id, event.patient_id, event.consent_grant_id),
    )


async def list_audit(
    db: Database, prescription_id: str | None = None, limit: int = 500, *,
    organisation_id: str | None = None, patient_id: str | None = None, actor_id: str | None = None,
    action_prefix: str | None = None,
) -> list[dict]:
    if prescription_id:
        return await db.fetch_all(
            "SELECT * FROM audit_log WHERE prescription_id = %s ORDER BY id", (prescription_id,)
        )
    where, params = [], []
    for column, value in (("organisation_id", organisation_id), ("patient_id", patient_id), ("actor_id", actor_id)):
        if value is not None:
            where.append(f"{column} = %s")
            params.append(value)
    if action_prefix:
        where.append("action LIKE %s")
        params.append(action_prefix.replace("%", "") + "%")
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    return await db.fetch_all(f"SELECT * FROM audit_log {clause} ORDER BY id DESC LIMIT %s", (*params, limit))
