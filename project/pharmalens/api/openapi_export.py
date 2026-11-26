"""Write the API's OpenAPI document: `python -m pharmalens.api.openapi_export docs/openapi.json`.

The committed docs/openapi.json is the contract the mobile apps' Dart client is generated from
(mobile/tool/generate_api.sh). tests/test_openapi.py fails when it no longer matches the code.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from ..config import Settings
from .app import create_app


def document() -> dict:
    # No database is touched: the document comes from the routes and models alone.
    app = create_app(Settings(database_url="postgresql://unused/unused", session_secret="x" * 32))
    return app.openapi()


def render() -> str:
    return json.dumps(document(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "docs/openapi.json")
    target.write_text(render(), encoding="utf-8")
    print(f"wrote {target}")
