"""The committed OpenAPI document is the mobile apps' contract; it must match the code."""

from __future__ import annotations

import json
from pathlib import Path

from pharmalens.api.openapi_export import render

COMMITTED = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"


def test_the_committed_openapi_document_is_current():
    assert COMMITTED.exists(), "run: python -m pharmalens.api.openapi_export docs/openapi.json"
    assert COMMITTED.read_text(encoding="utf-8") == render(), (
        "The API changed but docs/openapi.json did not. Run `make openapi`, then run the Dart contract test "
        "(mobile/packages/pharmalens_api: dart test) and update the client if it fails.")


def test_the_patient_app_endpoints_have_typed_replies():
    paths = json.loads(COMMITTED.read_text(encoding="utf-8"))["paths"]
    for path, method in [("/api/auth/token", "post"), ("/api/auth/refresh", "post"), ("/api/me/profile", "get"),
                         ("/api/me/consent/requests", "get"), ("/api/me/consent/grants", "get"),
                         ("/api/me/access-log", "get"), ("/api/me/devices", "post")]:
        schema = paths[path][method]["responses"]["200"]["content"]["application/json"]["schema"]
        assert "$ref" in schema or "$ref" in schema.get("items", {}), f"{method.upper()} {path} has an untyped reply"
