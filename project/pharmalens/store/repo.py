"""Repositories. Every write is an idempotent upsert or replace, so a graph node can re-run safely."""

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
    "image_width", "image_height",
}
_JSON_COLUMNS = {"extraction", "context_requests", "medications", "trace", "decision"}


# --- users ------------------------------------------------------------------------

async def upsert_user(db: Database, username: str, display_name: str, role: str, password_hash: str) -> None:
    await db.execute(
        """INSERT INTO users (username, display_name, role, password_hash) VALUES (%s, %s, %s, %s)
           ON CONFLICT (username) DO UPDATE
           SET display_name = EXCLUDED.display_name, role = EXCLUDED.role, password_hash = EXCLUDED.password_hash""",
        (username, display_name, role, password_hash),
    )


async def get_user(db: Database, username: str) -> dict | None:
    return await db.fetch_one("SELECT * FROM users WHERE username = %s", (username,))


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

async def insert_patient_if_absent(db: Database, patient: PatientContext, is_fixture: bool) -> bool:
    async with db.pool.connection() as conn, conn.transaction():
        cursor = await conn.execute(
            """INSERT INTO patients (patient_id, name, age, sex, allergies_known, medications_known, is_fixture)
               VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (patient_id) DO NOTHING""",
            (patient.patient_id, patient.name or patient.patient_id, patient.age, patient.sex,
             patient.allergies is not None, patient.active_medications is not None, is_fixture),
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


async def list_patients(db: Database) -> list[dict]:
    return await db.fetch_all(
        """SELECT p.patient_id, p.name, p.age, p.sex, p.allergies_known, p.medications_known, p.is_fixture,
                  (SELECT count(*) FROM allergies a WHERE a.patient_id = p.patient_id) AS allergy_count,
                  (SELECT count(*) FROM active_medications m WHERE m.patient_id = p.patient_id) AS medication_count
           FROM patients p ORDER BY p.patient_id"""
    )


async def get_patient(db: Database, patient_id: str) -> PatientContext | None:
    row = await db.fetch_one("SELECT * FROM patients WHERE patient_id = %s", (patient_id,))
    if row is None:
        return None
    allergies = await db.fetch_all(
        "SELECT substance, allergy_class, reaction FROM allergies WHERE patient_id = %s ORDER BY id", (patient_id,)
    )
    meds = await db.fetch_all(
        "SELECT name, strength, dose, frequency FROM active_medications WHERE patient_id = %s ORDER BY id",
        (patient_id,),
    )
    return PatientContext(
        patient_id=row["patient_id"],
        name=row["name"],
        age=row["age"],
        sex=row["sex"],
        allergies=[Allergy(**a) for a in allergies] if row["allergies_known"] else None,
        active_medications=[ActiveMedication(**m) for m in meds] if row["medications_known"] else None,
    )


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
    db: Database, *, prescription_id: str, patient_id: str, entry_mode: str, created_by: str,
    extractor: str | None, image_path: str | None = None, image_media_type: str | None = None,
    image_width: int | None = None, image_height: int | None = None,
) -> None:
    await db.execute(
        """INSERT INTO prescriptions (prescription_id, patient_id, entry_mode, status, created_by, extractor,
                                      image_path, image_media_type, image_width, image_height,
                                      timings)
           VALUES (%s, %s, %s, 'processing', %s, %s, %s, %s, %s, %s,
                   jsonb_build_object('created', now()))""",
        (prescription_id, patient_id, entry_mode, created_by, extractor, image_path, image_media_type,
         image_width, image_height),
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


async def get_prescription(db: Database, prescription_id: str) -> dict | None:
    return await db.fetch_one(
        """SELECT p.*, pt.name AS patient_name FROM prescriptions p
           JOIN patients pt USING (patient_id) WHERE p.prescription_id = %s""",
        (prescription_id,),
    )


async def list_prescriptions(db: Database, statuses: list[str] | None = None, limit: int = 100) -> list[dict]:
    where, params = "", []
    if statuses:
        where, params = "WHERE p.status = ANY(%s)", [statuses]
    return await db.fetch_all(
        f"""SELECT p.prescription_id, p.patient_id, pt.name AS patient_name, p.entry_mode, p.status,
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
            FROM prescriptions p JOIN patients pt USING (patient_id)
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
                                  reason_code, note, kb_version)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (event.actor_id, event.actor_role, event.action, event.prescription_id, event.entity,
         Jsonb(event.before) if event.before is not None else None,
         Jsonb(event.after) if event.after is not None else None,
         event.reason_code, event.note, event.kb_version),
    )


async def list_audit(db: Database, prescription_id: str | None = None, limit: int = 500) -> list[dict]:
    if prescription_id:
        return await db.fetch_all(
            "SELECT * FROM audit_log WHERE prescription_id = %s ORDER BY id", (prescription_id,)
        )
    return await db.fetch_all("SELECT * FROM audit_log ORDER BY id DESC LIMIT %s", (limit,))
