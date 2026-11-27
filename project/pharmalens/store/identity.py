"""Accounts, organisations, memberships, licences, refresh tokens and one-time codes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .db import Database


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --- accounts ---------------------------------------------------------------------

async def create_account(
    db: Database, *, account_id: str, email: str, display_name: str, kind: str, status: str,
    password_hash: str | None, phone: str | None = None, email_verified: bool = False,
) -> None:
    await db.execute(
        """INSERT INTO accounts (account_id, email, phone, display_name, password_hash, kind, status,
                                 email_verified_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, CASE WHEN %s THEN now() END)""",
        (account_id, email.strip(), phone, display_name.strip(), password_hash, kind, status, email_verified),
    )


async def upsert_demo_account(
    db: Database, *, account_id: str, email: str, display_name: str, kind: str, password_hash: str,
) -> None:
    await db.execute(
        """INSERT INTO accounts (account_id, email, display_name, password_hash, kind, status, email_verified_at)
           VALUES (%s, %s, %s, %s, %s, 'active', now())
           ON CONFLICT (account_id) DO UPDATE SET email = EXCLUDED.email, display_name = EXCLUDED.display_name,
               password_hash = EXCLUDED.password_hash, kind = EXCLUDED.kind""",
        (account_id, email, display_name, password_hash, kind),
    )


async def get_account(db: Database, account_id: str) -> dict | None:
    return await db.fetch_one("SELECT * FROM accounts WHERE account_id = %s", (account_id,))


async def find_account_for_login(db: Database, identifier: str) -> dict | None:
    """By email; seeded demo accounts can also be reached by their short id (e.g. 'staff')."""
    value = identifier.strip()
    return await db.fetch_one(
        "SELECT * FROM accounts WHERE lower(email) = lower(%s) OR account_id = %s LIMIT 1", (value, value)
    )


async def find_account_by_email(db: Database, email: str) -> dict | None:
    return await db.fetch_one("SELECT * FROM accounts WHERE lower(email) = lower(%s)", (email.strip(),))


async def set_account_status(db: Database, account_id: str, status: str, reason: str | None = None) -> None:
    await db.execute(
        "UPDATE accounts SET status = %s, status_reason = %s WHERE account_id = %s", (status, reason, account_id)
    )


async def mark_email_verified(db: Database, account_id: str) -> None:
    await db.execute(
        """UPDATE accounts SET email_verified_at = COALESCE(email_verified_at, now()),
                  status = CASE WHEN status = 'pending_email' THEN 'active' ELSE status END
           WHERE account_id = %s""",
        (account_id,),
    )


async def set_password(db: Database, account_id: str, password_hash: str, *, activate: bool = False) -> None:
    await db.execute(
        """UPDATE accounts SET password_hash = %s,
                  status = CASE WHEN %s AND status = 'invited' THEN 'active' ELSE status END,
                  email_verified_at = CASE WHEN %s THEN COALESCE(email_verified_at, now()) ELSE email_verified_at END
           WHERE account_id = %s""",
        (password_hash, activate, activate, account_id),
    )


async def touch_login(db: Database, account_id: str) -> None:
    await db.execute("UPDATE accounts SET last_login_at = now() WHERE account_id = %s", (account_id,))


async def search_accounts(db: Database, query: str = "", kind: str | None = None, limit: int = 100) -> list[dict]:
    where, params = ["TRUE"], []
    if query.strip():
        where.append("(a.email ILIKE %s OR a.display_name ILIKE %s OR a.account_id = %s)")
        like = f"%{query.strip()}%"
        params += [like, like, query.strip()]
    if kind:
        where.append("a.kind = %s")
        params.append(kind)
    return await db.fetch_all(
        f"""SELECT a.account_id, a.email, a.display_name, a.kind, a.status, a.status_reason, a.created_at,
                   a.last_login_at, a.email_verified_at IS NOT NULL AS email_verified,
                   COALESCE((SELECT json_agg(json_build_object('organisation_id', m.organisation_id, 'name', o.name,
                                                               'roles', m.roles, 'status', m.status))
                             FROM memberships m JOIN organisations o USING (organisation_id)
                             WHERE m.account_id = a.account_id), '[]') AS memberships,
                   (SELECT p.patient_id FROM patients p WHERE p.account_id = a.account_id) AS patient_id
            FROM accounts a WHERE {' AND '.join(where)} ORDER BY a.created_at DESC LIMIT %s""",
        (*params, limit),
    )


# --- organisations and memberships --------------------------------------------------

async def create_organisation(
    db: Database, *, organisation_id: str, kind: str, name: str, licence_number: str,
    address: str | None, phone: str | None, status: str = "pending",
) -> None:
    await db.execute(
        """INSERT INTO organisations (organisation_id, kind, name, licence_number, address, phone, status)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (organisation_id) DO NOTHING""",
        (organisation_id, kind, name.strip(), licence_number.strip(), address, phone, status),
    )


async def get_organisation(db: Database, organisation_id: str) -> dict | None:
    return await db.fetch_one("SELECT * FROM organisations WHERE organisation_id = %s", (organisation_id,))


async def set_organisation_status(
    db: Database, organisation_id: str, status: str, reviewer: str, reason: str | None = None
) -> None:
    await db.execute(
        """UPDATE organisations SET status = %s, status_reason = %s, reviewed_by = %s, reviewed_at = now()
           WHERE organisation_id = %s""",
        (status, reason, reviewer, organisation_id),
    )


async def list_organisations(db: Database, status: str | None = None, limit: int = 200) -> list[dict]:
    where, params = "", []
    if status:
        where, params = "WHERE o.status = %s", [status]
    return await db.fetch_all(
        f"""SELECT o.*,
                   (SELECT count(*) FROM memberships m WHERE m.organisation_id = o.organisation_id
                        AND m.status = 'active') AS member_count
            FROM organisations o {where} ORDER BY o.created_at DESC LIMIT %s""",
        (*params, limit),
    )


async def upsert_membership(
    db: Database, account_id: str, organisation_id: str, roles: list[str], added_by: str | None = None
) -> None:
    await db.execute(
        """INSERT INTO memberships (account_id, organisation_id, roles, status, added_by)
           VALUES (%s, %s, %s, 'active', %s)
           ON CONFLICT (account_id, organisation_id) DO UPDATE SET roles = EXCLUDED.roles, status = 'active'""",
        (account_id, organisation_id, roles, added_by),
    )


async def remove_membership(db: Database, account_id: str, organisation_id: str) -> int:
    return await db.execute(
        "UPDATE memberships SET status = 'removed' WHERE account_id = %s AND organisation_id = %s AND status = 'active'",
        (account_id, organisation_id),
    )


async def memberships_of(db: Database, account_id: str) -> list[dict]:
    return await db.fetch_all(
        """SELECT m.organisation_id, m.roles, o.name, o.kind, o.status AS organisation_status
           FROM memberships m JOIN organisations o USING (organisation_id)
           WHERE m.account_id = %s AND m.status = 'active' ORDER BY m.created_at""",
        (account_id,),
    )


async def members_of(db: Database, organisation_id: str) -> list[dict]:
    return await db.fetch_all(
        """SELECT a.account_id, a.email, a.display_name, a.status AS account_status, m.roles, m.created_at,
                  COALESCE((SELECT json_agg(json_build_object('licence_id', l.licence_id, 'kind', l.kind,
                                                              'number', l.number, 'status', l.status))
                            FROM professional_licences l WHERE l.account_id = a.account_id), '[]') AS licences
           FROM memberships m JOIN accounts a USING (account_id)
           WHERE m.organisation_id = %s AND m.status = 'active' ORDER BY m.created_at""",
        (organisation_id,),
    )


async def principal_row(db: Database, account_id: str, organisation_id: str | None) -> dict | None:
    """Everything a request needs to authorise: read on every request so a suspension applies at once."""
    return await db.fetch_one(
        """SELECT a.account_id, a.display_name, a.email, a.kind, a.status AS account_status,
                  m.roles, o.organisation_id, o.name AS organisation_name, o.kind AS organisation_kind,
                  o.status AS organisation_status,
                  ARRAY(SELECT DISTINCT l.kind FROM professional_licences l WHERE l.account_id = a.account_id
                        AND l.status = 'verified') AS verified_licences
           FROM accounts a
           LEFT JOIN memberships m ON m.account_id = a.account_id AND m.organisation_id = %s AND m.status = 'active'
           LEFT JOIN organisations o ON o.organisation_id = m.organisation_id
           WHERE a.account_id = %s""",
        (organisation_id, account_id),
    )


# --- licences ---------------------------------------------------------------------

async def create_licence(
    db: Database, *, licence_id: str, account_id: str, kind: str, number: str,
    document_path: str | None, document_type: str | None, status: str = "pending",
) -> None:
    await db.execute(
        """INSERT INTO professional_licences (licence_id, account_id, kind, number, document_path, document_type, status)
           VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (licence_id) DO NOTHING""",
        (licence_id, account_id, kind, number.strip(), document_path, document_type, status),
    )


async def get_licence(db: Database, licence_id: str) -> dict | None:
    return await db.fetch_one("SELECT * FROM professional_licences WHERE licence_id = %s", (licence_id,))


async def set_licence_status(db: Database, licence_id: str, status: str, reviewer: str, reason: str | None) -> None:
    await db.execute(
        """UPDATE professional_licences SET status = %s, status_reason = %s, reviewed_by = %s, reviewed_at = now()
           WHERE licence_id = %s""",
        (status, reason, reviewer, licence_id),
    )


async def pending_registrations(db: Database) -> dict[str, list[dict]]:
    organisations = await db.fetch_all(
        """SELECT o.*,
                  COALESCE((SELECT json_agg(json_build_object('account_id', a.account_id, 'email', a.email,
                                                              'display_name', a.display_name, 'roles', m.roles,
                                                              'account_status', a.status))
                            FROM memberships m JOIN accounts a USING (account_id)
                            WHERE m.organisation_id = o.organisation_id AND m.status = 'active'), '[]') AS members
           FROM organisations o WHERE o.status = 'pending' ORDER BY o.created_at"""
    )
    licences = await db.fetch_all(
        """SELECT l.licence_id, l.account_id, l.kind, l.number, l.status, l.created_at,
                  l.document_path IS NOT NULL AS has_document, a.display_name, a.email, a.status AS account_status
           FROM professional_licences l JOIN accounts a USING (account_id)
           WHERE l.status = 'pending' ORDER BY l.created_at"""
    )
    return {"organisations": organisations, "licences": licences}


# --- refresh tokens -----------------------------------------------------------------

async def store_refresh_token(
    db: Database, token_hash: str, family_id: str, account_id: str, organisation_id: str | None, days: int,
    *, token_type: str = "access", device_id: str | None = None,
) -> None:
    await db.execute(
        """INSERT INTO refresh_tokens (token_hash, family_id, account_id, organisation_id, expires_at, token_type,
                                       device_id)
           VALUES (%s, %s, %s, %s, now() + make_interval(days => %s), %s, %s)""",
        (token_hash, family_id, account_id, organisation_id, days, token_type, device_id),
    )


async def use_refresh_token(db: Database, token_hash: str) -> tuple[str, dict | None]:
    """Mark a refresh token used. Returns (outcome, row): ok, unknown, expired or reused.
    Reuse of an already-used token revokes the whole family (it was probably stolen)."""
    async with db.pool.connection() as conn, conn.transaction():
        cursor = await conn.execute("SELECT * FROM refresh_tokens WHERE token_hash = %s FOR UPDATE", (token_hash,))
        row = await cursor.fetchone()
        if row is None:
            return "unknown", None
        if row["used_at"] is not None or row["revoked_at"] is not None:
            await conn.execute(
                "UPDATE refresh_tokens SET revoked_at = COALESCE(revoked_at, now()) WHERE family_id = %s",
                (row["family_id"],),
            )
            return "reused", row
        if row["expires_at"] <= _now():
            return "expired", row
        await conn.execute("UPDATE refresh_tokens SET used_at = now() WHERE token_hash = %s", (token_hash,))
        return "ok", row


async def revoke_refresh_family(db: Database, family_id: str) -> None:
    await db.execute(
        "UPDATE refresh_tokens SET revoked_at = COALESCE(revoked_at, now()) WHERE family_id = %s", (family_id,)
    )


async def revoke_refresh_tokens_of(db: Database, account_id: str) -> None:
    await db.execute(
        "UPDATE refresh_tokens SET revoked_at = COALESCE(revoked_at, now()) WHERE account_id = %s", (account_id,)
    )


# --- one-time codes -----------------------------------------------------------------

async def create_challenge(
    db: Database, *, challenge_id: str, purpose: str, subject_id: str, code_hash: str, minutes: int
) -> None:
    await db.execute(
        """INSERT INTO otp_challenges (challenge_id, purpose, subject_id, code_hash, expires_at)
           VALUES (%s, %s, %s, %s, now() + make_interval(mins => %s))""",
        (challenge_id, purpose, subject_id, code_hash, minutes),
    )


async def get_challenge(db: Database, challenge_id: str) -> dict | None:
    return await db.fetch_one("SELECT * FROM otp_challenges WHERE challenge_id = %s", (challenge_id,))


async def latest_challenge(db: Database, purpose: str, subject_id: str) -> dict | None:
    return await db.fetch_one(
        """SELECT * FROM otp_challenges WHERE purpose = %s AND subject_id = %s
           ORDER BY created_at DESC LIMIT 1""",
        (purpose, subject_id),
    )


async def record_attempt(db: Database, challenge_id: str, *, success: bool) -> dict[str, Any] | None:
    """Count an attempt; on success, consume the challenge. Returns the updated row."""
    return await db.fetch_one(
        """UPDATE otp_challenges SET attempts = attempts + 1,
                  consumed_at = CASE WHEN %s THEN now() ELSE consumed_at END
           WHERE challenge_id = %s RETURNING *""",
        (success, challenge_id),
    )


def challenge_usable(row: dict | None, max_attempts: int) -> str | None:
    """None if the challenge can still be answered, else why not."""
    if row is None:
        return "unknown"
    if row["consumed_at"] is not None:
        return "used"
    if row["expires_at"] <= _now():
        return "expired"
    if row["attempts"] >= max_attempts:
        return "locked"
    return None


def in_hours(hours: int) -> datetime:
    return _now() + timedelta(hours=hours)
