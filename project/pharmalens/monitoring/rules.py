"""Detection rules: deterministic queries over audit metadata (who, which action, when, how many).

Every rule counts only events after the last review of an alert for the same rule and subject, so an alert an
administrator closed does not come back from the same events. The rules alone decide what is raised, how severe
it is and whether a member's access is paused; the AI triage step only ranks and summarises.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Awaitable, Callable, Literal

from ..config import Settings
from ..store.db import Database

SubjectKind = Literal["member", "organisation", "patient", "admin"]
Severity = Literal["low", "medium", "high"]

DAY, WEEK = timedelta(days=1), timedelta(days=7)


@dataclass(frozen=True)
class Limits:
    """Thresholds. "pause" thresholds pause the member's access to patient records until an admin reviews it."""
    # NIC look-ups in a day that were not approved: refused or expired, matching no registered patient, or
    # stopped by the rate limit. An absolute count, so approvals of patients already consenting cannot hide them.
    nic_not_approved: int = 15
    nic_not_approved_pause: int = 35
    refused_codes: int = 10             # codes that did not work, or were refused by the rate limit, in a day
    refused_codes_pause: int = 30
    refused_reads: int = 10             # record reads refused for lack of consent in a day
    unreviewed_patients: int = 10       # patients whose record a pharmacy read in a week with no decided review ...
    unreviewed_share: float = 0.5       # ... making up at least this share of the patients it read
    grace: timedelta = timedelta(hours=2)  # time a review has to reach a decision after the record is read
    organisations_per_patient: int = 4  # organisations reading one patient's record in a week
    night_events: int = 5               # record reads and access requests at night in a day
    night_start: int = 22
    night_end: int = 6
    timezone: str = "Asia/Colombo"
    admin_opens: int = 3                # records an administrator opened in a week

    @classmethod
    def from_settings(cls, settings: Settings) -> "Limits":
        return cls(night_start=settings.monitor_night_start, night_end=settings.monitor_night_end,
                   timezone=settings.monitor_timezone)


@dataclass
class Hit:
    rule: str
    subject_kind: SubjectKind
    subject_key: str
    severity: Severity
    metrics: dict[str, int | float]
    window_start: datetime
    window_end: datetime
    account_id: str | None = None
    organisation_id: str | None = None
    patient_id: str | None = None
    pause: bool = False


@dataclass(frozen=True)
class Rule:
    code: str
    title: str
    subject_kind: SubjectKind
    window: timedelta
    describe: str
    check: Callable[["Rule", Database, Limits, datetime], Awaitable[list[Hit]]] = field(repr=False)
    can_pause: bool = False


def member_key(account_id: str, organisation_id: str) -> str:
    return f"{account_id}/{organisation_id}"


# Events after the later of the window start, the last review of this rule for the subject, and the last lift
# of a pause this rule started for the subject: a lifted pause gives the member a fresh count.
_REVIEWED = """rev AS (SELECT subject_key, max(at) AS at FROM (
                         SELECT subject_key, reviewed_at AS at FROM monitor_alerts
                         WHERE rule = %(rule)s AND status <> 'open'
                         UNION ALL
                         SELECT a.subject_key, p.lifted_at FROM access_pauses p
                         JOIN monitor_alerts a ON a.alert_id = p.alert_id
                         WHERE a.rule = %(rule)s AND p.lifted_at IS NOT NULL) reviewed
                       GROUP BY subject_key)"""
_SINCE = "greatest(%(start)s::timestamptz, coalesce(rev.at, '-infinity'::timestamptz))"


def _params(rule: Rule, now: datetime, **extra: Any) -> dict[str, Any]:
    return {"rule": rule.code, "start": now - rule.window, "now": now, **extra}


def _ratio(part: int, whole: int) -> float:
    return round(part / whole, 3) if whole else 0.0


# --- the rules --------------------------------------------------------------------------------

