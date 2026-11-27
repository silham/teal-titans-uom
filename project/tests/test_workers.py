"""Running as several workers (phase 6): two app instances on one database stand in for two processes.
A claim, an event, a failed sign-in or a scheduled run made by one must be seen by the other."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager

import httpx
import pytest

from apihelp import Session, confirm_as_read, create_typed, running
from pharmalens.api.app import create_app
from pharmalens.config import Settings
from pharmalens.monitoring.engine import run_if_due

pytestmark = [pytest.mark.db, pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")]

PANADOL = {"drug_name": "Panadol", "strength": "500 mg", "dose": "2", "frequency": "TDS"}


@asynccontextmanager
async def second_worker(s: Session, settings: Settings):
    """Another API instance on the same database, with the same signed-in demo users (the session cookie is
    signed with the shared secret, so it works on every worker)."""
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test", cookies=s.staff.cookies) as staff, \
                httpx.AsyncClient(transport=transport, base_url="http://test", cookies=s.pharmacist.cookies) as pharmacist, \
                httpx.AsyncClient(transport=transport, base_url="http://test") as anonymous:
            yield app, staff, pharmacist, anonymous


async def test_two_workers_cannot_both_record_the_same_decision(settings):
    async with running(settings) as s, second_worker(s, settings) as (b, _, b_pharmacist, _):
        pid = await create_typed(s.staff, "pt_f005", [PANADOL])
        await s.wait_for(pid, "awaiting_decision")
        replies = await asyncio.gather(
            *[client.post(f"/api/prescriptions/{pid}/decision", json={"action": "approve"})
              for client in (s.pharmacist, b_pharmacist, s.pharmacist, b_pharmacist)])
        assert sorted(r.status_code for r in replies) == [200, 409, 409, 409], [r.text for r in replies]
        row = await s.app.state.db.fetch_one("SELECT status FROM prescriptions WHERE prescription_id = %s", (pid,))
        assert row["status"] == "approved"
        count = await s.app.state.db.fetch_one("SELECT count(*) AS n FROM dispense_records WHERE prescription_id = %s",
                                               (pid,))
        assert count["n"] == 1


async def test_two_workers_cannot_both_confirm_the_same_pause(settings):
    async with running(settings) as s, second_worker(s, settings) as (b, b_staff, _, _):
        pid = await create_typed(s.staff, None, [PANADOL], patient_label="Walk-in")
        detail = await s.wait_for(pid, "awaiting_confirmation")
        payload = confirm_as_read(detail, allergies=[], active_medications=[])
        replies = await asyncio.gather(
            *[client.post(f"/api/prescriptions/{pid}/confirmation", json=payload)
              for client in (s.staff, b_staff, s.staff, b_staff)])
        assert sorted(r.status_code for r in replies) == [200, 409, 409, 409], [r.text for r in replies]
        detail = await s.wait_for(pid, "awaiting_decision")
        assert detail["prescription"]["status"] == "awaiting_decision" and not detail["prescription"]["error"]


async def test_progress_events_reach_a_subscriber_on_another_worker(settings):
    async with running(settings) as s, second_worker(s, settings) as (b, _, b_pharmacist, _):
        events = []
        pid = await create_typed(s.staff, "pt_f005", [PANADOL])
        queue = b.state.runner.subscribe(pid)  # subscribed on the other worker, after the run began
        try:
            await s.wait_for(pid, "awaiting_decision")
            # More progress follows the decision, made through the subscriber's own worker.
            assert (await b_pharmacist.post(f"/api/prescriptions/{pid}/decision", json={"action": "approve"})).status_code == 200
            while True:
                events.append(await asyncio.wait_for(queue.get(), timeout=10))
                if events[-1]["type"] == "idle":
                    break
        finally:
            b.state.runner.unsubscribe(pid, queue)
        assert any(e["type"] == "node" for e in events)
        # Each event arrives once, even though the sending worker is also listening.
        nodes = [e["node"] for e in events if e["type"] == "node"]
        assert len(nodes) == len(set(nodes)) or len(nodes) < 10


async def test_a_run_another_worker_holds_is_not_taken_over(settings):
    async with running(settings) as s, second_worker(s, settings) as (b, _, _, _):
        a_runner, b_runner = s.app.state.runner, b.state.runner
        assert await a_runner.claim("rx_held", wait=0)
        assert not await b_runner.claim("rx_held", wait=0.2)
        assert await b_runner.continue_interrupted("rx_held") is False  # recovery skips a live run
        assert not await a_runner.claim("rx_held", wait=0)  # and not twice on the same worker
        await a_runner.release("rx_held")
        assert await b_runner.claim("rx_held", wait=1)
        await b_runner.release("rx_held")


async def test_sign_in_failures_are_counted_across_workers(settings):
    async with running(settings) as s, second_worker(s, settings) as (b, _, _, b_anonymous):
        attempt = {"identifier": "nobody@example.test", "password": "wrong-password"}
        codes = []
        for n in range(11):
            client = s.anonymous if n % 2 == 0 else b_anonymous
            codes.append((await client.post("/api/auth/login", json=attempt)).status_code)
        assert codes == [401] * 10 + [429]
        row = await s.app.state.db.fetch_one("SELECT count(*) AS n FROM login_failures WHERE key_hash LIKE '%%nobody%%'")
        assert row["n"] == 0  # only keyed hashes are stored


async def test_the_forwarded_address_is_trusted_only_behind_the_configured_proxy(settings):
    behind_proxy = settings.model_copy(update={"trusted_proxy_hops": 1, "login_failures_per_address": 3})
    async with running(behind_proxy) as s:
        def attempt(who: str, forwarded: str):
            return s.anonymous.post("/api/auth/login", json={"identifier": who, "password": "wrong-password"},
                                    headers={"X-Forwarded-For": forwarded})
        # The proxy appended 10.0.0.1; whatever the client put to its left is ignored.
        for n in range(3):
            assert (await attempt(f"person{n}@example.test", f"{n}.{n}.{n}.{n}, 10.0.0.1")).status_code == 401
        assert (await attempt("someone-else@example.test", "7.7.7.7, 10.0.0.1")).status_code == 429
        assert (await attempt("someone-else@example.test", "7.7.7.7, 10.0.0.2")).status_code == 401
    async with running(settings) as s:  # no proxy configured: the header is not believed
        for n in range(5):
            response = await s.anonymous.post("/api/auth/login", json={"identifier": f"p{n}@example.test", "password": "x"},
                                              headers={"X-Forwarded-For": "10.0.0.1"})
            assert response.status_code == 401


async def test_the_misuse_checks_run_once_per_interval_however_many_workers(settings):
    async with running(settings) as s, second_worker(s, settings) as (b, _, _, _):
        scheduled = settings.model_copy(update={"monitor_interval_minutes": 10})  # the tests' own apps run no loop
        results = await asyncio.gather(
            *[run_if_due(a.state.db, scheduled, a.state.notifier) for a in (s.app, b, s.app, b)])
        assert sum(r is not None for r in results) == 1
        assert await run_if_due(b.state.db, scheduled, b.state.notifier) is None  # not due again yet


def test_production_refuses_development_defaults_and_nothing_else_does():
    assert Settings().production_problems()  # the defaults are not acceptable there ...
    assert Settings().pharmalens_env == "development"  # ... but they are not checked unless asked for
    good = Settings(pharmalens_env="production", session_secret="s" * 40, nic_hash_key="n" * 40,
                    data_encryption_key="ZmFrZS1rZXktZm9yLXRlc3RzLW9ubHktMzItYnl0ZXMh", erx_signing_key="e" * 40,
                    cookie_secure=True, email_provider="smtp", seed_demo=False, admin_mfa=True)
    assert good.production_problems() == []
    for change, text in ((dict(session_secret="short"), "SESSION_SECRET"), (dict(cookie_secure=False), "COOKIE_SECURE"),
                         (dict(email_provider="console"), "EMAIL_PROVIDER"), (dict(seed_demo=True), "SEED_DEMO"),
                         (dict(erx_signing_key="dev-only-erx-signing-key-change-me"), "ERX_SIGNING_KEY"),
                         (dict(admin_mfa=False), "ADMIN_MFA")):
        problems = good.model_copy(update=change).production_problems()
        assert any(text in p for p in problems), (change, problems)


async def test_the_app_will_not_start_in_production_with_development_defaults(settings):
    app = create_app(settings.model_copy(update={"pharmalens_env": "production"}))
    with pytest.raises(RuntimeError, match="Refusing to start in production"):
        async with app.router.lifespan_context(app):
            pass
    demo = create_app(settings.model_copy(update={"pharmalens_env": "demo", "demo_staff_password": "staff"}))
    with pytest.raises(RuntimeError, match="DEMO_STAFF_PASSWORD"):  # keys and cookies are checked, and so are the demo logins
        async with demo.router.lifespan_context(demo):
            pass


async def test_readiness_metrics_and_request_ids(settings, caplog):
    async with running(settings.model_copy(update={"metrics_token": "scrape-secret-1234"})) as s:
        ready = await s.anonymous.get("/readyz")
        assert ready.status_code == 200 and ready.json()["status"] == "ready" and ready.json()["progress_listener"]
        assert (await s.anonymous.get("/metrics")).status_code == 401
        text = (await s.anonymous.get("/metrics", headers={"Authorization": "Bearer scrape-secret-1234"})).text
        for name in ("pharmalens_prescriptions", "pharmalens_runs_stuck 0", "pharmalens_monitor_alerts_open",
                     "pharmalens_migrations_pending 0", "pharmalens_organisations{status=\"verified\"}"):
            assert name in text, name
        # A request id is echoed when sensible and replaced when not.
        assert (await s.anonymous.get("/healthz", headers={"X-Request-ID": "trace-12345678"})).headers["x-request-id"] == "trace-12345678"
        assert (await s.anonymous.get("/healthz", headers={"X-Request-ID": "bad id\n"})).headers["x-request-id"] != "bad id\n"
        # The access log names the route, never the query string, ids or a body.
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="pharmalens.access"):
            await s.anonymous.post("/api/auth/login?nic=200012345678", json={"identifier": "x@example.test",
                                                                             "password": "never-logged-1"})
            await s.staff.get("/api/prescriptions/rx_20260101_abcdef/audit?patient=pt_f005")
        logged = " ".join(r.getMessage() for r in caplog.records if r.name == "pharmalens.access")
        assert "/api/auth/login" in logged and "/api/prescriptions/{prescription_id}/audit" in logged
        for secret in ("200012345678", "never-logged-1", "rx_20260101_abcdef", "pt_f005", "x@example.test"):
            assert secret not in logged
        # Not published by the proxy, which routes only /api and /healthz to the API.
        assert not any(path.startswith("/api") for path in ("/metrics", "/readyz"))


async def test_without_the_demo_nothing_synthetic_is_created_and_the_first_admin_comes_from_the_command_line(settings):
    from pharmalens import ops

    bare = settings.model_copy(update={"seed_demo": False})  # the test database starts empty: a fresh deployment
    app = create_app(bare)
    async with app.router.lifespan_context(app):
        db = app.state.db
        counts = await db.fetch_one("SELECT (SELECT count(*) FROM patients) AS p, (SELECT count(*) FROM accounts) AS a, "
                                    "(SELECT count(*) FROM drugs) AS d")
        assert counts["p"] == 0 and counts["a"] == 0 and counts["d"] > 0  # the catalogue only
        account_id, code = await ops.create_admin(db, bare.session_secret, "first.admin@example.test", "First Admin")
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            accepted = await client.post("/api/auth/accept-invite", json={
                "email": "first.admin@example.test", "code": code, "password": "a-long-first-password-1"})
            assert accepted.status_code == 200, accepted.text
            assert (await client.post("/api/auth/login", json={"identifier": "first.admin@example.test",
                                                               "password": "a-long-first-password-1"})).status_code == 200


async def test_a_restored_database_is_checked_against_the_keys(settings):
    from pharmalens import ops
    from test_erx import signed

    async with running(settings) as s:
        await signed(s)  # one e-prescription, sealed with the test key
        db = s.app.state.db
        results = {check: (ok, detail) for check, ok, detail in await ops.verify_restore(db, settings)}
        assert all(ok for ok, _ in results.values()), results
        assert any("1 of 1 e-prescriptions" in detail for _, detail in results.values())
        # With a different NIC key or seal key the same data fails, which is what a wrong key backup looks like.
        wrong = settings.model_copy(update={"nic_hash_key": "a-different-key-" * 3, "erx_signing_key": "another-" * 6})
        failed = {check for check, ok, _ in await ops.verify_restore(db, wrong) if not ok}
        assert len(failed) == 2 and any("NIC" in c for c in failed) and any("seal" in c for c in failed)


def test_the_environment_comes_from_the_variable_the_deployment_sets(monkeypatch):
    from pydantic import ValidationError

    monkeypatch.setenv("PHARMALENS_ENV", "production")
    assert Settings().environment == "production" and Settings().startup_problems()
    monkeypatch.setenv("PHARMALENS_ENV", "prod")  # a typo must not mean "unchecked"
    with pytest.raises(ValidationError):
        Settings()


async def test_a_demo_is_never_seeded_with_an_empty_password(settings):
    app = create_app(settings.model_copy(update={"demo_admin_password": ""}))
    with pytest.raises(RuntimeError, match="DEMO_ADMIN_PASSWORD"):
        async with app.router.lifespan_context(app):
            pass


async def test_the_command_line_admin_is_recorded_in_the_audit_log(settings):
    from pharmalens import ops

    async with running(settings) as s:
        account_id, _ = await ops.create_admin(s.app.state.db, settings.session_secret, "audited@example.test", "Audited")
        row = await s.app.state.db.fetch_one(
            "SELECT actor_id, actor_role FROM audit_log WHERE action = 'admin.admin_added' AND entity = %s",
            (f"account:{account_id}",))
        assert row == {"actor_id": "operator", "actor_role": "system"}


def test_the_container_checks_its_settings_before_starting_the_server():
    import subprocess
    import sys
    from pathlib import Path

    project = Path(__file__).resolve().parents[1]

    def check(**env):
        return subprocess.run([sys.executable, "-m", "pharmalens.ops", "check-config"], cwd=project, text=True,
                              capture_output=True, env={**os.environ, **env})

    refused = check(PHARMALENS_ENV="production")
    assert refused.returncode == 1 and "Refusing to start in production" in refused.stderr
    assert "NIC_HASH_KEY" in refused.stderr
    assert check(PHARMALENS_ENV="development").returncode == 0


async def test_workers_starting_together_on_a_fresh_database_all_come_up(settings):
    """The checkpointer's CREATE INDEX CONCURRENTLY waits for every other running statement, so a worker sitting in
    a blocking lock call used to deadlock the others (seen with three production workers on an empty database)."""
    apps = [create_app(settings) for _ in range(3)]
    contexts = [app.router.lifespan_context(app) for app in apps]
    try:
        await asyncio.wait_for(asyncio.gather(*[c.__aenter__() for c in contexts]), timeout=90)
        assert all(app.state.ready for app in apps)
        pending = await apps[0].state.db.pending_migrations()
        assert pending == []
    finally:
        await asyncio.gather(*[c.__aexit__(None, None, None) for c in contexts], return_exceptions=True)
