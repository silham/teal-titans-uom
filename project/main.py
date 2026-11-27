"""PharmaLens API entry point: `uvicorn main:app` (several workers are fine: see docs/OPERATIONS.md)."""

from pharmalens.api.app import create_app

app = create_app()
