"""Peer review rules: who may review, how votes close it, and the periodic upkeep.

The thresholds are provisional (docs/KNOWLEDGE.md)."""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
from typing import Any, Iterable

from ..config import Settings
from ..contracts.audit import AuditEvent
from ..notify import Notifier
from ..store import knowledge as store
from ..store import repo
from ..store.db import Database

log = logging.getLogger("pharmalens.kb")

MAX_OPEN_PROPOSALS = 10   # per member
MAX_FLAGS_PER_DAY = 20    # per member
HIGH_PRIORITY_ORGANISATIONS = 3  # open flags from this many organisations on one entry
CHECK_ATTEMPTS = 3
SYSTEM = {"id": "knowledge", "role": "system"}

# Sri Lankan national identity card numbers: nine digits and V or X, or twelve digits starting with the birth year.
_NIC = re.compile(r"(?<![\dA-Za-z])(?:\d{9}\s?[VvXx](?![A-Za-z])|(?:19|20)\d{10}(?!\d))")
NIC_MESSAGE = ("Leave patient details out of the knowledge base. Something here looks like a national identity "
               "card number.")


def mentions_nic(*values: Any) -> bool:
    """Whether any text in these values (strings, or lists and dicts of them) looks like a NIC number."""
    def texts(value: Any) -> Iterable[str]:
        if isinstance(value, str):
            yield value
        elif isinstance(value, dict):
            for item in value.values():
                yield from texts(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                yield from texts(item)

    return any(_NIC.search(text) for value in values for text in texts(value))


def required_votes(eligible: int, quorum: int) -> int:
    return min(max(quorum, 1), eligible)


def tally(verdicts: list[str], eligible: int, quorum: int) -> tuple[str, str] | None:
    """(new status, outcome) if these votes close the review, otherwise None.

    With enough votes, two thirds agreeing sends it to the administrator and a majority disagreeing declines it.
    A split stays open for more votes until everyone eligible has voted."""
    needed = required_votes(eligible, quorum)
    if needed == 0:
        return "awaiting_admin", "no_reviewers"
    if len(verdicts) < needed:
        return None
    agree, disagree = verdicts.count("agree"), verdicts.count("disagree")
    if agree * 3 >= len(verdicts) * 2:
        return "awaiting_admin", "agreed"
    if disagree * 2 > len(verdicts):
        return "peer_declined", "declined"
    if len(verdicts) >= eligible:
        return "awaiting_admin", "incomplete"
    return None


async def _audit(db: Database, action: str, **fields: Any) -> None:
    await repo.audit(db, AuditEvent(actor_id=SYSTEM["id"], actor_role=SYSTEM["role"], action=action, **fields))


async def _tell_admins(db: Database, notifier: Notifier, title: str) -> None:
    for row in await db.fetch_all("SELECT email FROM accounts WHERE kind = 'admin' AND status = 'active'"):
        notifier.email(row["email"], "PharmaLens knowledge base: a suggestion is ready for you",
                       f"The suggestion \"{title}\" is waiting for your decision. Open the admin console under "
                       "Knowledge base.")


async def _close(db: Database, notifier: Notifier, proposal: dict, status: str, outcome: str) -> bool:
    if not await store.close_peer_review(db, proposal["proposal_id"], status, outcome):
        return False
    await _audit(db, "kb.proposal.peer_closed", entity=proposal["proposal_id"],
                 before={"status": "peer_review"}, after={"status": status, "outcome": outcome})
    if status == "awaiting_admin":
        await _tell_admins(db, notifier, proposal["title"])
    return True


async def evaluate(db: Database, settings: Settings, notifier: Notifier, proposal_id: str) -> None:
    """Close the peer review if the votes (or the lack of reviewers) now decide it."""
    proposal = await store.get_proposal(db, proposal_id)
    if proposal is None or proposal["status"] != "peer_review":
        return
    eligible = await store.eligible_reviewers(db, proposal["proposed_by"], proposal["organisation_id"])
    reviews = await store.reviews_of(db, proposal_id)
    # Someone who has voted counts as eligible even if they have since stopped being.
    voters = {r["reviewer_id"] for r in reviews}
    total = len(voters | {e["account_id"] for e in eligible})
    result = tally([r["verdict"] for r in reviews], total, settings.kb_review_quorum)
    if result:
        await _close(db, notifier, proposal, *result)


async def invite_reviewers(db: Database, settings: Settings, notifier: Notifier, proposal: dict) -> int:
    """Ask a random few eligible doctors to review. The email carries no clinical content."""
    eligible = await store.eligible_reviewers(db, proposal["proposed_by"], proposal["organisation_id"])
    chooser = secrets.SystemRandom()
    chosen = chooser.sample(eligible, min(max(settings.kb_reviewers_invited, 0), len(eligible)))
    await store.add_invites(db, proposal["proposal_id"], [d["account_id"] for d in chosen])
    for doctor in chosen:
        notifier.email(doctor["email"], "PharmaLens: a colleague's suggestion needs your review",
                       "A doctor suggested a change to the PharmaLens knowledge base and you were picked to review "
                       "it. Sign in to PharmaLens and open Knowledge base, then Reviews.")
    return len(chosen)


async def run_maintenance(db: Database, settings: Settings, notifier: Notifier) -> int:
    """Pass reviews that ran out of time to the administrator. Returns how many."""
    closed = 0
    for proposal_id in await store.expired_reviews(db, settings.kb_review_days):
        proposal = await store.get_proposal(db, proposal_id)
        if proposal and await _close(db, notifier, proposal, "awaiting_admin", "incomplete"):
            closed += 1
    return closed


async def run_if_due(db: Database, settings: Settings, notifier: Notifier) -> bool:
    """True if it is this worker's turn (one worker per interval)."""
    row = await db.fetch_one(
        """INSERT INTO job_runs (job, last_run) VALUES ('kb_maintenance', now())
           ON CONFLICT (job) DO UPDATE SET last_run = now()
             WHERE job_runs.last_run <= now() - make_interval(mins => %s) + interval '5 seconds'
           RETURNING job""", (settings.kb_job_interval_minutes,))
    return row is not None


async def run_forever(db: Database, settings: Settings, notifier: Notifier, verification) -> None:
    while True:
        await asyncio.sleep(settings.kb_job_interval_minutes * 60 / 2)
        try:
            if await run_if_due(db, settings, notifier):
                await run_maintenance(db, settings, notifier)
                await verification.retry_missing()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("knowledge base upkeep failed")
