"""The community knowledge base: browsing entries, suggestions and peer review (doctors), flags (doctors and
pharmacists) and curation (administrators). No patient data passes through here."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from pydantic import BaseModel, Field, ValidationError

from ... import security
from ...knowledge import bulk, changes, models, overlay, review
from ...store import identity
from ...store import knowledge as store
from ..auth import Principal, current_principal, require_admin, require_member
from ..common import app_state, audit

router = APIRouter(prefix="/api", tags=["knowledge base"])

clinician = require_member("doctor", "pharmacist", licence=True)
doctor = require_member("doctor", licence=True)
any_member = require_member()

EntryKind = Literal["drug", "allergy_class", "interaction", "duplicate"]
Category = Literal["incorrect", "incomplete", "outdated", "unsafe", "duplicate", "other"]
_PAST = {"add": "added", "change": "changed", "retire": "retired"}


def reader(principal: Principal = Depends(current_principal)) -> Principal:
    """A verified doctor or pharmacist, or a platform administrator."""
    return require_admin(principal) if principal.kind == "admin" else clinician(principal)


def _not_found(what: str = "Entry") -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found.")


def _invalid(message: str, problems: list[str]) -> HTTPException:
    return HTTPException(422, {"message": message, "problems": problems})


def _parse(kind: str, body: dict[str, Any] | None) -> dict[str, Any]:
    try:
        return models.parse_body(kind, body or {})
    except ValidationError as exc:
        problems = []
        for error in exc.errors():
            where = " ".join(str(p) for p in error["loc"]).replace("_", " ")
            message = error["msg"].removeprefix("Value error, ")
            problems.append(f"{where.capitalize()}: {message}" if where else message)
        raise _invalid("The entry is not complete.", problems) from exc


def _no_nic(*values: Any) -> None:
    if review.mentions_nic(*values):
        raise HTTPException(422, review.NIC_MESSAGE)


# --- browsing -------------------------------------------------------------------------------

def _listing(snapshot) -> list[dict[str, Any]]:
    kb = snapshot.kb
    out: list[dict[str, Any]] = []

    def row(kind: str, key: str, title: str, subtitle: str, origin: str = "curated", search: str = "",
            retired: bool = False) -> None:
        out.append({"kind": kind, "key": key, "title": title, "subtitle": subtitle, "origin": origin,
                    "retired": retired, "_search": f"{key} {title} {subtitle} {search}".lower()})

    for drug in kb.drugs.values():
        row("drug", drug.catalogue_id, drug.brand_names[0],
            f"{drug.active_ingredients} {drug.strength} {drug.form} · {drug.drug_class}", drug.origin,
            " ".join(drug.brand_names))
    for name, allergy_class in kb.allergy_classes.items():
        row("allergy_class", name, name.replace("_", " "),
            ", ".join(s.label for s in allergy_class.triggers), allergy_class.origin,
            " ".join([*allergy_class.aliases, *(s.label for s in allergy_class.cross_reactive)]))
    for rule in kb.interactions:
        row("interaction", rule.rule_id, f"{rule.side_a.label} + {rule.side_b.label}",
            f"{rule.severity} · {rule.mechanism_effect}", rule.origin)
    for rule in kb.duplicates:
        row("duplicate", rule.rule_id, rule.label, rule.risk)
    for entry in snapshot.entries:
        if entry.op == "retire":
            row(entry.kind, entry.key, entry.key.replace("_", " "), "Removed from screening", entry.origin,
                retired=True)
    return out


@router.get("/kb/entries")
async def entries(request: Request, kind: EntryKind | None = None, q: str = Query("", max_length=80),
                  origin: Literal["curated", "community", "admin", "retired"] | None = None,
                  principal: Principal = Depends(reader)) -> dict[str, Any]:
    state = app_state(request)
    flagged = {(r["kind"], r["key"]): r for r in await store.open_flag_targets(state.db)}
    snapshot = state.knowledge.snapshot
    rows = []
    for row in _listing(snapshot):
        if kind and row["kind"] != kind:
            continue
        if origin == "retired":
            if not row["retired"]:
                continue
        elif row["retired"] or (origin and row["origin"] != origin):
            continue
        if q.strip() and q.strip().lower() not in row["_search"]:
            continue
        flags = flagged.get((row["kind"], row["key"]))
        rows.append({**{k: v for k, v in row.items() if k != "_search"},
                     "open_flags": flags["flags"] if flags else 0})
    return {"kb_version": snapshot.kb.version, "entries": rows}


@router.get("/kb/options")
async def options(request: Request, principal: Principal = Depends(reader)) -> dict[str, Any]:
    """What the entry form offers: known ingredients and the duplicate groups a medicine can be placed in."""
    kb = app_state(request).kb
    return {"ingredients": sorted(kb.ingredient_names.values(), key=str.lower),
            "duplicate_groups": [{"rule_id": r.rule_id, "label": r.label} for r in kb.duplicates
                                 if r.label.strip().lower() not in kb.ingredient_names]}


def _flag_view(flag: dict, principal: Principal) -> dict[str, Any]:
    out = {k: flag[k] for k in ("flag_id", "target_type", "kind", "key", "proposal_id", "proposal_title",
                                "category", "note", "status", "resolution", "raised_at", "resolved_at")}
    out["mine"] = flag["raised_by"] == principal.account_id
    out["automatic"] = flag["raised_by"] is None
    if principal.kind == "admin":
        out.update(raised_by_name=flag["raised_by_name"], organisation_name=flag["organisation_name"])
    return out


@router.get("/kb/entries/{kind}/{key}")
async def entry_detail(kind: EntryKind, key: str, request: Request,
                       principal: Principal = Depends(reader)) -> dict[str, Any]:
    state = app_state(request)
    snapshot = state.knowledge.snapshot
    kb = snapshot.kb
    history = [] if kind == "duplicate" else await store.history(state.db, kind, key)
    if kind == "duplicate":
        rule = next((r for r in kb.duplicates if r.rule_id == key), None)
        if rule is None:
            raise _not_found()
        body: dict[str, Any] | None = {
            "label": rule.label, "members": [f"{m}: {kb.drugs[m].brand_names[0]}" for m in sorted(rule.member_ids)],
            "risk": rule.risk, "recommended_action": rule.recommended_action, "source": rule.source}
        title, origin = rule.label, "curated"
    else:
        body = overlay.current_body(kb, snapshot.entries, kind, key)
        if body is None and not history:
            raise _not_found()
        live = next((e for e in snapshot.entries if (e.kind, e.key) == (kind, key)), None)
        origin = live.origin if live else "curated"
        title = models.title_of(kind, key, body or (history[-1]["body"] if history else {}))
    shown = []
    for item in history:
        view = {k: item[k] for k in ("entry_id", "op", "body", "origin", "proposal_id", "created_at",
                                     "superseded_at")}
        if principal.kind == "admin":
            view.update(reason=item["reason"], created_by_name=item["created_by_name"], ai_check=item["ai_check"])
        shown.append(view)
    flags = await store.list_flags(state.db, status="open", kind=kind, key=key)
    return {"kind": kind, "key": key, "title": title, "origin": origin, "body": body, "retired": body is None,
            "editable": kind != "duplicate", "kb_version": kb.version, "history": shown,
            "flags": [_flag_view(f, principal) for f in flags]}


# --- flags ----------------------------------------------------------------------------------

class NewFlag(BaseModel):
    target_type: Literal["entry", "proposal"]
    kind: EntryKind | None = None
    key: str | None = Field(default=None, max_length=60)
    proposal_id: str | None = Field(default=None, max_length=60)
    category: Category
    note: str = Field(min_length=5, max_length=1000)


@router.post("/kb/flags", status_code=status.HTTP_201_CREATED)
async def raise_flag(body: NewFlag, request: Request, principal: Principal = Depends(clinician)) -> dict[str, str]:
    """Report a problem. A flag never changes screening: an administrator decides what to do about it."""
    state = app_state(request)
    note = body.note.strip()
    _no_nic(note)
    kind, key, proposal_id = body.kind, body.key, body.proposal_id
    if body.target_type == "entry":
        proposal_id = None
        snapshot = state.knowledge.snapshot
        live = kind and key and (
            any(r.rule_id == key for r in snapshot.kb.duplicates) if kind == "duplicate"
            else overlay.current_body(snapshot.kb, snapshot.entries, kind, key) is not None
            or key in await store.known_keys(state.db, kind))
        if not live:
            raise _not_found()
    else:
        proposal = await store.get_proposal(state.db, proposal_id or "")
        if proposal is None or proposal["status"] not in store.OPEN_STATUSES:
            raise _not_found("Open suggestion")
        kind, key = None, None
    flag_id = security.new_id("kbf")
    outcome = await store.create_flag(
        state.db, flag_id=flag_id, target_type=body.target_type, kind=kind, key=key, proposal_id=proposal_id,
        category=body.category, note=note, raised_by=principal.account_id,
        organisation_id=principal.organisation_id, per_day=review.MAX_FLAGS_PER_DAY)
    if outcome == "limit":
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"You can raise {review.MAX_FLAGS_PER_DAY} flags a day. Try again tomorrow.")
    if outcome == "duplicate":
        raise HTTPException(status.HTTP_409_CONFLICT, "You already have an open flag on this.")
    await audit(request, principal, "kb.flag.raised", entity=flag_id, kb_version=state.kb.version,
                after={"target": proposal_id or f"{kind}:{key}", "category": body.category})
    return {"flag_id": flag_id, "status": "open"}


@router.get("/kb/flags")
async def my_flags(request: Request, principal: Principal = Depends(clinician)) -> list[dict[str, Any]]:
    rows = await store.list_flags(app_state(request).db, raised_by=principal.account_id)
    return [_flag_view(f, principal) for f in rows]


@router.get("/kb/flag-targets")
async def flag_targets(request: Request, principal: Principal = Depends(any_member)) -> list[dict[str, Any]]:
    """Entries with open flags, so a finding that rests on one can say it is under review."""
    return [{"kind": r["kind"], "key": r["key"]} for r in await store.open_flag_targets(app_state(request).db)]


# --- suggestions ----------------------------------------------------------------------------

class Change(BaseModel):
    kind: models.Kind
    action: models.Action
    target_key: str | None = Field(default=None, max_length=60)
    body: dict[str, Any] | None = None


class NewProposal(Change):
    rationale: str = Field(min_length=10, max_length=2000)
    references: list[str] = Field(default_factory=list, max_length=5)


async def _dry_run(request: Request, kind: str, action: str, key: str | None, body: dict | None, *,
                   restore: bool = False) -> overlay.Preview:
    """`restore` is for an administrator's own change, which may bring back a removed entry."""
    state = app_state(request)
    snapshot = state.knowledge.snapshot
    known = await store.known_keys(state.db, kind) if restore else frozenset()
    return await asyncio.to_thread(
        lambda: overlay.preview(state.knowledge.base, snapshot.kb, snapshot.entries, state.settings.data_dir,
                                kind=kind, action=action, key=key, body=body, known_keys=known))


