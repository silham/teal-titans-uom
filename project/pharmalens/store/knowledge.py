"""Suggestions, reviews, flags, the overlay of approved entries and the source cache.

Functions taking `conn` run inside a caller's transaction (see knowledge.changes)."""

from __future__ import annotations

from datetime import timezone
from typing import Any

from psycopg.types.json import Jsonb

from ..kb.loader import OverlayEntry
from .db import Database

CHANNEL = "pl_kb"
OPEN_STATUSES = ("peer_review", "awaiting_admin", "peer_declined")
_PROBLEMS_LOCK_KEY = 6_104_882


# --- the overlay -----------------------------------------------------------------------

_LIVE = """SELECT entry_id, kind, key, op, body, origin, created_at FROM kb_entries
           WHERE superseded_at IS NULL ORDER BY created_at, entry_id"""


def _entry(row: dict) -> OverlayEntry:
    return OverlayEntry(entry_id=row["entry_id"], kind=row["kind"], key=row["key"], op=row["op"], body=row["body"],
                        origin=row["origin"], approved_on=row["created_at"].astimezone(timezone.utc).date().isoformat())


async def live_entries(db: Database) -> list[OverlayEntry]:
    return [_entry(row) for row in await db.fetch_all(_LIVE)]


async def live_entries_in(conn) -> list[OverlayEntry]:
    cursor = await conn.execute(_LIVE)
    return [_entry(row) for row in await cursor.fetchall()]


async def revision(db: Database) -> int:
    row = await db.fetch_one("SELECT revision FROM kb_revision")
    assert row is not None
    return row["revision"]


async def lock_revision(conn) -> int:
    """Hold until the transaction ends: one change to the overlay at a time, across workers."""
    cursor = await conn.execute("SELECT revision FROM kb_revision FOR UPDATE")
    return (await cursor.fetchone())["revision"]


async def next_key(conn, kind: str) -> str:
    sequence, template = {"drug": ("kb_drug_key_seq", "C{:04d}"),
                          "interaction": ("kb_interaction_key_seq", "CI{:03d}")}[kind]
    cursor = await conn.execute("SELECT nextval(%s::regclass) AS n", (sequence,))
    return template.format((await cursor.fetchone())["n"])


async def write_entry(conn, *, entry: OverlayEntry, proposal_id: str | None, reason: str, created_by: str,
                      import_id: str | None = None) -> None:
    """Supersede the live row for this key, add the new one, bump the revision and tell every worker."""
    await conn.execute(
        "UPDATE kb_entries SET superseded_at = now() WHERE kind = %s AND key = %s AND superseded_at IS NULL",
        (entry.kind, entry.key))
    await conn.execute(
        """INSERT INTO kb_entries (entry_id, kind, key, op, body, origin, proposal_id, reason, created_by, import_id)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (entry.entry_id, entry.kind, entry.key, entry.op, Jsonb(entry.body), entry.origin, proposal_id, reason,
         created_by, import_id))


async def create_import(conn, *, import_id: str, created_by: str, reason: str, files: list[dict], counts: dict,
                        before: str, after: str) -> None:
    await conn.execute(
        """INSERT INTO kb_imports (import_id, created_by, reason, files, counts, kb_version_before, kb_version_after)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (import_id, created_by, reason, Jsonb(files), Jsonb(counts), before, after))


async def recent_imports(db: Database, limit: int = 20) -> list[dict]:
    return await db.fetch_all(
        """SELECT i.import_id, i.reason, i.files, i.counts, i.kb_version_before, i.kb_version_after, i.created_at,
                  a.display_name AS created_by_name
           FROM kb_imports i LEFT JOIN accounts a ON a.account_id = i.created_by
           ORDER BY i.created_at DESC LIMIT %s""", (limit,))


