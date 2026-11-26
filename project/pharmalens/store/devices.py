"""Phones signed in to a PharmaLens app, and their push tokens."""

from __future__ import annotations

from .db import Database

_COLUMNS = "device_id, app, platform, label, push_token IS NOT NULL AS has_push, created_at, last_seen_at"


async def register(db: Database, *, device_id: str, account_id: str, app: str, platform: str,
                   push_token: str | None, label: str | None) -> dict:
    """Add a device, refresh it, or bring back one that signed out (for whoever signs in next). A push token
    another live device holds moves to this one."""
    async with db.pool.connection() as conn, conn.transaction():
        if push_token:
            await conn.execute(
                "UPDATE devices SET revoked_at = now() WHERE push_token = %s AND revoked_at IS NULL AND device_id <> %s",
                (push_token, device_id))
        await conn.execute(
            """INSERT INTO devices (device_id, account_id, app, platform, push_token, label)
               VALUES (%s, %s, %s, %s, %s, %s)
               ON CONFLICT (device_id) DO UPDATE SET account_id = EXCLUDED.account_id, app = EXCLUDED.app,
                   platform = EXCLUDED.platform, push_token = EXCLUDED.push_token, label = EXCLUDED.label,
                   last_seen_at = now(), revoked_at = NULL
               -- The same account again, or a phone that signed out (whoever signs in next).
               -- A phone signed in to another account is never taken over.
               WHERE devices.account_id = EXCLUDED.account_id OR devices.revoked_at IS NOT NULL""",
            (device_id, account_id, app, platform, push_token, label))
    row = await db.fetch_one(
        f"SELECT {_COLUMNS} FROM devices WHERE device_id = %s AND account_id = %s AND revoked_at IS NULL",
        (device_id, account_id))
    if row is None:
        raise LookupError("This device is registered to someone else, or was signed out.")
    return row


async def for_account(db: Database, account_id: str) -> list[dict]:
    return await db.fetch_all(
        f"SELECT {_COLUMNS} FROM devices WHERE account_id = %s AND revoked_at IS NULL ORDER BY last_seen_at DESC",
        (account_id,))


async def revoke(db: Database, device_id: str, account_id: str) -> bool:
    return await db.execute(
        "UPDATE devices SET revoked_at = now() WHERE device_id = %s AND account_id = %s AND revoked_at IS NULL",
        (device_id, account_id)) > 0


async def push_tokens(db: Database, account_id: str, app: str = "patient") -> list[str]:
    rows = await db.fetch_all(
        """SELECT push_token FROM devices
           WHERE account_id = %s AND app = %s AND revoked_at IS NULL AND push_token IS NOT NULL""",
        (account_id, app))
    return [r["push_token"] for r in rows]