async def _open_look_alikes(request: Request, kind: str, key: str | None, body: dict) -> list[str]:
    mine = {i.lower() for i in models.ingredients_of(kind, body)}
    found = []
    for other in await store.list_proposals(app_state(request).db, statuses=store.OPEN_STATUSES):
        if other["kind"] != kind:
            continue
        same_target = key and other["target_key"] == key
        theirs = {i.lower() for i in models.ingredients_of(kind, other["body"])} if other["body"] else set()
        if same_target or (mine and mine == theirs):
            found.append(f"An open suggestion looks similar: {other['title']}")
    return found[:3]


def _checked(change: Change) -> dict[str, Any] | None:
    if change.action == "add" and change.target_key:
        raise HTTPException(422, "A new entry has no existing key.")
    if change.action == "retire":
        return None
    return _parse(change.kind, change.body)


@router.post("/kb/proposals/preview")
async def preview_proposal(change: Change, request: Request,
                           principal: Principal = Depends(doctor)) -> dict[str, Any]:
    body = _checked(change)
    result = await _dry_run(request, change.kind, change.action, change.target_key, body)
    if result.ok:
        result.warnings += await _open_look_alikes(request, change.kind, change.target_key, body or {})
    return result.public()


@router.post("/kb/proposals", status_code=status.HTTP_201_CREATED)
async def submit(new: NewProposal, request: Request, principal: Principal = Depends(doctor)) -> dict[str, Any]:
    state = app_state(request)
    body = _checked(new)
    rationale = new.rationale.strip()
    references = [r.strip()[:300] for r in new.references if r.strip()]
    _no_nic(body, rationale, references)
    result = await _dry_run(request, new.kind, new.action, new.target_key, body)
    if not result.ok:
        raise _invalid("This suggestion cannot be used as it is.", result.problems)
    warnings = result.warnings + await _open_look_alikes(request, new.kind, new.target_key, body or {})
    snapshot = state.knowledge.snapshot
    shown = body or overlay.current_body(snapshot.kb, snapshot.entries, new.kind, new.target_key or "") or {}
    key = new.target_key or (body or {}).get("name") or ""
    proposal_id = security.new_id("kbp")
    created = await store.create_proposal(
        state.db, proposal_id=proposal_id, kind=new.kind, action=new.action, target_key=new.target_key,
        title=models.title_of(new.kind, key, shown), body=body or {}, rationale=rationale, references=references,
        proposed_by=principal.account_id, organisation_id=principal.organisation_id,
        validation={"warnings": warnings}, impact=result.impact, max_open=review.MAX_OPEN_PROPOSALS)
    if not created:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            f"You have {review.MAX_OPEN_PROPOSALS} suggestions waiting. Wait for some to be "
                            "decided, or withdraw one.")
    await audit(request, principal, "kb.proposal.submitted", entity=proposal_id, kb_version=state.kb.version,
                after={"kind": new.kind, "action": new.action, "target_key": new.target_key})
    proposal = await store.get_proposal(state.db, proposal_id)
    invited = await review.invite_reviewers(state.db, state.settings, state.notifier, proposal)
    await review.evaluate(state.db, state.settings, state.notifier, proposal_id)  # no one eligible: straight on
    state.verification.proposal_later(proposal_id)
    proposal = await store.get_proposal(state.db, proposal_id)
    return {"proposal_id": proposal_id, "status": proposal["status"], "invited": invited, "warnings": warnings}


