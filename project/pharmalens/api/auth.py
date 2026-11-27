"""Authentication and authorisation.

Web browsers carry a signed session in an httpOnly cookie; the mobile apps send a
short-lived bearer token and renew it with a rotating refresh token. Both resolve
to the same `Principal`, rebuilt from the database on every request so that a
suspension, a removed membership or a revoked licence applies at once.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Literal

import jwt
from fastapi import Depends, HTTPException, Request, status
from pydantic import BaseModel

from ..store import identity, repo
from ..store import scanner as scanner_store

COOKIE_NAME = "pl_session"
_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}
_ROLE_ORDER = ("pharmacist", "doctor", "staff", "owner")


# --- passwords --------------------------------------------------------------------

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        scheme, salt_b64, digest_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt, expected = base64.b64decode(salt_b64), base64.b64decode(digest_b64)
    except ValueError:
        return False
    actual = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return hmac.compare_digest(actual, expected)


PASSWORD_RULE = "Use at least 10 characters."


def password_problem(password: str) -> str | None:
    return PASSWORD_RULE if len(password) < 10 else None


# --- principal --------------------------------------------------------------------

class Principal(BaseModel):
    account_id: str
    display_name: str
    email: str
    kind: Literal["patient", "professional", "admin"]
    account_status: str
    organisation_id: str | None = None
    organisation_name: str | None = None
    organisation_kind: str | None = None
    organisation_status: str | None = None
    roles: list[str] = []
    verified_licences: list[str] = []  # kinds of professional registration an admin has verified
    patient_id: str | None = None

    def licensed_for(self, role: str) -> bool:
        """Holds `role` and a verified registration of the same kind (a doctor's registration does not
        make someone a pharmacist)."""
        return role in self.roles and role in self.verified_licences

    @property
    def licence_verified(self) -> bool:
        clinical = [r for r in ("pharmacist", "doctor") if r in self.roles]
        return bool(clinical) and all(self.licensed_for(r) for r in clinical)

    @property
    def role(self) -> str:
        """One role for display and the audit log; the full set is in `roles`."""
        if self.kind in ("admin", "patient"):
            return self.kind
        for role in _ROLE_ORDER:
            if role in self.roles:
                return role
        return "member"

    @property
    def actor(self) -> dict[str, str]:
        return {"id": self.account_id, "role": self.role, "organisation_id": self.organisation_id or ""}

    @property
    def can_work(self) -> bool:
        """An active member of a verified organisation."""
        return (self.kind == "professional" and self.account_status == "active"
                and self.organisation_id is not None and self.organisation_status == "verified")

    def public(self) -> dict:
        return {
            "account_id": self.account_id, "username": self.account_id, "display_name": self.display_name,
            "email": self.email, "kind": self.kind, "role": self.role, "roles": self.roles,
            "organisation": ({"organisation_id": self.organisation_id, "name": self.organisation_name,
                              "kind": self.organisation_kind, "status": self.organisation_status}
                             if self.organisation_id else None),
            "licence_verified": self.licence_verified, "verified_licences": self.verified_licences,
            "patient_id": self.patient_id,
        }


# --- tokens -----------------------------------------------------------------------

def issue_token(account_id: str, organisation_id: str | None, secret: str, *, typ: str,
                lifetime: timedelta, device_id: str | None = None) -> str:
    now = datetime.now(timezone.utc)
    claims = {"sub": account_id, "org": organisation_id, "typ": typ, "iat": now, "exp": now + lifetime}
    if device_id:
        claims["dev"] = device_id
    return jwt.encode(claims, secret, algorithm="HS256")


def _bearer(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return None


async def load_principal(request: Request, account_id: str, organisation_id: str | None) -> Principal:
    db = request.app.state.db
    row = await identity.principal_row(db, account_id, organisation_id)
    if row is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.")
    if row["account_status"] == "suspended":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This account is suspended. Contact PharmaLens support.")
    patient_id = None
    if row["kind"] == "patient":
        patient = await repo.get_patient_by_account(db, account_id)
        patient_id = patient["patient_id"] if patient else None
    return Principal(
        account_id=row["account_id"], display_name=row["display_name"], email=row["email"], kind=row["kind"],
        account_status=row["account_status"], organisation_id=row["organisation_id"],
        organisation_name=row["organisation_name"], organisation_kind=row["organisation_kind"],
        organisation_status=row["organisation_status"], roles=list(row["roles"] or []),
        verified_licences=list(row["verified_licences"] or []), patient_id=patient_id,
    )


async def current_principal(request: Request) -> Principal:
    token, expected = _bearer(request), "access"
    if token is None:
        token, expected = request.cookies.get(COOKIE_NAME), "session"
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.")
    try:
        claims = jwt.decode(token, request.app.state.settings.session_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has expired. Sign in again.") from exc
    if claims.get("typ") != expected:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.")
    return await load_principal(request, claims["sub"], claims.get("org"))


# --- dependencies -----------------------------------------------------------------

def require_member(*roles: str, licence: bool = False):
    """An active member of a verified organisation, holding one of `roles` (any role if none given).
    With licence=True the member's professional registration must also be verified."""

    def dependency(principal: Principal = Depends(current_principal)) -> Principal:
        if principal.kind != "professional":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This is for pharmacy and clinic accounts.")
        if principal.organisation_id is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not a member of an organisation.")
        if principal.organisation_status == "suspended":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your organisation is suspended. Contact PharmaLens support.")
        if principal.organisation_status != "verified":
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                "Your organisation has not been verified yet. An administrator will review it.")
        if principal.account_status != "active":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your account is not active.")
        if roles and not set(roles) & set(principal.roles):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"This action needs the {' or '.join(roles)} role.")
        clinical = [r for r in roles if r in ("pharmacist", "doctor")] if roles else []
        if licence and not any(principal.licensed_for(r) for r in clinical or ("pharmacist", "doctor")):
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                "Your professional registration has not been verified yet.")
        return principal

    return dependency