async def _nic_lookups(rule: Rule, db: Database, limits: Limits, now: datetime) -> list[Hit]:
    rows = await db.fetch_all(
        f"""WITH {_REVIEWED},
           req AS (
             SELECT cr.requested_by AS account_id, cr.organisation_id, count(*) AS requests,
                    count(*) FILTER (WHERE cr.status = 'approved') AS approved,
                    -- decided, or certain not to be approved: expired, or matching no registered patient
                    -- (such a request stays pending until it expires but can never be approved)
                    count(*) FILTER (WHERE cr.status <> 'pending' OR cr.patient_id IS NULL
                                     OR cr.expires_at <= %(now)s) AS settled,
                    count(*) FILTER (WHERE cr.patient_id IS NULL) AS unmatched,
                    min({_SINCE}) AS since
             FROM consent_requests cr
             LEFT JOIN rev ON rev.subject_key = cr.requested_by || '/' || cr.organisation_id
             WHERE cr.created_at > {_SINCE} AND cr.created_at <= %(now)s
             GROUP BY 1, 2),
           lim AS (
             SELECT l.actor_id AS account_id, l.organisation_id, count(*) AS rate_limited, min({_SINCE}) AS since
             FROM audit_log l
             LEFT JOIN rev ON rev.subject_key = l.actor_id || '/' || l.organisation_id
             WHERE l.action = 'consent.rate_limited' AND l.organisation_id IS NOT NULL
               AND l.at > {_SINCE} AND l.at <= %(now)s
             GROUP BY 1, 2)
           SELECT account_id, organisation_id, coalesce(req.requests, 0) AS requests,
                  coalesce(req.approved, 0) AS approved, coalesce(req.settled, 0) AS settled,
                  coalesce(req.unmatched, 0) AS unmatched, coalesce(lim.rate_limited, 0) AS rate_limited,
                  least(req.since, lim.since) AS since
           FROM req FULL JOIN lim USING (account_id, organisation_id)""",
        _params(rule, now))
    hits = []
    for row in rows:
        attempts = row["requests"] + row["rate_limited"]
        not_approved = row["settled"] - row["approved"] + row["rate_limited"]
        if not_approved < limits.nic_not_approved:
            continue
        pause = not_approved >= limits.nic_not_approved_pause
        hits.append(Hit(rule.code, "member", member_key(row["account_id"], row["organisation_id"]),
                        "high" if pause else "medium",
                        {"attempts": attempts, "not_approved": not_approved, "requests": row["requests"],
                         "rate_limited": row["rate_limited"], "approved": row["approved"], "settled": row["settled"],
                         "unmatched": row["unmatched"], "approval_rate": _ratio(row["approved"], row["settled"])},
                        row["since"], now, account_id=row["account_id"], organisation_id=row["organisation_id"],
                        pause=pause))
    return hits


_CODE_ACTIONS = ("consent.code_rejected", "erx.code_refused", "erx.redeem_refused", "scan.patient_code_refused",
                 "erx.rate_limited")


async def _member_counts(db: Database, rule: Rule, now: datetime, actions: tuple[str, ...],
                         extra_where: str = "", **extra: Any) -> list[dict]:
    return await db.fetch_all(
        f"""WITH {_REVIEWED}
           SELECT l.actor_id AS account_id, l.organisation_id, count(*) AS events, min({_SINCE}) AS since
           FROM audit_log l
           LEFT JOIN rev ON rev.subject_key = l.actor_id || '/' || l.organisation_id
           WHERE l.action = ANY(%(actions)s) AND l.organisation_id IS NOT NULL AND l.actor_role <> 'system'
             AND l.at > {_SINCE} AND l.at <= %(now)s {extra_where}
           GROUP BY 1, 2""",
        _params(rule, now, actions=list(actions), **extra))


async def _refused_codes(rule: Rule, db: Database, limits: Limits, now: datetime) -> list[Hit]:
    hits = []
    for row in await _member_counts(db, rule, now, _CODE_ACTIONS):
        if row["events"] < limits.refused_codes:
            continue
        pause = row["events"] >= limits.refused_codes_pause
        hits.append(Hit(rule.code, "member", member_key(row["account_id"], row["organisation_id"]),
                        "high" if pause else "medium", {"refused_codes": row["events"]}, row["since"], now,
                        account_id=row["account_id"], organisation_id=row["organisation_id"], pause=pause))
    return hits


async def _refused_reads(rule: Rule, db: Database, limits: Limits, now: datetime) -> list[Hit]:
    return [Hit(rule.code, "member", member_key(row["account_id"], row["organisation_id"]), "medium",
                {"refused_reads": row["events"]}, row["since"], now, account_id=row["account_id"],
                organisation_id=row["organisation_id"])
            for row in await _member_counts(db, rule, now, ("patient.read_refused",))
            if row["events"] >= limits.refused_reads]


async def _out_of_hours(rule: Rule, db: Database, limits: Limits, now: datetime) -> list[Hit]:
    if limits.night_start == limits.night_end:
        return []
    joiner = "OR" if limits.night_start > limits.night_end else "AND"
    hour = "extract(hour FROM l.at AT TIME ZONE %(tz)s)"
    rows = await _member_counts(
        db, rule, now, ("patient.read", "consent.requested"),
        f"AND ({hour} >= %(night_start)s {joiner} {hour} < %(night_end)s)",
        tz=limits.timezone, night_start=limits.night_start, night_end=limits.night_end)
    return [Hit(rule.code, "member", member_key(row["account_id"], row["organisation_id"]), "low",
                {"night_events": row["events"]}, row["since"], now, account_id=row["account_id"],
                organisation_id=row["organisation_id"])
            for row in rows if row["events"] >= limits.night_events]


