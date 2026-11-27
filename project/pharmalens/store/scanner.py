"""Scanner phones, capture sessions, scans and patient share codes.

Every claim (a pairing code, a share code, an open session) is taken with a single conditional
UPDATE, so two phones scanning at once cannot both succeed.
"""

from __future__ import annotations

from psycopg.types.json import Jsonb

from .db import Database

# --- pairing -----------------------------------------------------------------------

async def create_pairing(db: Database, *, pairing_id: str, code_hash: str, account_id: str, organisation_id: str,
                         minutes: int) -> None:
    await db.execute(
        """INSERT INTO device_pairings (pairing_id, code_hash, account_id, organisation_id, expires_at)
           VALUES (%s, %s, %s, %s, now() + make_interval(mins => %s))""",
        (pairing_id, code_hash, account_id, organisation_id, minutes))


async def get_pairing(db: Database, pairing_id: str) -> dict | None:
    return await db.fetch_one(
        """SELECT p.*, d.label AS device_label, d.platform AS device_platform, (p.expires_at > now()) AS live
           FROM device_pairings p LEFT JOIN devices d USING (device_id) WHERE p.pairing_id = %s""", (pairing_id,))


async def claim_pairing(db: Database, code_hash: str, *, device_id: str, platform: str, label: str | None) -> dict | None:
    """Use a pairing code once: create the phone for that member. None if the code is unknown, used or expired."""
    async with db.pool.connection() as conn, conn.transaction():
        cursor = await conn.execute(
            """UPDATE device_pairings SET used_at = now()
               WHERE code_hash = %s AND used_at IS NULL AND expires_at > now()
               RETURNING pairing_id, account_id, organisation_id""",
            (code_hash,))
        row = await cursor.fetchone()
        if row is None:
            return None
        await conn.execute(
            """INSERT INTO devices (device_id, account_id, organisation_id, app, platform, label)
               VALUES (%s, %s, %s, 'scanner', %s, %s)""",
            (device_id, row["account_id"], row["organisation_id"], platform, label))
        await conn.execute("UPDATE device_pairings SET device_id = %s WHERE pairing_id = %s",
                           (device_id, row["pairing_id"]))
    return row


async def live_scanner_device(db: Database, device_id: str) -> dict | None:
    return await db.fetch_one(
        """SELECT * FROM devices WHERE device_id = %s AND app = 'scanner' AND revoked_at IS NULL""", (device_id,))


async def scanner_devices(db: Database, organisation_id: str, account_id: str | None = None) -> list[dict]:
    where, params = "d.organisation_id = %s AND d.app = 'scanner' AND d.revoked_at IS NULL", [organisation_id]
    if account_id:
        where += " AND d.account_id = %s"
        params.append(account_id)
    return await db.fetch_all(
        f"""SELECT d.device_id, d.account_id, a.display_name AS member_name, d.platform, d.label, d.created_at,
                   d.last_seen_at
            FROM devices d JOIN accounts a USING (account_id) WHERE {where} ORDER BY d.created_at DESC""",
        tuple(params))


async def revoke_scanner_device(db: Database, device_id: str) -> bool:
    """Unpair a phone: it stops working on its next request, and its refresh tokens end."""
    async with db.pool.connection() as conn, conn.transaction():
        cursor = await conn.execute(
            "UPDATE devices SET revoked_at = now() WHERE device_id = %s AND app = 'scanner' AND revoked_at IS NULL",
            (device_id,))
        await conn.execute(
            "UPDATE refresh_tokens SET revoked_at = COALESCE(revoked_at, now()) WHERE device_id = %s", (device_id,))
    return cursor.rowcount > 0


async def revoke_member_scanners(db: Database, account_id: str, organisation_id: str) -> list[str]:
    rows = await db.fetch_all(
        """SELECT device_id FROM devices WHERE account_id = %s AND organisation_id = %s AND app = 'scanner'
           AND revoked_at IS NULL""", (account_id, organisation_id))
    for row in rows:
        await revoke_scanner_device(db, row["device_id"])
    return [r["device_id"] for r in rows]


async def touch_device(db: Database, device_id: str) -> None:
    await db.execute("UPDATE devices SET last_seen_at = now() WHERE device_id = %s", (device_id,))


# --- capture sessions ----------------------------------------------------------------

# A page that has not checked in for this long is treated as closed.
_PAGE_ALIVE = "last_seen_at > now() - interval '15 seconds'"

async def open_session(db: Database, *, session_id: str, organisation_id: str, account_id: str, purpose: str,
                       minutes: int) -> None:
    await db.execute(
        """INSERT INTO capture_sessions (session_id, organisation_id, account_id, purpose, status, expires_at)
           VALUES (%s, %s, %s, %s, 'open', now() + make_interval(mins => %s))""",
        (session_id, organisation_id, account_id, purpose, minutes))


async def get_session(db: Database, session_id: str) -> dict | None:
    return await db.fetch_one(
        "SELECT *, (status = 'open' AND expires_at > now()) AS waiting FROM capture_sessions WHERE session_id = %s",
        (session_id,))


async def page_checked_in(db: Database, session_id: str) -> None:
    """The page is still open: waiting for a scan, or holding the one it received."""
    await db.execute("UPDATE capture_sessions SET last_seen_at = now() WHERE session_id = %s AND status <> 'cancelled'",
                     (session_id,))


