"""One monitoring run: evaluate the rules, record alerts, pause members at hard thresholds, then (separately)
ask the triage provider to rank the open alerts."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from ..config import Settings
from ..contracts.audit import AuditEvent
from ..notify import Notifier
from ..store import monitoring as store
from ..store import repo
from ..store.db import Database
from .rules import RULES, RULES_BY_CODE, Hit, Limits, evaluate
from .triage import get_triage_provider, triage_open_alerts

log = logging.getLogger("pharmalens.monitoring")

MONITOR = {"id": "monitor", "role": "system"}
_LOCK_KEY = 5_310_442  # one run at a time, across processes
_SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2}


@dataclass
class RunSummary:
    ran: bool
    hits: int = 0
    raised: int = 0
    updated: int = 0
    paused: int = 0
    triaged: int = 0


async def _audit(db: Database, action: str, **fields) -> None:
    # No organisation_id or patient_id columns: these rows stay out of organisations' and patients' views.
    await repo.audit(db, AuditEvent(actor_id=MONITOR["id"], actor_role=MONITOR["role"], action=action, **fields))


async def _admin_emails(db: Database) -> list[str]:
    rows = await db.fetch_all("SELECT email FROM accounts WHERE kind = 'admin' AND status = 'active'")
    return [row["email"] for row in rows]


async def _pause(db: Database, notifier: Notifier, hit: Hit, alert_id: str) -> bool:
    assert hit.account_id and hit.organisation_id
    rule = RULES_BY_CODE[hit.rule]
    # After a lift the rule counts only later events (rules._REVIEWED), so this is a new reason to pause.
    pause_id = await store.start_pause(db, account_id=hit.account_id, organisation_id=hit.organisation_id,
                                       alert_id=alert_id, reason=rule.title, started_by=MONITOR["id"])
    if pause_id is None:
        return False
    await _audit(db, "monitor.access_paused", entity=f"account:{hit.account_id}",
                 after={"pause_id": pause_id, "alert_id": alert_id, "rule": hit.rule,
                        "organisation_id": hit.organisation_id})
    member = await db.fetch_one(
        """SELECT a.email, o.name AS organisation_name FROM accounts a, organisations o
           WHERE a.account_id = %s AND o.organisation_id = %s""", (hit.account_id, hit.organisation_id))
    if member:
        notifier.email(member["email"], "Your access to patient records on PharmaLens is paused",
                       f"An automatic check paused your access to patient records at {member['organisation_name']} "
                       "while a PharmaLens administrator reviews recent activity. You can still screen prescriptions "
                       "without a patient's record. If you think this is a mistake, reply to this email.")
    for address in await _admin_emails(db):
        notifier.email(address, "PharmaLens monitoring: a member's access was paused",
                       "An automatic check paused one member's access to patient records. Review it in the admin "
                       "console under Monitoring.")
    return True


async def record_hits(db: Database, notifier: Notifier, hits: list[Hit]) -> RunSummary:
    summary = RunSummary(ran=True, hits=len(hits))
    for hit in hits:
        existing = await store.open_alert(db, hit.rule, hit.subject_key)
        if existing is None:
            alert_id = await store.create_alert(
                db, rule=hit.rule, subject_kind=hit.subject_kind, subject_key=hit.subject_key,
                account_id=hit.account_id, organisation_id=hit.organisation_id, patient_id=hit.patient_id,
                severity=hit.severity, metrics=hit.metrics, window_start=hit.window_start,
                window_end=hit.window_end)
            if alert_id is None:
                continue
            summary.raised += 1
            await _audit(db, "monitor.alert_raised", entity=f"alert:{alert_id}",
                         after={"rule": hit.rule, "severity": hit.severity, "subject_kind": hit.subject_kind})
        else:
            alert_id = existing["alert_id"]
            # An open alert can grow more severe as counts rise, never less while it is open.
            severity = max(existing["severity"], hit.severity, key=_SEVERITY_RANK.__getitem__)
            await store.update_alert(db, alert_id, severity=severity, metrics=hit.metrics, window_end=hit.window_end)
            summary.updated += 1
        if hit.pause and hit.subject_kind == "member" and await _pause(db, notifier, hit, alert_id):
            summary.paused += 1
    return summary


async def run_checks(db: Database, settings: Settings, notifier: Notifier, *, limits: Limits | None = None,
                     now: datetime | None = None, triage: bool = True) -> RunSummary:
    """Evaluate every rule once. Skips (ran=False) if another run holds the lock."""
    async with db.pool.connection() as conn:
        locked = (await (await conn.execute("SELECT pg_try_advisory_lock(%s) AS ok", (_LOCK_KEY,))).fetchone())["ok"]
        if not locked:
            return RunSummary(ran=False)
        try:
            hits = await evaluate(db, limits or Limits.from_settings(settings), now or datetime.now(timezone.utc))
            summary = await record_hits(db, notifier, hits)
        finally:
            await conn.execute("SELECT pg_advisory_unlock(%s)", (_LOCK_KEY,))
    # Triage comes after the alerts and pauses are stored, and cannot change them.
    if triage:
        try:
            provider = get_triage_provider(settings)
        except Exception:
            log.exception("monitoring triage provider could not start")
            provider = None
        summary.triaged = await triage_open_alerts(db, provider, {r.code: r.describe for r in RULES})
    if summary.raised or summary.paused:
        log.info("monitoring: %s", asdict(summary))
    return summary


async def run_if_due(db: Database, settings: Settings, notifier: Notifier) -> RunSummary | None:
    """Run the checks if the interval has passed since any worker last ran them; None if not this worker's turn.
    Every worker loops, but the update below succeeds for one of them per interval."""
    row = await db.fetch_one(
        """INSERT INTO job_runs (job, last_run) VALUES ('monitor_checks', now())
           ON CONFLICT (job) DO UPDATE SET last_run = now()
             WHERE job_runs.last_run <= now() - make_interval(mins => %s) + interval '5 seconds'
           RETURNING job""", (settings.monitor_interval_minutes,))
    if row is None:
        return None
    return await run_checks(db, settings, notifier)


async def run_forever(db: Database, settings: Settings, notifier: Notifier) -> None:
    """The background loop; started by every worker when MONITOR_INTERVAL_MINUTES > 0."""
    while True:
        await asyncio.sleep(settings.monitor_interval_minutes * 60 / 2)  # twice per interval: no worker's turn is missed
        try:
            await run_if_due(db, settings, notifier)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("monitoring run failed")
