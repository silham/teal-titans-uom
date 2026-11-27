"""Operator commands, run inside the API container:

    python -m pharmalens.ops create-admin --email you@example.lk --name "Your Name"
    python -m pharmalens.ops verify-restore
    python -m pharmalens.ops check-config

`create-admin` makes the first administrator on a deployment that has no demo accounts (SEED_DEMO=false); the
invitation code is printed here, never emailed, so only whoever runs the command sees it.
`verify-restore` checks a restored database against the keys in the environment: run it against the restored
copy before relying on a backup (see docs/OPERATIONS.md).
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from . import security
from .config import get_settings
from .eprescribing import intact
from .contracts.audit import AuditEvent
from .store import erx as erx_store
from .store import identity, repo
from .store.db import Database, migration_files

AUDIT_TRIGGERS = ("audit_log_no_change", "audit_log_no_truncate")


async def create_admin(db: Database, secret: str, email: str, name: str) -> tuple[str, str]:
    """An invited administrator; returns (account_id, code). The code is valid for 24 hours."""
    if await identity.find_account_by_email(db, email) is not None:
        raise SystemExit("An account with this email already exists.")
    account_id = security.new_id("adm")
    await identity.create_account(db, account_id=account_id, email=email, display_name=name, kind="admin",
                                  status="invited", password_hash=None)
    challenge_id, code = security.new_id("otp"), security.new_code()
    await identity.create_challenge(db, challenge_id=challenge_id, purpose="invite", subject_id=account_id,
                                    code_hash=security.code_hash(secret, challenge_id, code), minutes=60 * 24)
    await repo.audit(db, AuditEvent(actor_id="operator", actor_role="system", action="admin.admin_added",
                                    entity=f"account:{account_id}", note="Created from the command line."))
    return account_id, code


async def verify_restore(db: Database, settings) -> list[tuple[str, bool, str]]:
    """(check, passed, detail) for each thing a restored database must satisfy."""
    results: list[tuple[str, bool, str]] = []
    pending = await db.pending_migrations()
    total = len(migration_files())
    # A backup from before an upgrade legitimately lacks the newest migrations: the API applies them at start-up.
    # A database with none recorded was not restored properly.
    results.append(("migrations are recorded", len(pending) < total,
                    ("pending, applied when the API starts: " + ", ".join(pending)) if pending else "current"))

    triggers = {r["tgname"] for r in await db.fetch_all("SELECT tgname FROM pg_trigger WHERE NOT tgisinternal")}
    missing = [t for t in AUDIT_TRIGGERS if t not in triggers]
    results.append(("the audit log is still append-only", not missing, "triggers present" if not missing
                    else "missing: " + ", ".join(missing)))

    cipher = security.FieldCipher(settings.data_encryption_key)
    patients = await db.fetch_all("SELECT patient_id, nic_hash, nic_encrypted FROM patients WHERE nic_encrypted IS NOT NULL")
    bad = []
    for row in patients:
        try:
            ok = security.keyed_hash(settings.nic_hash_key, "nic:" + security.normalise_nic(cipher.decrypt(row["nic_encrypted"]))) \
                == row["nic_hash"]
        except Exception:
            ok = False
        if not ok:
            bad.append(row["patient_id"])
    results.append(("stored NICs decrypt and match their lookup hash (both keys are the right ones)", not bad,
                    f"{len(patients) - len(bad)} of {len(patients)} patients"))

    erx_ids = [r["e_prescription_id"] for r in await db.fetch_all("SELECT e_prescription_id FROM e_prescriptions")]
    broken = []
    for erx_id in erx_ids:
        row = await erx_store.get(db, erx_id)
        if row is None or not intact(settings.erx_signing_key, row):
            broken.append(erx_id)
    results.append(("e-prescription seals verify (ERX_SIGNING_KEY is the right one)", not broken,
                    f"{len(erx_ids) - len(broken)} of {len(erx_ids)} e-prescriptions"))

    counts = await db.fetch_one(
        "SELECT (SELECT count(*) FROM accounts) AS accounts, (SELECT count(*) FROM patients) AS patients, "
        "(SELECT count(*) FROM prescriptions) AS prescriptions, (SELECT count(*) FROM audit_log) AS audit_rows")
    results.append(("row counts", True, ", ".join(f"{k} {v}" for k, v in (counts or {}).items())))
    return results


def check_config() -> int:
    """Exit non-zero, saying why, if this environment's settings may not start. Run before the server starts,
    so a refusal is a failed container with a clear message and an exit status, not worker processes that
    quietly give up one by one."""
    problems = get_settings().startup_problems()
    if problems:
        print(f"Refusing to start in {get_settings().pharmalens_env}:\n - " + "\n - ".join(problems), file=sys.stderr)
        return 1
    return 0


async def _main(args: argparse.Namespace) -> int:
    settings = get_settings()
    db = Database(settings.database_url, 2)
    await db.open()
    try:
        if args.command == "create-admin":
            account_id, code = await create_admin(db, settings.session_secret, args.email.strip(), args.name.strip())
            print(f"Administrator invited: {args.email}\nInvitation code (valid 24 hours): {code}\n"
                  "They set a password at /invite with their email address and this code.")
            return 0
        results = await verify_restore(db, settings)
        for check, passed, detail in results:
            print(f"{'PASS' if passed else 'FAIL'}  {check}: {detail}")
        return 0 if all(passed for _, passed, _ in results) else 1
    finally:
        await db.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m pharmalens.ops")
    sub = parser.add_subparsers(dest="command", required=True)
    admin = sub.add_parser("create-admin", help="invite the first platform administrator")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    sub.add_parser("verify-restore", help="check a restored database against the keys in the environment")
    sub.add_parser("check-config", help="refuse (exit 1) if the settings may not start in this environment")
    args = parser.parse_args()
    sys.exit(check_config() if args.command == "check-config" else asyncio.run(_main(args)))


if __name__ == "__main__":
    main()