def _summary(row: dict, principal: Principal) -> dict[str, Any]:
    out = {k: row[k] for k in ("proposal_id", "kind", "action", "target_key", "title", "status", "peer_outcome",
                               "created_at", "decided_at", "decision_reason", "review_count", "open_flags")}
    out["mine"] = row["proposed_by"] == principal.account_id
    if not (out["mine"] or principal.kind == "admin"):
        out["decision_reason"] = None
    if "invited" in row:
        out["invited"] = row["invited"]
    if principal.kind == "admin":
        out.update(proposer_name=row["proposer_name"], organisation_name=row["organisation_name"],
                   agree_count=row["agree_count"], disagree_count=row["disagree_count"],
                   ai_verdict=(row["ai_check"] or {}).get("verdict"))
    return out


@router.get("/kb/proposals")
async def proposals(request: Request, scope: Literal["mine", "to_review", "open"] = "mine",
                    principal: Principal = Depends(clinician)) -> list[dict[str, Any]]:
    db = app_state(request).db
    if scope == "mine":
        rows = await store.list_proposals(db, proposed_by=principal.account_id)
    elif scope == "open":
        rows = await store.list_proposals(db, statuses=store.OPEN_STATUSES)
    else:
        if not principal.licensed_for("doctor"):
            return []
        organisations = [m["organisation_id"] for m in await identity.memberships_of(db, principal.account_id)]
        rows = await store.to_review(db, principal.account_id, organisations)
    return [_summary(row, principal) for row in rows]


