"""E-prescriptions: what a doctor signed, the patient's one-time codes, pharmacies' redemptions, the single
fill, and the outcomes reported back to the doctor. See db/migrations/007_e_prescriptions.sql."""

from __future__ import annotations

from typing import Any

from psycopg.types.json import Jsonb

from .db import Database

# "Expired" is worked out from the time, never stored, so nothing has to run for a prescription to expire.
_STATE = """CASE WHEN e.status = 'issued' AND e.expires_at <= now() THEN 'expired' ELSE e.status END"""


async def create(db: Database, *, e_prescription_id: str, organisation_id: str, doctor_id: str, doctor_name: str,
                 licence_number: str, patient_id: str, consent_grant_id: str, items: list[dict], note: str | None,
                 screening: dict, acknowledgements: list[dict], kb_version: str, content_hash: str, seal: str,
                 issued_at: Any, expires_at: Any) -> None:
    await db.execute(
        """INSERT INTO e_prescriptions (e_prescription_id, organisation_id, doctor_id, doctor_name, licence_number,
                                        patient_id, consent_grant_id, items, note, screening, acknowledgements,
                                        kb_version, content_hash, seal, issued_at, expires_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (e_prescription_id, organisation_id, doctor_id, doctor_name, licence_number, patient_id, consent_grant_id,
         Jsonb(items), note, Jsonb(screening), Jsonb(acknowledgements), kb_version, content_hash, seal, issued_at,
         expires_at))


_SELECT = f"""SELECT e.*, {_STATE} AS state, o.name AS clinic_name, p.name AS patient_name,
                     fo.name AS filled_by_name
              FROM e_prescriptions e
              JOIN organisations o ON o.organisation_id = e.organisation_id
              JOIN patients p ON p.patient_id = e.patient_id
              LEFT JOIN organisations fo ON fo.organisation_id = e.filled_by_org"""


async def get(db: Database, e_prescription_id: str) -> dict | None:
    return await db.fetch_one(f"{_SELECT} WHERE e.e_prescription_id = %s", (e_prescription_id,))


async def for_clinic(db: Database, organisation_id: str, limit: int = 200) -> list[dict]:
    """The clinic's e-prescriptions, newest first, with how many pharmacist decisions came back."""
    return await db.fetch_all(
        f"""SELECT e.e_prescription_id, e.doctor_id, e.doctor_name, e.patient_id, p.name AS patient_name, e.items,
                   e.issued_at, e.expires_at, {_STATE} AS state, e.filled_at, fo.name AS filled_by_name,
                   (SELECT count(*) FROM e_prescription_outcomes x
                     WHERE x.e_prescription_id = e.e_prescription_id) AS outcome_count,
                   (SELECT count(*) FROM e_prescription_outcomes x
                     WHERE x.e_prescription_id = e.e_prescription_id AND x.seen_at IS NULL) AS unseen_outcomes
            FROM e_prescriptions e
            JOIN patients p ON p.patient_id = e.patient_id
            LEFT JOIN organisations fo ON fo.organisation_id = e.filled_by_org
            WHERE e.organisation_id = %s ORDER BY e.issued_at DESC LIMIT %s""",
        (organisation_id, limit))


async def for_patient(db: Database, patient_id: str) -> list[dict]:
    return await db.fetch_all(f"{_SELECT} WHERE e.patient_id = %s ORDER BY e.issued_at DESC", (patient_id,))


async def cancel(db: Database, e_prescription_id: str, *, by: str, reason: str) -> dict | None:
    """Cancel an issued, unexpired e-prescription. None if it was not open to cancel."""
    return await db.fetch_one(
        """UPDATE e_prescriptions SET status = 'cancelled', cancelled_at = now(), cancelled_by = %s, cancel_reason = %s
           WHERE e_prescription_id = %s AND status = 'issued' AND expires_at > now() RETURNING *""",
        (by, reason, e_prescription_id))


async def fill(db: Database, e_prescription_id: str, *, organisation_id: str, prescription_id: str) -> bool:
    """Use up the one fill, atomically. True if this review holds it now (including a second call for the same
    review, so a re-run is safe); False if another review filled it, or it was cancelled or has expired."""
    row = await db.fetch_one(
        """UPDATE e_prescriptions SET status = 'filled', filled_at = now(), filled_by_org = %s,
                  filled_prescription_id = %s
           WHERE e_prescription_id = %s AND status = 'issued' AND expires_at > now() RETURNING e_prescription_id""",
        (organisation_id, prescription_id, e_prescription_id))
    if row:
        return True
    held = await db.fetch_one(
        "SELECT 1 FROM e_prescriptions WHERE e_prescription_id = %s AND filled_prescription_id = %s",
        (e_prescription_id, prescription_id))
    return held is not None


# --- the patient's one-time codes ---------------------------------------------------------

async def create_code(db: Database, *, code_hash: str, e_prescription_id: str, minutes: int) -> None:
    """A new code ends any unused code for the same e-prescription."""
    async with db.pool.connection() as conn, conn.transaction():
        await conn.execute(
            """UPDATE e_prescription_codes SET expires_at = LEAST(expires_at, now())
               WHERE e_prescription_id = %s AND used_at IS NULL""", (e_prescription_id,))
        await conn.execute(
            """INSERT INTO e_prescription_codes (code_hash, e_prescription_id, expires_at)
               VALUES (%s, %s, now() + make_interval(mins => %s))""", (code_hash, e_prescription_id, minutes))


async def claim_code(db: Database, code_hash: str, organisation_id: str) -> str | None:
    """Use a code once. Returns the e-prescription id, or None if unknown, used or expired."""
    row = await db.fetch_one(
        """UPDATE e_prescription_codes SET used_at = now(), used_by_org = %s
           WHERE code_hash = %s AND used_at IS NULL AND expires_at > now() RETURNING e_prescription_id""",
        (organisation_id, code_hash))
    return row["e_prescription_id"] if row else None


# --- pharmacies' redemptions -----------------------------------------------------------------

async def redeem(db: Database, *, redemption_id: str, e_prescription_id: str, organisation_id: str,
                 account_id: str, via: str, consent_request_id: str | None, hours: int) -> None:
    await db.execute(
        """INSERT INTO e_prescription_redemptions (redemption_id, e_prescription_id, organisation_id, account_id, via,
                                                   consent_request_id, expires_at)
           VALUES (%s, %s, %s, %s, %s, %s, now() + make_interval(hours => %s))""",
        (redemption_id, e_prescription_id, organisation_id, account_id, via, consent_request_id, hours))


async def live_redemption(db: Database, e_prescription_id: str, organisation_id: str) -> dict | None:
    return await db.fetch_one(
        """SELECT * FROM e_prescription_redemptions
           WHERE e_prescription_id = %s AND organisation_id = %s AND expires_at > now()
           ORDER BY created_at DESC LIMIT 1""", (e_prescription_id, organisation_id))


# --- outcomes back to the doctor ---------------------------------------------------------------

async def record_outcome(db: Database, *, prescription_id: str, e_prescription_id: str, organisation_id: str,
                         pharmacist_id: str, action: str, note: str | None, findings: list[dict]) -> bool:
    """Once per pharmacy review; True the first time."""
    row = await db.fetch_one(
        """INSERT INTO e_prescription_outcomes (prescription_id, e_prescription_id, organisation_id, pharmacist_id,
                                                action, note, findings)
           VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (prescription_id) DO NOTHING RETURNING prescription_id""",
        (prescription_id, e_prescription_id, organisation_id, pharmacist_id, action, note, Jsonb(findings)))
    return row is not None


async def outcomes(db: Database, e_prescription_id: str) -> list[dict]:
    return await db.fetch_all(
        """SELECT x.prescription_id, x.action, x.note, x.findings, x.created_at, x.seen_at,
                  o.name AS pharmacy_name, a.display_name AS pharmacist_name
           FROM e_prescription_outcomes x
           JOIN organisations o ON o.organisation_id = x.organisation_id
           JOIN accounts a ON a.account_id = x.pharmacist_id
           WHERE x.e_prescription_id = %s ORDER BY x.created_at""", (e_prescription_id,))


async def mark_outcomes_seen(db: Database, e_prescription_id: str) -> None:
    await db.execute("UPDATE e_prescription_outcomes SET seen_at = now() WHERE e_prescription_id = %s AND seen_at IS NULL",
                     (e_prescription_id,))
