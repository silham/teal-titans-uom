"""Identifiers, one-time codes and field encryption.

NICs are never stored in plain text: a keyed hash is used for lookup and an
encrypted copy for display to the patient. One-time codes are stored as keyed
hashes bound to their challenge, so a leaked table reveals no usable code.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass

from cryptography.fernet import Fernet, InvalidToken

_OLD_NIC = re.compile(r"^(\d{9})[VX]$")
_NEW_NIC = re.compile(r"^\d{12}$")


class InvalidNic(ValueError):
    pass


def normalise_nic(raw: str) -> str:
    """Return the 12-digit form of a Sri Lankan NIC.

    Old-format numbers (9 digits + V/X) are converted so both forms of the same
    card match: 19 + YY + DDD + 0 + SSS + C. The conversion rule needs checking
    against the Department for Registration of Persons before real use.
    """
    value = re.sub(r"[\s-]", "", raw or "").upper()
    if _NEW_NIC.match(value):
        return value
    old = _OLD_NIC.match(value)
    if old:
        digits = old.group(1)
        return f"19{digits[0:2]}{digits[2:5]}0{digits[5:8]}{digits[8]}"
    raise InvalidNic("Enter a valid NIC number: 12 digits, or 9 digits followed by V or X.")


def keyed_hash(key: str, value: str) -> str:
    return hmac.new(key.encode(), value.encode(), hashlib.sha256).hexdigest()


def nic_hash(key: str, raw_nic: str) -> str:
    return keyed_hash(key, "nic:" + normalise_nic(raw_nic))


def mask_nic(nic: str) -> str:
    return "•" * (len(nic) - 4) + nic[-4:]


@dataclass(frozen=True)
class FieldCipher:
    key: str

    def encrypt(self, value: str) -> str:
        return Fernet(self.key.encode()).encrypt(value.encode()).decode()

    def decrypt(self, token: str) -> str | None:
        try:
            return Fernet(self.key.encode()).decrypt(token.encode()).decode()
        except (InvalidToken, ValueError):
            return None


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def new_code(digits: int = 6) -> str:
    return f"{secrets.randbelow(10 ** digits):0{digits}d}"


def code_hash(key: str, challenge_id: str, code: str) -> str:
    return keyed_hash(key, f"otp:{challenge_id}:{code.strip()}")


def codes_match(key: str, challenge_id: str, code: str, stored_hash: str) -> bool:
    return hmac.compare_digest(code_hash(key, challenge_id, code), stored_hash)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)