async def open_sessions_for(db: Database, account_id: str, organisation_id: str) -> list[dict]:
    return await db.fetch_all(
        f"""SELECT session_id, purpose, created_at, expires_at FROM capture_sessions
           WHERE account_id = %s AND organisation_id = %s AND status = 'open' AND expires_at > now()
             AND {_PAGE_ALIVE}
           ORDER BY created_at DESC""", (account_id, organisation_id))


async def cancel_session(db: Database, session_id: str, account_id: str) -> None:
    await db.execute(
        "UPDATE capture_sessions SET status = 'cancelled' WHERE session_id = %s AND account_id = %s AND status = 'open'",
        (session_id, account_id))


async def fill_session(db: Database, session_id: str, *, account_id: str, organisation_id: str, purpose: str,
                       scan_id: str) -> bool:
    """Claim an open session for a scan. Only the member who opened it, in that organisation, can fill it."""
    return await db.execute(
        f"""UPDATE capture_sessions SET status = 'filled', scan_id = %s
           WHERE session_id = %s AND account_id = %s AND organisation_id = %s AND purpose = %s
             AND status = 'open' AND expires_at > now() AND {_PAGE_ALIVE}""",
        (scan_id, session_id, account_id, organisation_id, purpose)) > 0


# --- scans -----------------------------------------------------------------------------

async def create_scan(db: Database, *, scan_id: str, organisation_id: str, account_id: str, device_id: str, kind: str,
                      hours: int, image_path: str | None = None, image_media_type: str | None = None,
                      image_width: int | None = None, image_height: int | None = None, quality: dict | None = None,
                      consent_request_id: str | None = None, e_prescription_id: str | None = None) -> None:
    await db.execute(
        """INSERT INTO scans (scan_id, organisation_id, account_id, device_id, kind, image_path, image_media_type,
                              image_width, image_height, quality, consent_request_id, e_prescription_id, status,
                              expires_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'waiting', now() + make_interval(hours => %s))""",
        (scan_id, organisation_id, account_id, device_id, kind, image_path, image_media_type, image_width,
         image_height, Jsonb(quality) if quality is not None else None, consent_request_id, e_prescription_id, hours))


async def link_scan_to_session(db: Database, scan_id: str, session_id: str) -> None:
    await db.execute("UPDATE scans SET session_id = %s WHERE scan_id = %s", (session_id, scan_id))


async def get_scan(db: Database, scan_id: str, organisation_id: str) -> dict | None:
    return await db.fetch_one(
        """SELECT s.*, a.display_name AS member_name, (s.status = 'waiting' AND s.expires_at > now()) AS usable
           FROM scans s JOIN accounts a USING (account_id) WHERE s.scan_id = %s AND s.organisation_id = %s""",
        (scan_id, organisation_id))


async def tray(db: Database, organisation_id: str) -> list[dict]:
    """Unused scans nobody is looking at: sent with no page waiting, or sent to a page that has since closed
    (it stopped checking in) without using it."""
    return await db.fetch_all(
        """SELECT s.scan_id, s.kind, s.created_at, s.expires_at, s.quality, s.consent_request_id, s.e_prescription_id,
                  s.image_width,
                  s.image_height, a.display_name AS member_name, (s.session_id IS NOT NULL) AS returned
           FROM scans s JOIN accounts a USING (account_id)
           LEFT JOIN capture_sessions c ON c.session_id = s.session_id
           WHERE s.organisation_id = %s AND s.status = 'waiting' AND s.expires_at > now()
             AND (s.session_id IS NULL OR c.last_seen_at <= now() - interval '15 seconds')
           ORDER BY s.created_at DESC LIMIT 50""", (organisation_id,))


async def finish_scan(db: Database, scan_id: str, organisation_id: str, status: str) -> dict | None:
    """Mark a waiting scan used or discarded, once. Returns the scan, or None if it was not waiting."""
    assert status in ("used", "discarded")
    return await db.fetch_one(
        """UPDATE scans SET status = %s, used_at = now()
           WHERE scan_id = %s AND organisation_id = %s AND status = 'waiting' AND expires_at > now()
           RETURNING *""", (status, scan_id, organisation_id))


async def expire_scans(db: Database) -> list[str]:
    """End scans nobody used in time; returns their image paths so the files can be deleted."""
    rows = await db.fetch_all(
        """UPDATE scans SET status = 'expired' WHERE status = 'waiting' AND expires_at <= now()
           RETURNING image_path""")
    return [r["image_path"] for r in rows if r["image_path"]]


# --- patient share codes ----------------------------------------------------------------

async def create_share_code(db: Database, *, code_hash: str, patient_id: str, minutes: int) -> None:
    """A new code ends any code the patient made before."""
    async with db.pool.connection() as conn, conn.transaction():
        await conn.execute(
            "UPDATE consent_share_codes SET expires_at = LEAST(expires_at, now()) WHERE patient_id = %s AND used_at IS NULL",
            (patient_id,))
        await conn.execute(
            """INSERT INTO consent_share_codes (code_hash, patient_id, expires_at)
               VALUES (%s, %s, now() + make_interval(mins => %s))""", (code_hash, patient_id, minutes))


async def claim_share_code(db: Database, code_hash: str, organisation_id: str) -> str | None:
    """Use a patient's code once. Returns the patient id, or None if unknown, used or expired."""
    row = await db.fetch_one(
        """UPDATE consent_share_codes SET used_at = now(), used_by_org = %s
           WHERE code_hash = %s AND used_at IS NULL AND expires_at > now() RETURNING patient_id""",
        (organisation_id, code_hash))
    return row["patient_id"] if row else None
