"""PharmaLens API entry point: `uvicorn main:app --workers 1`."""

import logging

from pharmalens.api.app import create_app

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = create_app()
