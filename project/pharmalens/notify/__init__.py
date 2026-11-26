"""Outgoing messages: email now, SMS later, behind one interface.

The console sender logs each message and keeps it in memory, which is what
development and the tests use (codes are read from the API log or the outbox).
"""

from __future__ import annotations

import asyncio
import logging
import smtplib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.message import EmailMessage

from ..config import Settings

log = logging.getLogger("pharmalens.notify")


@dataclass(frozen=True)
class Message:
    to: str
    subject: str
    body: str
    sent_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class Sender:
    name = "base"

    async def send(self, message: Message) -> None:
        raise NotImplementedError


class ConsoleSender(Sender):
    name = "console"

    def __init__(self) -> None:
        self.outbox: list[Message] = []

    async def send(self, message: Message) -> None:
        self.outbox.append(message)
        log.info("EMAIL to %s | %s\n%s", message.to, message.subject, message.body)

    def last_to(self, address: str) -> Message | None:
        for message in reversed(self.outbox):
            if message.to.lower() == address.lower():
                return message
        return None


class SmtpSender(Sender):
    name = "smtp"

    def __init__(self, settings: Settings) -> None:
        if not settings.smtp_host:
            raise ValueError("EMAIL_PROVIDER=smtp needs SMTP_HOST.")
        self._s = settings

    def _send_blocking(self, message: Message) -> None:
        email = EmailMessage()
        email["From"], email["To"], email["Subject"] = self._s.email_from, message.to, message.subject
        email.set_content(message.body)
        with smtplib.SMTP(self._s.smtp_host, self._s.smtp_port, timeout=20) as smtp:
            if self._s.smtp_starttls:
                smtp.starttls()
            if self._s.smtp_username:
                smtp.login(self._s.smtp_username, self._s.smtp_password)
            smtp.send_message(email)

    async def send(self, message: Message) -> None:
        await asyncio.to_thread(self._send_blocking, message)


class SmsSender(Sender):
    """Placeholder for a Sri Lankan SMS gateway (planned for a later phase)."""

    name = "sms"

    async def send(self, message: Message) -> None:
        raise NotImplementedError("SMS is not available yet.")


def get_email_sender(settings: Settings) -> Sender:
    provider = settings.email_provider.strip().lower()
    if provider == "console":
        return ConsoleSender()
    if provider == "smtp":
        return SmtpSender(settings)
    raise ValueError(f"Unknown EMAIL_PROVIDER '{settings.email_provider}'. Use console or smtp.")


class Notifier:
    """Sends in the background so a slow mail server never changes response times
    (which would also reveal whether a NIC matched a registered patient)."""

    def __init__(self, sender: Sender) -> None:
        self.sender = sender
        self._tasks: set[asyncio.Task] = set()

    def email(self, to: str, subject: str, body: str) -> None:
        task = asyncio.create_task(self._deliver(Message(to=to, subject=subject, body=body)))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _deliver(self, message: Message) -> None:
        try:
            await self.sender.send(message)
        except Exception:
            log.exception("could not send email to %s (%s)", message.to, message.subject)

    async def drain(self) -> None:
        """Wait for queued messages (tests, shutdown)."""
        if self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)
