"""Helpers shared by the routers."""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Annotated, Any

from fastapi import HTTPException, Request, Response, status
from pydantic import AfterValidator

from .. import security
from ..contracts.audit import AuditEvent
from ..store import identity, repo
from .auth import COOKIE_NAME, Principal, issue_token


_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


def _email(value: str) -> str:
    value = value.strip()
    if len(value) > 254 or not _EMAIL.match(value):
        raise ValueError("Enter a valid email address.")
    return value


Email = Annotated[str, AfterValidator(_email)]


def app_state(request: Request):
    return request.app.state


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def audit(request: Request, actor: Principal | dict[str, str], action: str, **fields: Any) -> None:
    if isinstance(actor, Principal):
        fields.setdefault("organisation_id", actor.organisation_id)
        actor_id, role = actor.account_id, actor.role
    else:
        actor_id, role = actor["id"], actor["role"]
    await repo.audit(app_state(request).db, AuditEvent(actor_id=actor_id, actor_role=role, action=action, **fields))


def set_session_cookie(request: Request, response: Response, account_id: str, organisation_id: str | None) -> None:
    settings = app_state(request).settings
    token = issue_token(account_id, organisation_id, settings.session_secret, typ="session",
                        lifetime=timedelta(hours=settings.session_hours))
    response.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax", secure=settings.cookie_secure,
                        max_age=settings.session_hours * 3600, path="/")


async def issue_code(request: Request, purpose: str, subject_id: str, minutes: int | None = None) -> tuple[str, str]:
    """Create a one-time code. Returns (challenge_id, code); the caller decides how to deliver the code."""
    state = app_state(request)
    challenge_id, code = security.new_id("otp"), security.new_code()
    await identity.create_challenge(
        state.db, challenge_id=challenge_id, purpose=purpose, subject_id=subject_id,
        code_hash=security.code_hash(state.settings.session_secret, challenge_id, code),
        minutes=minutes or state.settings.otp_minutes,
    )
    return challenge_id, code


async def check_code(request: Request, challenge: dict | None, code: str) -> str:
    """'ok', or why the code was not accepted: wrong, expired, used, locked, unknown."""
    state = app_state(request)
    problem = identity.challenge_usable(challenge, state.settings.otp_max_attempts)
    if problem:
        return problem
    assert challenge is not None
    ok = security.codes_match(state.settings.session_secret, challenge["challenge_id"], code or "",
                              challenge["code_hash"])
    updated = await identity.record_attempt(state.db, challenge["challenge_id"], success=ok)
    if ok:
        return "ok"
    if updated and updated["attempts"] >= state.settings.otp_max_attempts:
        return "locked"
    return "wrong"


CODE_MESSAGES = {
    "wrong": "That code is not right. Check it and try again.",
    "expired": "That code has expired. Ask for a new one.",
    "used": "That code has already been used.",
    "locked": "Too many wrong codes. Ask for a new one.",
    "unknown": "That code is not valid.",
}


def code_error(outcome: str) -> HTTPException:
    return HTTPException(422, CODE_MESSAGES.get(outcome, CODE_MESSAGES["unknown"]))


def attempts_left(challenge: dict | None, max_attempts: int) -> int:
    return max(0, max_attempts - (challenge["attempts"] if challenge else max_attempts))
