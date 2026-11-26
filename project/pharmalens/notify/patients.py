"""Telling a patient that someone changed their record.

Emails say who changed the record and how many items, never what they are: email is not a safe place
for health details. The patient reads the entries in the app.
"""

from __future__ import annotations

from typing import Any

from ..store import identity, repo
from ..store.db import Database

KIND_WORDS = {"allergy": ("allergy", "allergies"), "medication": ("current medicine", "current medicines"),
              "condition": ("condition", "conditions"), "vital": ("measurement", "measurements"),
              "no_known_allergies": ("note that you have no known allergies",) * 2,
              "no_current_medications": ("note that you take no medicines",) * 2}


def describe_kinds(kinds: list[str]) -> str:
    counts: dict[str, int] = {}
    for kind in kinds:
        counts[kind] = counts.get(kind, 0) + 1
    parts = []
    for kind, n in counts.items():
        singular, plural = KIND_WORDS.get(kind, ("item", "items"))
        parts.append(singular if kind.startswith("no_") else f"{n} {singular if n == 1 else plural}")
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


async def organisation_name(db: Database, organisation_id: str | None) -> str:
    row = await identity.get_organisation(db, organisation_id) if organisation_id else None
    return row["name"] if row else "A pharmacy or clinic"


async def tell_patient(db: Database, notifier: Any, patient_id: str | None, subject: str, body: str) -> None:
    if notifier is None or not patient_id:
        return
    patient = await repo.get_patient_identity(db, patient_id)
    if patient and patient["email"] and patient["account_status"] == "active":
        notifier.email(patient["email"], subject, body + "\n\nOpen the PharmaLens app to see your record. If "
                       "anything is wrong, you can dispute it there.")
