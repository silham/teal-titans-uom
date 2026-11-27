"""Consent requests and grants."""

from __future__ import annotations

from .db import Database


async def create_request(
    db: Database, *, request_id: str, organisation_id: str, requested_by: str, patient_id: str | None,
    nic_hash: str, purpose: str, scope: list[str], duration_hours: int, otp_challenge_id: str, minutes: int,
    started_via: str = "nic",
) -> None:
    await db.execute(
        """INSERT INTO consent_requests (request_id, organisation_id, requested_by, patient_id, nic_hash, purpose,
                                         scope, duration_hours, status, otp_challenge_id, expires_at, started_via)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'pending', %s, now() + make_interval(mins => %s), %s)""",
        (request_id, organisation_id, requested_by, patient_id, nic_hash, purpose, scope, duration_hours,
         otp_challenge_id, minutes, started_via),
    )


async def get_request(db: Database, request_id: str) -> dict | None:
    return await db.fetch_one(
        """SELECT r.*, o.name AS organisation_name, o.kind AS organisation_kind, a.display_name AS requester_name
           FROM consent_requests r JOIN organisations o USING (organisation_id)
           JOIN accounts a ON a.account_id = r.requested_by
           WHERE r.request_id = %s""",
        (request_id,),
    )


async def expire_stale_requests(db: Database) -> None:
    await db.execute(
        "UPDATE consent_requests SET status = 'expired' WHERE status = 'pending' AND expires_at <= now()"
    )


async def set_request_outcome(
    db: Database, request_id: str, status: str, *, via: str | None = None, grant_id: str | None = None
) -> bool:
    """Move a pending request to its outcome. False if it was no longer pending (a double click, a race)."""
    count = await db.execute(
        """UPDATE consent_requests SET status = %s, decided_via = %s, grant_id = %s, decided_at = now()
           WHERE request_id = %s AND status = 'pending'""",
        (status, via, grant_id, request_id),
    )
    return count == 1


async def count_recent_requests(db: Database, *, requested_by: str | None = None, organisation_id: str | None = None,
                                nic_hash: str | None = None, minutes: int = 60) -> int:
    filters = [(c, v) for c, v in (("requested_by", requested_by), ("organisation_id", organisation_id),
                                   ("nic_hash", nic_hash)) if v is not None]
    assert filters, "count_recent_requests needs at least one filter"
    where = " AND ".join(f"{column} = %s" for column, _ in filters)
    row = await db.fetch_one(
        f"""SELECT count(*) AS n FROM consent_requests
            WHERE {where} AND created_at > now() - make_interval(mins => %s)""",
        (*[v for _, v in filters], minutes),
    )
    return int(row["n"]) if row else 0


async def failed_codes_for_nic(db: Database, nic_hash: str, hours: int = 24) -> int:
    """Wrong codes entered against any request for this NIC, by anyone, in the last `hours`."""
    row = await db.fetch_one(
        """SELECT COALESCE(sum(c.attempts - CASE WHEN c.consumed_at IS NOT NULL THEN 1 ELSE 0 END), 0) AS n
           FROM consent_requests r JOIN otp_challenges c ON c.challenge_id = r.otp_challenge_id
           WHERE r.nic_hash = %s AND r.created_at > now() - make_interval(hours => %s)""",
        (nic_hash, hours),
    )
    return int(row["n"]) if row else 0


async def pending_for_patient(db: Database, patient_id: str) -> list[dict]:
    return await db.fetch_all(
        """SELECT r.request_id, r.purpose, r.scope, r.duration_hours, r.created_at, r.expires_at,
                  o.name AS organisation_name, o.kind AS organisation_kind, a.display_name AS requester_name
           FROM consent_requests r JOIN organisations o USING (organisation_id)
           JOIN accounts a ON a.account_id = r.requested_by
           WHERE r.patient_id = %s AND r.status = 'pending' AND r.expires_at > now()
           ORDER BY r.created_at DESC""",
        (patient_id,),
    )


async def create_grant(
    db: Database, *, grant_id: str, patient_id: str, organisation_id: str, purpose: str, scope: list[str],
    method: str, hours: int, request_id: str | None = None,
) -> None:
    await db.execute(
        """INSERT INTO consent_grants (grant_id, patient_id, organisation_id, purpose, scope, method, request_id,
                                       expires_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, now() + make_interval(hours => %s))
           ON CONFLICT (grant_id) DO NOTHING""",
        (grant_id, patient_id, organisation_id, purpose, scope, method, request_id, hours),
    )


async def live_grant(db: Database, patient_id: str, organisation_id: str, purpose: str | None = None,
                     grant_id: str | None = None) -> dict | None:
    """The newest grant in force for this organisation and patient (optionally a specific one)."""
    where, params = ["patient_id = %s", "organisation_id = %s", "revoked_at IS NULL", "expires_at > now()"], \
        [patient_id, organisation_id]
    if purpose:
        where.append("purpose = %s")
        params.append(purpose)
    if grant_id:
        where.append("grant_id = %s")
        params.append(grant_id)
    return await db.fetch_one(
        f"SELECT * FROM consent_grants WHERE {' AND '.join(where)} ORDER BY created_at DESC LIMIT 1", tuple(params)
    )


async def get_grant(db: Database, grant_id: str) -> dict | None:
    return await db.fetch_one("SELECT * FROM consent_grants WHERE grant_id = %s", (grant_id,))


async def grants_for_patient(db: Database, patient_id: str, *, live_only: bool = False) -> list[dict]:
    clause = "AND g.revoked_at IS NULL AND g.expires_at > now()" if live_only else ""
    return await db.fetch_all(
        f"""SELECT g.grant_id, g.purpose, g.scope, g.method, g.created_at, g.expires_at, g.revoked_at,
                   g.organisation_id, o.name AS organisation_name, o.kind AS organisation_kind,
                   (g.revoked_at IS NULL AND g.expires_at > now()) AS live
            FROM consent_grants g JOIN organisations o USING (organisation_id)
            WHERE g.patient_id = %s {clause} ORDER BY g.created_at DESC""",
        (patient_id,),
    )


async def revoke_grant(db: Database, grant_id: str, patient_id: str, by: str) -> bool:
    count = await db.execute(
        """UPDATE consent_grants SET revoked_at = now(), revoked_by = %s
           WHERE grant_id = %s AND patient_id = %s AND revoked_at IS NULL""",
        (by, grant_id, patient_id),
    )
    return count == 1