async def _reads_without_review(rule: Rule, db: Database, limits: Limits, now: datetime) -> list[Hit]:
    rows = await db.fetch_all(
        f"""WITH {_REVIEWED},
           reads AS (
             SELECT l.organisation_id, l.patient_id, min({_SINCE}) AS since
             FROM audit_log l
             JOIN organisations o ON o.organisation_id = l.organisation_id AND o.kind = 'pharmacy'
             LEFT JOIN rev ON rev.subject_key = l.organisation_id
             WHERE l.action = 'patient.read' AND l.after->>'purpose' = 'dispense' AND l.patient_id IS NOT NULL
               AND l.at > {_SINCE} AND l.at <= %(cutoff)s
             GROUP BY 1, 2)
           SELECT r.organisation_id, count(*) AS patients_read,
                  count(*) FILTER (WHERE NOT EXISTS (
                      SELECT 1 FROM prescriptions p
                      WHERE p.organisation_id = r.organisation_id AND p.patient_id = r.patient_id
                        AND p.status IN ('approved', 'approved_with_override', 'escalated')
                        AND p.created_at > %(start)s::timestamptz - interval '1 day')) AS without_decision,
                  min(r.since) AS since
           FROM reads r GROUP BY 1""",
        _params(rule, now, cutoff=now - limits.grace))
    hits = []
    for row in rows:
        share = _ratio(row["without_decision"], row["patients_read"])
        if row["without_decision"] >= limits.unreviewed_patients and share >= limits.unreviewed_share:
            hits.append(Hit(rule.code, "organisation", row["organisation_id"], "medium",
                            {"patients_read": row["patients_read"], "without_decision": row["without_decision"],
                             "share_without_decision": share},
                            row["since"], now, organisation_id=row["organisation_id"]))
    return hits


async def _many_organisations(rule: Rule, db: Database, limits: Limits, now: datetime) -> list[Hit]:
    rows = await db.fetch_all(
        f"""WITH {_REVIEWED}
           SELECT l.patient_id, count(DISTINCT l.organisation_id) AS organisations, count(*) AS reads,
                  min({_SINCE}) AS since
           FROM audit_log l LEFT JOIN rev ON rev.subject_key = l.patient_id
           WHERE l.action = 'patient.read' AND l.patient_id IS NOT NULL AND l.organisation_id IS NOT NULL
             AND l.at > {_SINCE} AND l.at <= %(now)s
           GROUP BY 1""",
        _params(rule, now))
    return [Hit(rule.code, "patient", row["patient_id"], "medium",
                {"organisations": row["organisations"], "reads": row["reads"]}, row["since"], now,
                patient_id=row["patient_id"])
            for row in rows if row["organisations"] >= limits.organisations_per_patient]


async def _admin_opens(rule: Rule, db: Database, limits: Limits, now: datetime) -> list[Hit]:
    rows = await db.fetch_all(
        f"""WITH {_REVIEWED}
           SELECT l.actor_id AS account_id, count(*) AS opens, count(DISTINCT l.patient_id) AS patients,
                  min({_SINCE}) AS since
           FROM audit_log l LEFT JOIN rev ON rev.subject_key = l.actor_id
           WHERE l.action = 'patient.admin_opened' AND l.at > {_SINCE} AND l.at <= %(now)s
           GROUP BY 1""",
        _params(rule, now))
    return [Hit(rule.code, "admin", row["account_id"], "medium",
                {"opens": row["opens"], "patients": row["patients"]}, row["since"], now,
                account_id=row["account_id"])
            for row in rows if row["opens"] >= limits.admin_opens]


RULES: tuple[Rule, ...] = (
    Rule("nic_lookups", "Many NIC lookups not approved", "member", DAY,
         "Access requests by NIC in the last day that patients did not approve, that matched no registered "
         "patient, or that the rate limit stopped. It can mean someone is looking people up.", _nic_lookups,
         can_pause=True),
    Rule("refused_codes", "Codes that did not work", "member", DAY,
         "Consent codes, patient codes and e-prescription codes that were wrong, used or expired, "
         "and attempts stopped by the rate limit, in the last day.", _refused_codes, can_pause=True),
    Rule("refused_reads", "Record reads without consent", "member", DAY,
         "Attempts to read a patient's record with no consent in force, in the last day.", _refused_reads),
    Rule("reads_without_review", "Records read without a decided review", "organisation", WEEK,
         "Patients whose record a pharmacy read in the last week with no review that reached a pharmacist's "
         "decision.", _reads_without_review),
    Rule("many_organisations", "One patient read by many organisations", "patient", WEEK,
         "Organisations that read one patient's record in the last week.", _many_organisations),
    Rule("out_of_hours", "Record access at night", "member", DAY,
         "Record reads and access requests at night (Sri Lanka time), in the last day. Opening hours are not "
         "recorded, so this is only a hint.", _out_of_hours),
    Rule("admin_opens", "Administrator opened records", "admin", WEEK,
         "Patient records an administrator opened with a stated reason, in the last week.", _admin_opens),
)
RULES_BY_CODE = {rule.code: rule for rule in RULES}


async def evaluate(db: Database, limits: Limits, now: datetime) -> list[Hit]:
    hits: list[Hit] = []
    for rule in RULES:
        hits.extend(await rule.check(rule, db, limits, now))
    return hits