async def _eligible(request: Request, proposal: dict) -> set[str]:
    rows = await store.eligible_reviewers(app_state(request).db, proposal["proposed_by"], proposal["organisation_id"])
    return {r["account_id"] for r in rows}


@router.get("/kb/proposals/{proposal_id}")
async def proposal_detail(proposal_id: str, request: Request,
                          principal: Principal = Depends(reader)) -> dict[str, Any]:
    state = app_state(request)
    row = await store.get_proposal(state.db, proposal_id)
    admin = principal.kind == "admin"
    mine = bool(row) and row["proposed_by"] == principal.account_id
    if row is None or (row["status"] == "withdrawn" and not (admin or mine)):
        raise _not_found("Suggestion")
    reviews = await store.reviews_of(state.db, proposal_id)
    my_review = next((r for r in reviews if r["reviewer_id"] == principal.account_id), None)
    # A reviewer sees what others thought, and the AI's verdict, only after giving their own.
    revealed = admin or my_review is not None or row["status"] != "peer_review"
    ai_check = row["ai_check"]
    if ai_check and not revealed:
        ai_check = {k: ai_check.get(k) for k in ("status", "at", "sources", "checks")}
    snapshot = state.knowledge.snapshot
    current = overlay.current_body(snapshot.kb, snapshot.entries, row["kind"], row["target_key"]) \
        if row["target_key"] else None
    can_review = (not admin and row["status"] == "peer_review" and my_review is None
                  and principal.licensed_for("doctor") and principal.account_id in await _eligible(request, row))
    flags = await store.list_flags(state.db, status="open", proposal_id=proposal_id)
    out = {
        **_summary(row, principal), "body": row["body"], "rationale": row["rationale"],
        "references": row["reference_links"], "current": current, "revealed": revealed,
        "warnings": (row["validation"] or {}).get("warnings", []), "ai_check": ai_check,
        "reviews": [{**{k: r[k] for k in ("verdict", "comment", "created_at", "reviewer_name", "organisation_name")},
                     "mine": r["reviewer_id"] == principal.account_id} for r in reviews] if revealed else [],
        "my_review": my_review and {"verdict": my_review["verdict"], "comment": my_review["comment"]},
        "can_review": can_review, "can_withdraw": mine and row["status"] in store.OPEN_STATUSES,
        "flags": [_flag_view(f, principal) for f in flags],
    }
    if admin:
        out["admin_edits"] = row["admin_edits"]
        out["preview"] = None
        if row["status"] in store.OPEN_STATUSES:  # against the knowledge base as it is now
            result = await _dry_run(request, row["kind"], row["action"], row["target_key"],
                                    None if row["action"] == "retire" else row["body"])
            if row["action"] != "add" and any(
                    h["created_at"] > row["created_at"]
                    for h in await store.history(state.db, row["kind"], row["target_key"])):
                result.warnings.insert(0, "This entry has changed since the suggestion was made. Approving replaces "
                                          "the current version; check each difference first.")
            out["preview"] = result.public()
        else:
            out["impact_at_submission"] = row["impact"]
    return out


