"""Patient record entries and dispensing records.

Only `pharmalens.access` (and the seed, for synthetic patients) may use this module: it reads and writes
clinical data without any consent check (tests/test_access.py enforces this).

Entries are append-only: the database refuses deletes and changes to an entry's content. An entry can
be ended, marked as entered in error, or disputed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from psycopg.types.json import Jsonb

from .db import Database

KINDS = ("allergy", "medication", "condition", "vital", "no_known_allergies", "no_current_medications")
# A "none" statement and the entries it contradicts.
NONE_STATEMENT = {"allergy": "no_known_allergies", "medication": "no_current_medications"}
STATED_BY_NONE = {v: k for k, v in NONE_STATEMENT.items()}

_CURRENT = "status = 'active' AND (valid_until IS NULL OR valid_until > now())"


class Contradiction(Exception):
    """A "none" statement while the record lists entries of that kind."""


async def current_entries(db: Database, patient_id: str) -> list[dict]:
    """Entries that are true now, oldest first."""
    return await db.fetch_all(
        f"SELECT * FROM profile_entries WHERE patient_id = %s AND {_CURRENT} ORDER BY created_at, entry_id",
        (patient_id,),
    )


async def all_entries(db: Database, patient_id: str) -> list[dict]:
    """Every entry, including ended ones, newest first, with who added it (the patient's own view)."""
    return await db.fetch_all(
        f"""SELECT e.*, ({_CURRENT.replace('status', 'e.status').replace('valid_until', 'e.valid_until')}) AS current,
                   o.name AS organisation_name, a.display_name AS author_name
            FROM profile_entries e
            LEFT JOIN organisations o ON o.organisation_id = e.organisation_id
            LEFT JOIN accounts a ON a.account_id = e.author_id
            WHERE e.patient_id = %s ORDER BY e.created_at DESC, e.entry_id""",
        (patient_id,),
    )


async def get_entry(db: Database, entry_id: str) -> dict | None:
    return await db.fetch_one("SELECT * FROM profile_entries WHERE entry_id = %s", (entry_id,))


async def add_entry(
    db: Database, *, entry_id: str, patient_id: str, kind: str, body: dict[str, Any], source: str, origin: str,
    author_id: str | None = None, author_role: str | None = None, organisation_id: str | None = None,
    prescription_id: str | None = None, consent_grant_id: str | None = None, valid_until: datetime | None = None,
) -> bool:
    """Add an entry. Idempotent on entry_id (a graph node may re-run). Returns False if it already existed.

    An allergy or medicine ends the matching "none" statement; a "none" statement is refused while entries
    of that kind are current."""
    if kind not in KINDS:
        raise ValueError(f"unknown entry kind {kind!r}")
    async with db.pool.connection() as conn, conn.transaction():
        # One writer per patient at a time, so a "none" statement and a new entry cannot cross.
        await conn.execute("SELECT 1 FROM patients WHERE patient_id = %s FOR UPDATE", (patient_id,))
        if kind in STATED_BY_NONE:
            cursor = await conn.execute(
                f"SELECT 1 FROM profile_entries WHERE patient_id = %s AND kind = %s AND {_CURRENT} LIMIT 1",
                (patient_id, STATED_BY_NONE[kind]),
            )
            if await cursor.fetchone():
                raise Contradiction(f"The record lists {STATED_BY_NONE[kind].replace('_', ' ')} entries.")
        cursor = await conn.execute(
            """INSERT INTO profile_entries (entry_id, patient_id, kind, body, source, origin, author_id,
                                            organisation_id, prescription_id, consent_grant_id, valid_until)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (entry_id) DO NOTHING""",
            (entry_id, patient_id, kind, Jsonb(body), source, origin, author_id, organisation_id, prescription_id,
             consent_grant_id, valid_until),
        )
        if cursor.rowcount == 0:
            return False
        # A dispensed course (valid_until set) shows over a "none" statement while it lasts and leaves the
        # statement in place for when it ends; anything open-ended contradicts the statement and ends it.
        if kind in NONE_STATEMENT and valid_until is None:
            await conn.execute(
                f"""UPDATE profile_entries SET status = 'ended', ended_at = now(), ended_by = %s, ended_by_role = %s,
                           end_reason = %s, superseded_by = %s
                    WHERE patient_id = %s AND kind = %s AND {_CURRENT}""",
                (author_id or "system", author_role or source,
                 "An allergy was added to the record." if kind == "allergy" else "A medicine was added to the record.", entry_id,
                 patient_id, NONE_STATEMENT[kind]),
            )
    return True


async def end_entry(db: Database, entry_id: str, *, by: str, role: str, reason: str,
                    status: str = "ended", superseded_by: str | None = None) -> bool:
    """End an entry that is still active. Returns False if it was already ended."""
    assert status in ("ended", "entered_in_error")
    return await db.execute(
        """UPDATE profile_entries SET status = %s, ended_at = now(), ended_by = %s, ended_by_role = %s,
                  end_reason = %s, superseded_by = %s
           WHERE entry_id = %s AND status = 'active'""",
        (status, by, role, reason, superseded_by, entry_id),
    ) > 0


async def supersede_dispensed(db: Database, patient_id: str, catalogue_id: str, new_entry_id: str, by: str) -> None:
    """A medicine dispensed again replaces the earlier dispensed course of the same product."""
    await db.execute(
        f"""UPDATE profile_entries SET status = 'ended', ended_at = now(), ended_by = %s, ended_by_role = 'pharmacy',
                   end_reason = 'Dispensed again.', superseded_by = %s
            WHERE patient_id = %s AND kind = 'medication' AND origin = 'dispensed'
              AND body->>'catalogue_id' = %s AND entry_id <> %s AND {_CURRENT}""",
        (by, new_entry_id, patient_id, catalogue_id, new_entry_id),
    )


async def dispute_entry(db: Database, entry_id: str, *, by: str, note: str) -> bool:
    return await db.execute(
        "UPDATE profile_entries SET disputed_at = now(), disputed_by = %s, dispute_note = %s WHERE entry_id = %s",
        (by, note, entry_id),
    ) > 0


# --- dispensing ---------------------------------------------------------------------

async def create_dispense(
    db: Database, *, dispense_id: str, prescription_id: str, organisation_id: str, patient_id: str | None,
    consent_grant_id: str | None, pharmacist_id: str, decision: str, items: list[dict], added_to_record: bool,
) -> bool:
    return await db.execute(
        """INSERT INTO dispense_records (dispense_id, prescription_id, organisation_id, patient_id, consent_grant_id,
                                         pharmacist_id, decision, items, added_to_record)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (prescription_id) DO NOTHING""",
        (dispense_id, prescription_id, organisation_id, patient_id, consent_grant_id, pharmacist_id, decision,
         Jsonb(items), added_to_record),
    ) > 0


async def dispense_for_prescription(db: Database, prescription_id: str) -> dict | None:
    return await db.fetch_one("SELECT * FROM dispense_records WHERE prescription_id = %s", (prescription_id,))


async def dispenses_for_patient(db: Database, patient_id: str, limit: int = 100) -> list[dict]:
    return await db.fetch_all(
        """SELECT d.*, o.name AS organisation_name FROM dispense_records d
           JOIN organisations o USING (organisation_id)
           WHERE d.patient_id = %s ORDER BY d.created_at DESC LIMIT %s""",
        (patient_id, limit),
    )