async def bump_revision(conn, kb_version: str) -> int:
    cursor = await conn.execute(
        "UPDATE kb_revision SET revision = revision + 1, kb_version = %s, updated_at = now() RETURNING revision",
        (kb_version,))
    number = (await cursor.fetchone())["revision"]
    await conn.execute("SELECT pg_notify(%s, %s)", (CHANNEL, str(number)))  # delivered when the change commits
    return number


async def history(db: Database, kind: str, key: str) -> list[dict]:
    return await db.fetch_all(
        """SELECT e.entry_id, e.op, e.body, e.origin, e.proposal_id, e.reason, e.created_at, e.superseded_at,
                  e.ai_check, a.display_name AS created_by_name
           FROM kb_entries e LEFT JOIN accounts a ON a.account_id = e.created_by
           WHERE e.kind = %s AND e.key = %s ORDER BY e.created_at DESC, e.entry_id""", (kind, key))


async def known_keys(db: Database, kind: str) -> frozenset[str]:
    rows = await db.fetch_all("SELECT DISTINCT key FROM kb_entries WHERE kind = %s", (kind,))
    return frozenset(row["key"] for row in rows)


async def set_entry_ai_check(db: Database, entry_id: str, check: dict) -> None:
    await db.execute("UPDATE kb_entries SET ai_check = %s WHERE entry_id = %s", (Jsonb(check), entry_id))


async def get_entry(db: Database, entry_id: str) -> dict | None:
    return await db.fetch_one("SELECT * FROM kb_entries WHERE entry_id = %s", (entry_id,))


async def entries_needing_check(db: Database, older_than_minutes: int, attempts: int, limit: int = 20) -> list[str]:
    rows = await db.fetch_all(
        """SELECT entry_id FROM kb_entries
           WHERE origin = 'admin' AND op <> 'retire' AND superseded_at IS NULL
             AND created_at <= now() - make_interval(mins => %s)
             AND (ai_check IS NULL OR (ai_check->>'status' = 'failed' AND (ai_check->>'attempts')::int < %s))
           ORDER BY created_at LIMIT %s""", (older_than_minutes, attempts, limit))
    return [row["entry_id"] for row in rows]


async def replace_problems(db: Database, problems: list[tuple[str, str]]) -> list[str]:
    """Record the entries left out of the last build. Returns the ones not recorded before."""
    async with db.pool.connection() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(%s)", (_PROBLEMS_LOCK_KEY,))
        cursor = await conn.execute("SELECT entry_id FROM kb_problems")
        before = {row["entry_id"] for row in await cursor.fetchall()}
        await conn.execute("DELETE FROM kb_problems WHERE NOT (entry_id = ANY(%s))", ([e for e, _ in problems],))
        for entry_id, problem in problems:
            await conn.execute(
                """INSERT INTO kb_problems (entry_id, problem) VALUES (%s, %s)
                   ON CONFLICT (entry_id) DO UPDATE SET problem = EXCLUDED.problem""", (entry_id, problem))
    return [entry_id for entry_id, _ in problems if entry_id not in before]


async def problems(db: Database) -> list[dict]:
    return await db.fetch_all(
        """SELECT p.entry_id, p.problem, p.seen_at, e.kind, e.key, e.op, e.origin, e.created_at
           FROM kb_problems p JOIN kb_entries e USING (entry_id) ORDER BY p.seen_at DESC""")


# --- proposals -------------------------------------------------------------------------

_PROPOSAL = """
SELECT p.*, a.display_name AS proposer_name, a.email AS proposer_email, o.name AS organisation_name,
       (SELECT count(*) FROM kb_reviews r WHERE r.proposal_id = p.proposal_id) AS review_count,
       (SELECT count(*) FROM kb_reviews r WHERE r.proposal_id = p.proposal_id AND r.verdict = 'agree') AS agree_count,
       (SELECT count(*) FROM kb_reviews r WHERE r.proposal_id = p.proposal_id AND r.verdict = 'disagree')
           AS disagree_count,
       (SELECT count(*) FROM kb_flags f WHERE f.proposal_id = p.proposal_id AND f.status = 'open') AS open_flags
FROM kb_proposals p
JOIN accounts a ON a.account_id = p.proposed_by
JOIN organisations o ON o.organisation_id = p.organisation_id
"""