@router.post("/kb/proposals/{proposal_id}/withdraw")
async def withdraw(proposal_id: str, request: Request, principal: Principal = Depends(doctor)) -> dict[str, str]:
    state = app_state(request)
    if not await store.withdraw(state.db, proposal_id, principal.account_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "Only your own open suggestions can be withdrawn.")
    await audit(request, principal, "kb.proposal.withdrawn", entity=proposal_id)
    return {"proposal_id": proposal_id, "status": "withdrawn"}


class Vote(BaseModel):
    verdict: Literal["agree", "disagree", "unsure"]
    comment: str | None = Field(default=None, max_length=1000)


@router.post("/kb/proposals/{proposal_id}/reviews", status_code=status.HTTP_201_CREATED)
async def cast_review(proposal_id: str, vote: Vote, request: Request,
                      principal: Principal = Depends(doctor)) -> dict[str, str]:
    state = app_state(request)
    row = await store.get_proposal(state.db, proposal_id)
    if row is None:
        raise _not_found("Suggestion")
    if row["status"] != "peer_review":
        raise HTTPException(status.HTTP_409_CONFLICT, "Peer review of this suggestion has closed.")
    if principal.account_id not in await _eligible(request, row):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "A suggestion is reviewed by doctors outside the organisation that made it.")
    comment = (vote.comment or "").strip() or None
    if vote.verdict == "disagree" and not comment:
        raise HTTPException(422, "Say why you disagree.")
    _no_nic(comment)
    if not await store.add_review(state.db, proposal_id=proposal_id, reviewer_id=principal.account_id,
                                  organisation_id=principal.organisation_id, verdict=vote.verdict, comment=comment):
        raise HTTPException(status.HTTP_409_CONFLICT, "You have already reviewed this suggestion.")
    await audit(request, principal, "kb.review.cast", entity=proposal_id, after={"verdict": vote.verdict})
    await review.evaluate(state.db, state.settings, state.notifier, proposal_id)
    row = await store.get_proposal(state.db, proposal_id)
    return {"proposal_id": proposal_id, "status": row["status"]}


# --- administration -----------------------------------------------------------------------------

@router.get("/admin/kb/proposals")
async def admin_proposals(request: Request,
                          state_filter: Literal["open", "decided", "awaiting_admin", "peer_review",
                                                "peer_declined"] = Query("open", alias="status"),
                          admin: Principal = Depends(require_admin)) -> list[dict[str, Any]]:
    statuses = {"open": store.OPEN_STATUSES,
                "decided": ("approved", "rejected", "returned", "withdrawn")}.get(state_filter, (state_filter,))
    rows = await store.list_proposals(app_state(request).db, statuses=statuses)
    return [_summary(row, admin) for row in rows]


