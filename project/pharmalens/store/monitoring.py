"""Monitoring alerts and access pauses."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from psycopg.types.json import Jsonb

from ..security import new_id
from .db import Database

_ALERT_VIEW = """
    SELECT a.*, acc.display_name AS account_name, acc.email AS account_email, o.name AS organisation_name,
           o.kind AS organisation_kind, rv.display_name AS reviewed_by_name,
           (SELECT row_to_json(p) FROM (SELECT pause_id, started_at, lifted_at FROM access_pauses
                                        WHERE alert_id = a.alert_id ORDER BY started_at DESC LIMIT 1) p) AS pause
    FROM monitor_alerts a
    LEFT JOIN accounts acc ON acc.account_id = a.account_id
    LEFT JOIN organisations o ON o.organisation_id = a.organisation_id
    LEFT JOIN accounts rv ON rv.account_id = a.reviewed_by
"""


async def last_reviewed(db: Database, rule: str, subject_key: str) -> datetime | None:
    row = await db.fetch_one(
        "SELECT max(reviewed_at) AS at FROM monitor_alerts WHERE rule = %s AND subject_key = %s AND status <> 'open'",
        (rule, subject_key))
    return row["at"] if row else None


async def open_alert(db: Database, rule: str, subject_key: str) -> dict | None:
    return await db.fetch_one("SELECT * FROM monitor_alerts WHERE rule = %s AND subject_key = %s AND status = 'open'",
                              (rule, subject_key))


async def create_alert(db: Database, *, rule: str, subject_kind: str, subject_key: str, account_id: str | None,
                       organisation_id: str | None, patient_id: str | None, severity: str, metrics: dict[str, Any],
                       window_start: datetime, window_end: datetime) -> str | None:
    """A new open alert; None if one is already open for this rule and subject (another run got there first)."""
    alert_id = new_id("mal")
    row = await db.fetch_one(
        """INSERT INTO monitor_alerts (alert_id, rule, subject_kind, subject_key, account_id, organisation_id,
                                       patient_id, severity, metrics, window_start, window_end)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (rule, subject_key) WHERE status = 'open' DO NOTHING
           RETURNING alert_id""",
        (alert_id, rule, subject_kind, subject_key, account_id, organisation_id, patient_id, severity,
         Jsonb(metrics), window_start, window_end))
    return row["alert_id"] if row else None


async def update_alert(db: Database, alert_id: str, *, severity: str, metrics: dict[str, Any],
                       window_end: datetime) -> None:
    await db.execute(
        """UPDATE monitor_alerts SET severity = %s, metrics = %s, window_end = %s, updated_at = now()
           WHERE alert_id = %s AND status = 'open'""",
        (severity, Jsonb(metrics), window_end, alert_id))


async def set_triage(db: Database, alert_id: str, triage: dict[str, Any]) -> None:
    await db.execute("UPDATE monitor_alerts SET triage = %s WHERE alert_id = %s AND status = 'open'",
                     (Jsonb(triage), alert_id))


async def review_alert(db: Database, alert_id: str, *, status: str, by: str, note: str) -> bool:
    return await db.execute(
        """UPDATE monitor_alerts SET status = %s, reviewed_by = %s, reviewed_at = now(), review_note = %s,
                                     updated_at = now()
           WHERE alert_id = %s AND status = 'open'""",
        (status, by, note, alert_id)) == 1


async def get_alert(db: Database, alert_id: str) -> dict | None:
    return await db.fetch_one(_ALERT_VIEW + " WHERE a.alert_id = %s", (alert_id,))


async def list_alerts(db: Database, status: str | None, limit: int = 200) -> list[dict]:
    where, params = ("WHERE a.status = %s", (status,)) if status else ("", ())
    return await db.fetch_all(
        _ALERT_VIEW + f""" {where}
        ORDER BY (a.status = 'open') DESC,
                 CASE a.severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,
                 coalesce((a.triage->>'priority')::int, 9), a.raised_at DESC
        LIMIT %s""", (*params, limit))


async def open_alerts(db: Database) -> list[dict]:
    return await db.fetch_all("SELECT * FROM monitor_alerts WHERE status = 'open' ORDER BY raised_at")


# --- pauses --------------------------------------------------------------------------------

async def live_pause(db: Database, account_id: str, organisation_id: str | None) -> dict | None:
    if not organisation_id:
        return None
    return await db.fetch_one(
        "SELECT * FROM access_pauses WHERE account_id = %s AND organisation_id = %s AND lifted_at IS NULL",
        (account_id, organisation_id))


async def start_pause(db: Database, *, account_id: str, organisation_id: str, alert_id: str | None, reason: str,
                      started_by: str) -> str | None:
    """A new pause; None if the member is already paused."""
    pause_id = new_id("pau")
    row = await db.fetch_one(
        """INSERT INTO access_pauses (pause_id, account_id, organisation_id, alert_id, reason, started_by)
           VALUES (%s, %s, %s, %s, %s, %s)
           ON CONFLICT (account_id, organisation_id) WHERE lifted_at IS NULL DO NOTHING
           RETURNING pause_id""",
        (pause_id, account_id, organisation_id, alert_id, reason, started_by))
    return row["pause_id"] if row else None


async def get_pause(db: Database, pause_id: str) -> dict | None:
    return await db.fetch_one("SELECT * FROM access_pauses WHERE pause_id = %s", (pause_id,))


async def lift_pause(db: Database, pause_id: str, *, by: str, note: str) -> bool:
    return await db.execute(
        "UPDATE access_pauses SET lifted_at = now(), lifted_by = %s, lift_note = %s "
        "WHERE pause_id = %s AND lifted_at IS NULL", (by, note, pause_id)) == 1


async def live_pauses(db: Database) -> list[dict]:
    return await db.fetch_all(
        """SELECT p.*, acc.display_name AS account_name, acc.email AS account_email, o.name AS organisation_name,
                  a.rule, a.status AS alert_status
           FROM access_pauses p
           JOIN accounts acc ON acc.account_id = p.account_id
           JOIN organisations o ON o.organisation_id = p.organisation_id
           LEFT JOIN monitor_alerts a ON a.alert_id = p.alert_id
           WHERE p.lifted_at IS NULL ORDER BY p.started_at DESC""")