def require_signed_in_member(principal: Principal = Depends(current_principal)) -> Principal:
    """Any professional with an organisation, verified or not (used to see registration status)."""
    if principal.kind != "professional" or principal.organisation_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This is for pharmacy and clinic accounts.")
    return principal


def require_admin(principal: Principal = Depends(current_principal)) -> Principal:
    if principal.kind != "admin" or principal.account_status != "active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This needs a PharmaLens administrator.")
    return principal


def require_patient(principal: Principal = Depends(current_principal)) -> Principal:
    if principal.kind != "patient" or principal.patient_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This is for patient accounts.")
    if principal.account_status != "active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Verify your email address first.")
    return principal


# --- sign-in rate limiting ----------------------------------------------------------

class AttemptLimiter:
    """Failed sign-ins per key within a window. In memory: the API runs as a single
    worker for now; this moves to the database when it scales out (phase 6)."""

    def __init__(self, limit: int, window_s: int) -> None:
        self.limit, self.window_s = limit, window_s
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _trim(self, key: str) -> deque[float]:
        entries, cutoff = self._failures[key], time.monotonic() - self.window_s
        while entries and entries[0] < cutoff:
            entries.popleft()
        return entries

    def blocked(self, *keys: str) -> bool:
        return any(len(self._trim(k)) >= self.limit for k in keys)

    def fail(self, *keys: str) -> None:
        now = time.monotonic()
        for key in keys:
            self._trim(key).append(now)

    def clear(self, key: str) -> None:
        self._failures.pop(key, None)


# --- scanner phones -------------------------------------------------------------------
#
# A paired phone gets tokens of their own type ("scanner"), so every other route, which only accepts
# "session" and "access", refuses them without a list to keep up to date. Each request rebuilds the
# member and checks the phone is still paired, so unpairing, removal or suspension apply at once.

SCANNER_ROLES = ("staff", "pharmacist")


class ScannerPrincipal(BaseModel):
    member: Principal
    device_id: str

    @property
    def actor(self) -> dict[str, str]:
        return {**self.member.actor, "device_id": self.device_id}


async def scanner_member(request: Request, account_id: str, organisation_id: str | None, device_id: str) -> ScannerPrincipal:
    device = await scanner_store.live_scanner_device(request.app.state.db, device_id)
    if device is None or device["account_id"] != account_id or device["organisation_id"] != organisation_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "This phone is no longer paired. Pair it again from the web.")
    member = await load_principal(request, account_id, organisation_id)
    if (member.organisation_id != organisation_id or not member.can_work or member.organisation_kind != "pharmacy"
            or not set(SCANNER_ROLES) & set(member.roles)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This phone's member can no longer scan for this pharmacy.")
    await scanner_store.touch_device(request.app.state.db, device_id)  # "last used" on the Phones page
    return ScannerPrincipal(member=member, device_id=device_id)


async def current_scanner(request: Request) -> ScannerPrincipal:
    token = _bearer(request)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Pair this phone first.")
    try:
        claims = jwt.decode(token, request.app.state.settings.session_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has expired.") from exc
    if claims.get("typ") != "scanner" or not claims.get("dev"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This is for paired scanner phones.")
    return await scanner_member(request, claims["sub"], claims.get("org"), claims["dev"])
