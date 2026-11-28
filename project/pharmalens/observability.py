"""Request ids, one access-log line per request, optional JSON logs, readiness and metrics.

What is logged about a request: method, the route template (never the raw path with ids or the query string),
status, duration and a request id. Never bodies, headers, NICs, codes or tokens. Metrics are derived from the
database at scrape time rather than counted in each worker, because every scrape lands on a different worker.
"""

from __future__ import annotations

import contextvars
import json
import logging
import re
import secrets
import time
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from starlette.middleware.base import BaseHTTPMiddleware

from .config import Settings

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
_VALID_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
access_log = logging.getLogger("pharmalens.access")


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {"time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"), "level": record.levelname,
                                 "logger": record.name, "pid": record.process, "message": record.getMessage(),
                                 "request_id": getattr(record, "request_id", "-")}
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        for key in ("method", "route", "status", "ms"):
            if hasattr(record, key):
                entry[key] = getattr(record, key)
        return json.dumps(entry, default=str)


def configure_logging(settings: Settings) -> None:
    """Our handler on the root logger, replacing only an earlier one of ours (so tests' capture handlers stay)."""
    handler = logging.StreamHandler()
    handler.set_name("pharmalens")
    handler.addFilter(RequestIdFilter())
    handler.setFormatter(JsonFormatter() if settings.log_format.lower() == "json" else logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s pid=%(process)d [%(request_id)s]: %(message)s"))
    root = logging.getLogger()
    root.handlers = [h for h in root.handlers if h.get_name() != "pharmalens"] + [handler]
    root.setLevel(logging.INFO)
    # httpx logs each request's full URL, which for openFDA can carry the API key.
    logging.getLogger("httpx").setLevel(logging.WARNING)


class RequestLogMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        supplied = request.headers.get("x-request-id", "")
        request_id = supplied if _VALID_ID.match(supplied) else secrets.token_hex(8)
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            route = request.scope.get("route")
            if request.url.path not in ("/healthz", "/readyz"):
                access_log.info("%s %s %s", request.method, getattr(route, "path", "(no route)"), status_code,
                                extra={"method": request.method, "route": getattr(route, "path", None),
                                       "status": status_code, "ms": round((time.perf_counter() - started) * 1000)})
            request_id_var.reset(token)


router = APIRouter(include_in_schema=False)


@router.get("/readyz")
async def readyz(request: Request, response: Response) -> dict[str, Any]:
    """Ready to serve: the database answers, every migration is applied and the progress listener is connected.
    For the container orchestrator; the proxy does not route it."""
    state = request.app.state
    checks: dict[str, Any] = {}
    try:
        checks["database"] = (await state.db.fetch_one("SELECT 1 AS ok")) is not None
        checks["migrations_pending"] = await state.db.pending_migrations()
    except Exception:
        checks["database"] = False
    checks["progress_listener"] = bool(state.ready) and state.bus.listening.is_set()
    ok = checks.get("database") is True and not checks.get("migrations_pending") and checks["progress_listener"]
    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ready" if ok else "not_ready", **checks}


_GAUGES = (
    ("pharmalens_prescriptions", "Prescriptions by status", "status",
     "SELECT status AS label, count(*) AS value FROM prescriptions GROUP BY status"),
    ("pharmalens_runs_stuck", "Runs in processing or screening for over 10 minutes", None,
     "SELECT count(*) AS value FROM prescriptions WHERE status IN ('processing', 'screening') "
     "AND updated_at < now() - interval '10 minutes'"),
    ("pharmalens_monitor_alerts_open", "Open misuse alerts by severity", "severity",
     "SELECT severity AS label, count(*) AS value FROM monitor_alerts WHERE status = 'open' GROUP BY severity"),
    ("pharmalens_access_pauses_live", "Members whose access to records is paused", None,
     "SELECT count(*) AS value FROM access_pauses WHERE lifted_at IS NULL"),
    ("pharmalens_organisations", "Organisations by status", "status",
     "SELECT status AS label, count(*) AS value FROM organisations GROUP BY status"),
    ("pharmalens_consent_grants_live", "Consents in force", None,
     "SELECT count(*) AS value FROM consent_grants WHERE revoked_at IS NULL AND expires_at > now()"),
    ("pharmalens_e_prescriptions", "E-prescriptions by state", "status",
     "SELECT status AS label, count(*) AS value FROM e_prescriptions GROUP BY status"),
    ("pharmalens_audit_rows_last_hour", "Audit rows written in the last hour", None,
     "SELECT count(*) AS value FROM audit_log WHERE at > now() - interval '1 hour'"),
    ("pharmalens_monitor_last_run_age_seconds", "Seconds since the misuse checks last ran", None,
     "SELECT coalesce(extract(epoch FROM now() - max(last_run)), -1)::bigint AS value FROM job_runs "
     "WHERE job = 'monitor_checks'"),
    ("pharmalens_migrations_pending", "Migrations on disk not yet applied", None, None),
)


@router.get("/metrics")
async def metrics(request: Request) -> Response:
    """Prometheus text, from the database at scrape time. Not under /api, so the proxy does not publish it;
    set METRICS_TOKEN to require a bearer token as well."""
    state = request.app.state
    token = state.settings.metrics_token
    if token and request.headers.get("authorization", "") != f"Bearer {token}":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Metrics need a token.")
    lines: list[str] = []
    for name, help_text, label, query in _GAUGES:
        lines += [f"# HELP {name} {help_text}", f"# TYPE {name} gauge"]
        if query is None:
            lines.append(f"{name} {len(await state.db.pending_migrations())}")
            continue
        for row in await state.db.fetch_all(query):
            lines.append(f'{name}{{{label}="{row["label"]}"}} {row["value"]}' if label else f"{name} {row['value']}")
    return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")