@router.post("/admin/kb/preview")
async def admin_preview(change: Change, request: Request,
                        admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    result = await _dry_run(request, change.kind, change.action, change.target_key, _checked(change), restore=True)
    return result.public()


async def _apply(request: Request, admin: Principal, **change: Any) -> changes.Applied:
    state = app_state(request)
    try:
        applied = await changes.apply_change(state.db, state.knowledge, state.settings.data_dir,
                                             actor_id=admin.account_id, **change)
    except changes.InvalidChange as exc:
        raise _invalid("This change cannot be made.", exc.problems) from exc
    except changes.ImpactNotAcknowledged as exc:
        lines = [f"{c['case_id']}: {c['before']} → {c['after']}" for c in exc.impact.get("changed_cases", [])]
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "message": "This change alters screening results. Look at the cases and confirm you have seen them.",
            "problems": lines, "impact": exc.impact}) from exc
    except changes.Superseded as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "Someone else has just dealt with this. Reload.") from exc
    await audit(request, admin, f"kb.entry.{_PAST[change['action']]}", entity=applied.entry_id,
                before={"kb_version": applied.version_before, "body": applied.before},
                after={"kb_version": applied.version_after, "key": applied.key, "kind": change["kind"],
                       "body": applied.after},
                note=change["reason"] or None, kb_version=applied.version_after)
    return applied


def _applied(applied: changes.Applied) -> dict[str, Any]:
    return {"entry_id": applied.entry_id, "key": applied.key, "kb_version": applied.version_after,
            "impact": applied.impact}


class Decision(BaseModel):
    action: Literal["approve", "reject", "return"]
    reason: str | None = Field(default=None, max_length=1000)
    body: dict[str, Any] | None = None  # the entry as the administrator corrected it
    impact_acknowledged: bool = False


@router.post("/admin/kb/proposals/{proposal_id}/decision")
async def decide(proposal_id: str, decision: Decision, request: Request,
                 admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    state = app_state(request)
    row = await store.get_proposal(state.db, proposal_id)
    if row is None:
        raise _not_found("Suggestion")
    if row["status"] not in store.OPEN_STATUSES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This suggestion is already {row['status']}.")
    reason = (decision.reason or "").strip()
    out: dict[str, Any] = {"proposal_id": proposal_id}
    if decision.action == "approve":
        if row["status"] == "peer_review":
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "Peer review is still open. Wait for it, or make the change yourself.")
        if row["status"] == "peer_declined" and not reason:
            raise HTTPException(422, "The reviewers declined this. Say why you approve it anyway.")
        body, edits = None, None
        if row["action"] != "retire":
            body = _parse(row["kind"], decision.body) if decision.body is not None else _parse(row["kind"], row["body"])
            edits = {k: [row["body"].get(k), v] for k, v in body.items() if row["body"].get(k) != v} or None
            _no_nic(body, reason)
        applied = await _apply(request, admin, kind=row["kind"], action=row["action"], key=row["target_key"],
                               body=body, origin="community", reason=reason, proposal=row, admin_edits=edits,
                               impact_acknowledged=decision.impact_acknowledged)
        new_status = "approved"
        out.update(_applied(applied))
    else:
        if not reason:
            raise HTTPException(422, "Give a reason; the doctor who suggested this is told it.")
        new_status = "rejected" if decision.action == "reject" else "returned"
        async with state.db.pool.connection() as conn, conn.transaction():
            if not await store.decide(conn, proposal_id, status=new_status, from_statuses=store.OPEN_STATUSES,
                                      decided_by=admin.account_id, reason=reason):
                raise HTTPException(status.HTTP_409_CONFLICT, "Someone else has just dealt with this. Reload.")
    await audit(request, admin, f"kb.proposal.{new_status}", entity=proposal_id, before={"status": row["status"]},
                after={"status": new_status}, note=reason or None, kb_version=state.kb.version)
    words = {"approved": "was approved and is now part of screening", "rejected": "was not accepted",
             "returned": "was sent back to you for changes"}[new_status]
    state.notifier.email(row["proposer_email"], f"PharmaLens: your suggestion {words.split(' and ')[0]}",
                         f"Your suggestion \"{row['title']}\" {words}." + (f"\nReason: {reason}" if reason else ""))
    return {**out, "status": new_status}


class DirectChange(BaseModel):
    reason: str = Field(min_length=5, max_length=500)
    impact_acknowledged: bool = False
    flag_id: str | None = Field(default=None, max_length=60)  # the flag this change answers


class DirectAdd(DirectChange):
    kind: models.Kind
    body: dict[str, Any]


class DirectEdit(DirectChange):
    body: dict[str, Any]