async def create_proposal(db: Database, *, proposal_id: str, kind: str, action: str, target_key: str | None,
                          title: str, body: dict, rationale: str, references: list[str], proposed_by: str,
                          organisation_id: str, validation: dict, impact: dict | None, max_open: int) -> bool:
    """False when the member already has `max_open` suggestions open (checked and inserted under one lock)."""
    async with db.pool.connection() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(%s, hashtext(%s))", (8103, proposed_by))
        cursor = await conn.execute(
            "SELECT count(*) AS n FROM kb_proposals WHERE proposed_by = %s AND status = ANY(%s)",
            (proposed_by, list(OPEN_STATUSES)))
        if (await cursor.fetchone())["n"] >= max_open:
            return False
        await conn.execute(
            """INSERT INTO kb_proposals (proposal_id, kind, action, target_key, title, body, rationale,
                                         reference_links, proposed_by, organisation_id, validation, impact)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (proposal_id, kind, action, target_key, title, Jsonb(body), rationale, Jsonb(references), proposed_by,
             organisation_id, Jsonb(validation), Jsonb(impact) if impact is not None else None))
    return True


async def get_proposal(db: Database, proposal_id: str) -> dict | None:
    return await db.fetch_one(_PROPOSAL + " WHERE p.proposal_id = %s", (proposal_id,))


async def list_proposals(db: Database, *, statuses: tuple[str, ...] | None = None, proposed_by: str | None = None,
                         limit: int = 200) -> list[dict]:
    where, params = [], []
    if statuses:
        where.append("p.status = ANY(%s)")
        params.append(list(statuses))
    if proposed_by:
        where.append("p.proposed_by = %s")
        params.append(proposed_by)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    return await db.fetch_all(_PROPOSAL + clause + " ORDER BY p.created_at DESC LIMIT %s", (*params, limit))


async def to_review(db: Database, account_id: str, organisation_ids: list[str]) -> list[dict]:
    """Suggestions this doctor may still review: open, not from any organisation they belong to, not yet reviewed
    by them. Ones they were invited to come first, then the oldest."""
    return await db.fetch_all(
        f"""SELECT q.*, EXISTS (SELECT 1 FROM kb_review_invites i
                               WHERE i.proposal_id = q.proposal_id AND i.account_id = %s) AS invited
            FROM ({_PROPOSAL}) q
            WHERE q.status = 'peer_review' AND q.proposed_by <> %s AND NOT (q.organisation_id = ANY(%s))
              AND NOT EXISTS (SELECT 1 FROM kb_reviews r WHERE r.proposal_id = q.proposal_id AND r.reviewer_id = %s)
            ORDER BY invited DESC, q.created_at""",
        (account_id, account_id, organisation_ids, account_id))


async def set_target_key(conn, proposal_id: str, key: str) -> None:
    await conn.execute("UPDATE kb_proposals SET target_key = %s WHERE proposal_id = %s", (key, proposal_id))


async def decide(conn, proposal_id: str, *, status: str, from_statuses: tuple[str, ...], decided_by: str,
                 reason: str | None, admin_edits: dict | None = None) -> bool:
    cursor = await conn.execute(
        """UPDATE kb_proposals SET status = %s, decided_by = %s, decided_at = now(), decision_reason = %s,
                                   admin_edits = %s
           WHERE proposal_id = %s AND status = ANY(%s)""",
        (status, decided_by, reason, Jsonb(admin_edits) if admin_edits else None, proposal_id, list(from_statuses)))
    return cursor.rowcount == 1


async def withdraw(db: Database, proposal_id: str, proposed_by: str) -> bool:
    return await db.execute(
        """UPDATE kb_proposals SET status = 'withdrawn', decided_at = now()
           WHERE proposal_id = %s AND proposed_by = %s AND status = ANY(%s)""",
        (proposal_id, proposed_by, list(OPEN_STATUSES))) == 1


async def close_peer_review(db: Database, proposal_id: str, status: str, outcome: str) -> bool:
    return await db.execute(
        "UPDATE kb_proposals SET status = %s, peer_outcome = %s WHERE proposal_id = %s AND status = 'peer_review'",
        (status, outcome, proposal_id)) == 1


async def expired_reviews(db: Database, days: int) -> list[str]:
    rows = await db.fetch_all(
        """SELECT proposal_id FROM kb_proposals
           WHERE status = 'peer_review' AND created_at <= now() - make_interval(days => %s)""", (days,))
    return [row["proposal_id"] for row in rows]


async def set_proposal_ai_check(db: Database, proposal_id: str, check: dict) -> None:
    await db.execute("UPDATE kb_proposals SET ai_check = %s WHERE proposal_id = %s", (Jsonb(check), proposal_id))


async def proposals_needing_check(db: Database, older_than_minutes: int, attempts: int, limit: int = 20) -> list[str]:
    rows = await db.fetch_all(
        """SELECT proposal_id FROM kb_proposals
           WHERE status = ANY(%s) AND created_at <= now() - make_interval(mins => %s)
             AND (ai_check IS NULL OR (ai_check->>'status' = 'failed' AND (ai_check->>'attempts')::int < %s))
           ORDER BY created_at LIMIT %s""", (list(OPEN_STATUSES), older_than_minutes, attempts, limit))
    return [row["proposal_id"] for row in rows]


# --- reviewers and reviews --------------------------------------------------------------

_ELIGIBLE = """
SELECT DISTINCT a.account_id, a.email, a.display_name
FROM accounts a
JOIN memberships m ON m.account_id = a.account_id AND m.status = 'active' AND 'doctor' = ANY(m.roles)
JOIN organisations o ON o.organisation_id = m.organisation_id AND o.status = 'verified'
WHERE a.kind = 'professional' AND a.status = 'active' AND a.account_id <> %s
  AND EXISTS (SELECT 1 FROM professional_licences l
              WHERE l.account_id = a.account_id AND l.kind = 'doctor' AND l.status = 'verified')
  AND NOT EXISTS (SELECT 1 FROM memberships own
                  WHERE own.account_id = a.account_id AND own.organisation_id = %s AND own.status = 'active')
"""


async def eligible_reviewers(db: Database, proposer_id: str, organisation_id: str) -> list[dict]:
    """Verified, active doctors who have nothing to do with the proposing organisation."""
    return await db.fetch_all(_ELIGIBLE, (proposer_id, organisation_id))


async def add_invites(db: Database, proposal_id: str, account_ids: list[str]) -> None:
    for account_id in account_ids:
        await db.execute(
            "INSERT INTO kb_review_invites (proposal_id, account_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (proposal_id, account_id))


async def add_review(db: Database, *, proposal_id: str, reviewer_id: str, organisation_id: str, verdict: str,
                     comment: str | None) -> bool:
    """False if they already reviewed it, or peer review has closed."""
    return await db.execute(
        """INSERT INTO kb_reviews (proposal_id, reviewer_id, organisation_id, verdict, comment)
           SELECT %s, %s, %s, %s, %s FROM kb_proposals WHERE proposal_id = %s AND status = 'peer_review'
           ON CONFLICT DO NOTHING""",
        (proposal_id, reviewer_id, organisation_id, verdict, comment, proposal_id)) == 1


async def reviews_of(db: Database, proposal_id: str) -> list[dict]:
    return await db.fetch_all(
        """SELECT r.reviewer_id, r.verdict, r.comment, r.created_at, a.display_name AS reviewer_name,
                  o.name AS organisation_name
           FROM kb_reviews r JOIN accounts a ON a.account_id = r.reviewer_id
           JOIN organisations o ON o.organisation_id = r.organisation_id
           WHERE r.proposal_id = %s ORDER BY r.created_at""", (proposal_id,))


# --- flags -------------------------------------------------------------------------------

_FLAG = """
SELECT f.*, a.display_name AS raised_by_name, a.email AS raised_by_email, o.name AS organisation_name,
       p.title AS proposal_title
FROM kb_flags f
LEFT JOIN accounts a ON a.account_id = f.raised_by
LEFT JOIN organisations o ON o.organisation_id = f.organisation_id
LEFT JOIN kb_proposals p ON p.proposal_id = f.proposal_id
"""


async def create_flag(db: Database, *, flag_id: str, target_type: str, kind: str | None, key: str | None,
                      proposal_id: str | None, category: str, note: str, raised_by: str | None,
                      organisation_id: str | None, per_day: int | None = None) -> str:
    """'ok', 'limit' (too many today) or 'duplicate' (they already have an open flag on this)."""
    async with db.pool.connection() as conn, conn.transaction():
        if raised_by and per_day is not None:
            await conn.execute("SELECT pg_advisory_xact_lock(%s, hashtext(%s))", (8104, raised_by))
            cursor = await conn.execute(
                "SELECT count(*) AS n FROM kb_flags WHERE raised_by = %s AND raised_at > now() - interval '1 day'",
                (raised_by,))
            if (await cursor.fetchone())["n"] >= per_day:
                return "limit"
        cursor = await conn.execute(
            """INSERT INTO kb_flags (flag_id, target_type, kind, key, proposal_id, category, note, raised_by,
                                     organisation_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
            (flag_id, target_type, kind, key, proposal_id, category, note, raised_by, organisation_id))
        return "ok" if cursor.rowcount == 1 else "duplicate"


async def get_flag(db: Database, flag_id: str) -> dict | None:
    return await db.fetch_one(_FLAG + " WHERE f.flag_id = %s", (flag_id,))


async def list_flags(db: Database, *, status: str | None = None, raised_by: str | None = None,
                     kind: str | None = None, key: str | None = None, proposal_id: str | None = None,
                     limit: int = 300) -> list[dict]:
    where, params = [], []
    for column, value in (("status", status), ("raised_by", raised_by), ("kind", kind), ("key", key),
                          ("proposal_id", proposal_id)):
        if value is not None:
            where.append(f"f.{column} = %s")
            params.append(value)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    return await db.fetch_all(_FLAG + clause + " ORDER BY f.raised_at DESC LIMIT %s", (*params, limit))


async def open_flag_targets(db: Database) -> list[dict]:
    """Which live entries have open flags, and from how many organisations."""
    return await db.fetch_all(
        """SELECT kind, key, count(*) AS flags, count(DISTINCT organisation_id) AS organisations
           FROM kb_flags WHERE status = 'open' AND target_type = 'entry' GROUP BY kind, key""")


async def close_flag(conn, flag_id: str, *, status: str, resolved_by: str, resolution: str) -> bool:
    cursor = await conn.execute(
        """UPDATE kb_flags SET status = %s, resolved_by = %s, resolved_at = now(), resolution = %s
           WHERE flag_id = %s AND status = 'open'""", (status, resolved_by, resolution, flag_id))
    return cursor.rowcount == 1


# --- source cache -------------------------------------------------------------------------

async def cached_source(db: Database, source: str, query: str, days: int) -> dict[str, Any] | None:
    row = await db.fetch_one(
        """SELECT response FROM kb_source_cache
           WHERE source = %s AND query = %s AND fetched_at > now() - make_interval(days => %s)""",
        (source, query, days))
    return row["response"] if row else None


async def cache_source(db: Database, source: str, query: str, response: dict) -> None:
    await db.execute(
        """INSERT INTO kb_source_cache (source, query, response) VALUES (%s, %s, %s)
           ON CONFLICT (source, query) DO UPDATE SET response = EXCLUDED.response, fetched_at = now()""",
        (source, query, Jsonb(response)))
