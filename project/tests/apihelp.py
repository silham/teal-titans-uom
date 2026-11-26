"""Helpers for the API tests: a running app, signed-in clients and the email outbox."""

from __future__ import annotations

import asyncio
import json
import re
from contextlib import asynccontextmanager

import httpx

from conftest import DATA_DIR
from pharmalens.api.app import create_app
from pharmalens.config import Settings

FIXTURE_IMAGES = DATA_DIR / "fixtures" / "prescriptions"
DEMO_DOMAIN = "demo.pharmalens.test"


class Session:
    """The running app plus signed-in demo clients."""

    def __init__(self, app, transport, staff: httpx.AsyncClient, pharmacist: httpx.AsyncClient,
                 anonymous: httpx.AsyncClient):
        self.app, self.transport = app, transport
        self.staff, self.pharmacist, self.anonymous = staff, pharmacist, anonymous
        self._extra: list[httpx.AsyncClient] = []

    def client(self, **kwargs) -> httpx.AsyncClient:
        client = httpx.AsyncClient(transport=self.transport, base_url="http://test", **kwargs)
        self._extra.append(client)
        return client

    async def login(self, identifier: str, password: str) -> httpx.AsyncClient:
        client = self.client()
        response = await client.post("/api/auth/login", json={"identifier": identifier, "password": password})
        assert response.status_code == 200, response.text
        if response.json().get("mfa_required"):
            code = await self.code_for(f"{identifier}@{DEMO_DOMAIN}" if "@" not in identifier else identifier)
            done = await client.post("/api/auth/mfa", json={"challenge_id": response.json()["challenge_id"], "code": code})
            assert done.status_code == 200, done.text
        return client

    async def outbox(self) -> list:
        await self.app.state.notifier.drain()
        return self.app.state.notifier.sender.outbox

    async def code_for(self, address: str) -> str:
        await self.app.state.notifier.drain()
        message = self.app.state.notifier.sender.last_to(address)
        assert message is not None, f"no email to {address}"
        found = re.search(r"\b(\d{6})\b", message.body)
        assert found, message.body
        return found.group(1)

    async def close(self) -> None:
        for client in self._extra:
            await client.aclose()

    async def wait_for(self, prescription_id: str, *statuses: str, timeout: float = 15.0,
                       client: httpx.AsyncClient | None = None) -> dict:
        client = client or self.staff
        deadline = asyncio.get_event_loop().time() + timeout
        while True:
            detail = (await client.get(f"/api/prescriptions/{prescription_id}")).json()
            status = detail["prescription"]["status"]
            if status in statuses:
                return detail
            if status == "failed":
                raise AssertionError(f"run failed: {detail['prescription']['error']}")
            if asyncio.get_event_loop().time() > deadline:
                raise AssertionError(f"still '{status}', expected one of {statuses}")
            await asyncio.sleep(0.05)


@asynccontextmanager
async def running(settings: Settings):
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as staff, \
                httpx.AsyncClient(transport=transport, base_url="http://test") as pharmacist, \
                httpx.AsyncClient(transport=transport, base_url="http://test") as anonymous:
            assert (await staff.post("/api/auth/login", json={"username": "staff", "password": "staff-pw"})).status_code == 200
            assert (await pharmacist.post("/api/auth/login", json={"username": "pharmacist", "password": "pharm-pw"})).status_code == 200
            session = Session(app, transport, staff, pharmacist, anonymous)
            try:
                yield session
            finally:
                await session.close()


def confirm_as_read(detail: dict, **overrides) -> dict:
    """A confirmation payload that accepts every extracted value unchanged."""
    items = []
    for item in detail["items"]:
        source = item["confirmed"] or item["extracted"]
        line = {"line_no": item["line_no"]}
        for name in ("drug_name", "strength", "form", "dose", "frequency", "duration"):
            line[name] = source[name]["value"]
        items.append(line)
    return {"items": items, **overrides}


async def create_typed(client: httpx.AsyncClient, patient_id: str | None, lines: list[dict], **form) -> str:
    data = {"items": json.dumps(lines), **form}
    if patient_id:
        data["patient_id"] = patient_id
    response = await client.post("/api/prescriptions", data=data)
    assert response.status_code == 201, response.text
    return response.json()["prescription_id"]


async def create_image(client: httpx.AsyncClient, patient_id: str, data: bytes) -> str:
    response = await client.post(
        "/api/prescriptions", data={"patient_id": patient_id}, files={"image": ("rx.png", data, "image/png")}
    )
    assert response.status_code == 201, response.text
    return response.json()["prescription_id"]
