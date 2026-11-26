"""Prototype authentication: seeded demo users, a signed session cookie, role checks.

Enough to demonstrate role-based access and attribute every audited action to a
person. It is not production identity management.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request, status
from pydantic import BaseModel

COOKIE_NAME = "pl_session"
_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}


class User(BaseModel):
    username: str
    display_name: str
    role: str

    @property
    def actor(self) -> dict[str, str]:
        return {"id": self.username, "role": self.role}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_b64, digest_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt, expected = base64.b64decode(salt_b64), base64.b64decode(digest_b64)
    except ValueError:
        return False
    actual = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return hmac.compare_digest(actual, expected)


def issue_token(user: User, secret: str, hours: int) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": user.username, "name": user.display_name, "role": user.role,
         "iat": now, "exp": now + timedelta(hours=hours)},
        secret,
        algorithm="HS256",
    )


def current_user(request: Request) -> User:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in to continue.")
    try:
        claims = jwt.decode(token, request.app.state.settings.session_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has expired. Sign in again.") from exc
    return User(username=claims["sub"], display_name=claims.get("name", claims["sub"]), role=claims["role"])


def require_role(*roles: str):
    def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, f"This action needs the {' or '.join(roles)} role."
            )
        return user

    return dependency