async def _direct(request: Request, admin: Principal, change: DirectChange, *, kind: str, action: str,
                  key: str | None, body: dict | None) -> dict[str, Any]:
    state = app_state(request)
    reason = change.reason.strip()
    _no_nic(body, reason)
    flag = None
    if change.flag_id:
        flag = await store.get_flag(state.db, change.flag_id)
        if flag is None or flag["status"] != "open" or (flag["kind"], flag["key"]) != (kind, key):
            raise HTTPException(status.HTTP_409_CONFLICT, "That flag is not open on this entry.")
    applied = await _apply(request, admin, kind=kind, action=action, key=key, body=body, origin="admin",
                           restore=True, reason=reason, flag_id=change.flag_id, impact_acknowledged=change.impact_acknowledged)
    if flag:
        await _flag_closed(request, admin, flag, "resolved", reason)
    if action != "retire":
        state.verification.entry_later(applied.entry_id)
    return _applied(applied)


@router.post("/admin/kb/entries", status_code=status.HTTP_201_CREATED)
async def add_entry(change: DirectAdd, request: Request,
                    admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    """Add an entry directly; it is live in screening at once."""
    return await _direct(request, admin, change, kind=change.kind, action="add", key=None,
                         body=_parse(change.kind, change.body))


@router.put("/admin/kb/entries/{kind}/{key}")
async def edit_entry(kind: models.Kind, key: str, change: DirectEdit, request: Request,
                     admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    """Correct an entry (curated ones included), or restore a removed one."""
    return await _direct(request, admin, change, kind=kind, action="change", key=key,
                         body=_parse(kind, change.body))


@router.post("/admin/kb/entries/{kind}/{key}/retire")
async def retire_entry(kind: models.Kind, key: str, change: DirectChange, request: Request,
                       admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    return await _direct(request, admin, change, kind=kind, action="retire", key=key, body=None)


@router.get("/admin/kb/flags")
async def admin_flags(request: Request,
                      state_filter: Literal["open", "dismissed", "resolved"] = Query("open", alias="status"),
                      admin: Principal = Depends(require_admin)) -> list[dict[str, Any]]:
    db = app_state(request).db
    widely = {(r["kind"], r["key"]) for r in await store.open_flag_targets(db)
              if r["organisations"] >= review.HIGH_PRIORITY_ORGANISATIONS}
    rows = [{**_flag_view(f, admin), "high_priority": (f["kind"], f["key"]) in widely}
            for f in await store.list_flags(db, status=state_filter)]
    return sorted(rows, key=lambda r: not r["high_priority"])  # stable: newest first within each group


async def _flag_closed(request: Request, admin: Principal, flag: dict, new_status: str, resolution: str) -> None:
    state = app_state(request)
    await audit(request, admin, f"kb.flag.{new_status}", entity=flag["flag_id"], before={"status": "open"},
                after={"status": new_status}, note=resolution, kb_version=state.kb.version)
    if flag["raised_by_email"]:
        outcome = "acted on" if new_status == "resolved" else "reviewed; no change was made"
        state.notifier.email(flag["raised_by_email"], "PharmaLens: your knowledge base flag was reviewed",
                             f"The problem you flagged was {outcome}.\nNote: {resolution}")


class Resolution(BaseModel):
    action: Literal["dismiss", "resolve"]
    resolution: str = Field(min_length=5, max_length=500)


@router.post("/admin/kb/flags/{flag_id}/resolve")
async def resolve_flag(flag_id: str, body: Resolution, request: Request,
                       admin: Principal = Depends(require_admin)) -> dict[str, str]:
    state = app_state(request)
    flag = await store.get_flag(state.db, flag_id)
    if flag is None:
        raise _not_found("Flag")
    new_status = "dismissed" if body.action == "dismiss" else "resolved"
    resolution = body.resolution.strip()
    async with state.db.pool.connection() as conn, conn.transaction():
        if not await store.close_flag(conn, flag_id, status=new_status, resolved_by=admin.account_id,
                                      resolution=resolution):
            raise HTTPException(status.HTTP_409_CONFLICT, "This flag is already closed.")
    await _flag_closed(request, admin, flag, new_status, resolution)
    return {"flag_id": flag_id, "status": new_status}


@router.get("/admin/kb/problems")
async def problems(request: Request, admin: Principal = Depends(require_admin)) -> list[dict[str, Any]]:
    """Approved entries that screening is not using because they no longer fit the curated files."""
    return await store.problems(app_state(request).db)


# --- bulk import --------------------------------------------------------------------------------

# More planned changes than this are counted but not listed in a preview.
MAX_PREVIEW_ROWS = 500


async def _uploads(drugs: UploadFile | None, allergy_classes: UploadFile | None,
                   interactions: UploadFile | None) -> list[bulk.Upload]:
    out = []
    for kind, file in (("drug", drugs), ("allergy_class", allergy_classes), ("interaction", interactions)):
        if file is not None and file.filename:
            # One byte over the limit is enough for the check to refuse it.
            out.append(bulk.Upload(kind, file.filename[-120:], await file.read(bulk.MAX_FILE_BYTES + 1)))
    if not out:
        raise HTTPException(422, "Choose at least one CSV file.")
    return out


@router.get("/admin/kb/import/templates/{kind}.csv")
async def import_template(kind: models.Kind, request: Request,
                          admin: Principal = Depends(require_admin)) -> Response:
    text = bulk.template(kind, app_state(request).knowledge.snapshot.kb)
    name = {"drug": "medicines", "allergy_class": "allergy-classes", "interaction": "interactions"}[kind]
    # The byte-order mark makes spreadsheets read the file as UTF-8; the import ignores it.
    return Response("\ufeff" + text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="pharmalens-{name}.csv"'})


@router.post("/admin/kb/import/preview")
async def import_preview(request: Request, drugs: UploadFile | None = File(None),
                         allergy_classes: UploadFile | None = File(None),
                         interactions: UploadFile | None = File(None),
                         admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    """Check an import without writing anything: what each row would do, what is wrong, and the screening impact."""
    state = app_state(request)
    uploads = await _uploads(drugs, allergy_classes, interactions)
    known = await bulk.known_keys(state.db)
    await state.knowledge.refresh()  # so the version shown is the one the import will be checked against
    snapshot = state.knowledge.snapshot
    plan = await asyncio.to_thread(bulk.plan_batch, state.knowledge.base, snapshot.kb, snapshot.entries, uploads,
                                   state.settings.data_dir, known)
    listed = plan.changes if plan.ok else []
    return {
        "ok": plan.ok, "kb_version": plan.version_before, "counts": plan.counts(),
        "files": bulk.file_facts(uploads, plan.rows),
        "errors": [p.public() for p in plan.errors[:MAX_PREVIEW_ROWS]], "error_count": len(plan.errors),
        "warnings": plan.warnings, "impact": plan.impact,
        "rows": [{"kind": r.kind, "file": r.file, "line": r.line, "action": r.action,
                  "key": None if r.key.startswith("new-") else r.key,
                  "title": models.title_of(r.kind, r.key, r.body), "before": r.before, "after": r.body}
                 for r in listed[:MAX_PREVIEW_ROWS]],
        "rows_not_listed": max(0, len(listed) - MAX_PREVIEW_ROWS),
    }


@router.post("/admin/kb/import", status_code=status.HTTP_201_CREATED)
async def import_apply(request: Request, reason: str = Form(min_length=5, max_length=500),
                       kb_version: str = Form(max_length=40), impact_acknowledged: bool = Form(False),
                       drugs: UploadFile | None = File(None), allergy_classes: UploadFile | None = File(None),
                       interactions: UploadFile | None = File(None),
                       admin: Principal = Depends(require_admin)) -> dict[str, Any]:
    """Apply an import: every row goes live together, or none does. `kb_version` is the one the preview showed."""
    state = app_state(request)
    reason = reason.strip()
    if len(reason) < 5:
        raise HTTPException(422, "Say why you are importing these entries.")
    _no_nic(reason)
    uploads = await _uploads(drugs, allergy_classes, interactions)
    try:
        applied = await bulk.apply_batch(
            state.db, state.knowledge, state.settings.data_dir, uploads=uploads, actor_id=admin.account_id,
            actor_role=admin.role, reason=reason, expected_version=kb_version,
            impact_acknowledged=impact_acknowledged)
    except bulk.Stale as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "The knowledge base changed after this preview. "
                                                      "Check the files again.") from exc
    except changes.InvalidChange as exc:
        raise _invalid("Nothing was imported.", exc.problems[:50]) from exc
    except changes.ImpactNotAcknowledged as exc:
        lines = [f"{c['case_id']}: {c['before']} → {c['after']}" for c in exc.impact.get("changed_cases", [])]
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "message": "This import alters screening results. Look at the cases and confirm you have seen them.",
            "problems": lines, "impact": exc.impact}) from exc
    # Each entry is checked against public sources by the periodic upkeep job, a few at a time.
    return {"import_id": applied.import_id, "counts": applied.counts, "kb_version": applied.version_after}


@router.get("/admin/kb/imports")
async def imports(request: Request, admin: Principal = Depends(require_admin)) -> list[dict[str, Any]]:
    return await store.recent_imports(app_state(request).db)

