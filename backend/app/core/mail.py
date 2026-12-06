"""Outgoing email: address normalization and pluggable delivery backends.

Backends (MAIL_BACKEND):
- `smtp`: real delivery through any SMTP provider (Postmark, SES, Mailgun,
  Fastmail, ...). Required in production.
- `outbox`: development only. Each message is written to MAIL_OUTBOX_DIR as an
  `.eml` file readable only by the current user. Nothing leaves the machine, and
  links are never printed to logs.
- `disabled`: messages are dropped.

Message bodies contain single-use secrets, so they are never logged: log lines
carry only the template name and a delivery outcome.
"""

from __future__ import annotations

import asyncio
import logging
import os
import smtplib
import ssl
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from pathlib import Path
from typing import Protocol

from email_validator import EmailNotValidError, validate_email

from app.core.config import Settings

logger = logging.getLogger("chessway.mail")

EMAIL_MAX_LENGTH = 254  # RFC 5321 path limit


class InvalidEmailError(ValueError):
    pass


def normalize_email(value: str) -> str:
    """Canonical form used for lookups and uniqueness.

    Syntax check only (no DNS). The domain is IDNA-normalized and the whole
    address lower-cased: mailbox names are case-sensitive in theory, but no
    real provider treats them that way, and lower-casing prevents look-alike
    duplicates. Provider-specific tricks (Gmail dots, `+tags`) are left alone
    because they are legitimately different addresses elsewhere.
    """
    candidate = value.strip()
    if not candidate or len(candidate) > EMAIL_MAX_LENGTH:
        raise InvalidEmailError("Enter a valid email address.")
    try:
        result = validate_email(
            candidate,
            check_deliverability=False,
            allow_smtputf8=False,
            allow_quoted_local=False,
            allow_domain_literal=False,
        )
    except EmailNotValidError as exc:
        raise InvalidEmailError("Enter a valid email address.") from exc
    # ASCII form (IDNA "xn--" domain) so one mailbox has exactly one spelling.
    normalized = (result.ascii_email or result.normalized).lower()
    if len(normalized) > EMAIL_MAX_LENGTH:
        raise InvalidEmailError("Enter a valid email address.")
    return normalized


@dataclass(frozen=True, slots=True)
class OutgoingEmail:
    to: str
    subject: str
    text: str
    # Template name for logs/metrics. Never the body.
    template: str


class Mailer(Protocol):
    async def send(self, message: OutgoingEmail) -> None: ...


def _build(message: OutgoingEmail, sender: str) -> EmailMessage:
    email = EmailMessage()
    email["From"] = sender
    email["To"] = message.to
    email["Subject"] = message.subject
    email["Date"] = formatdate(localtime=False)
    domain = parseaddr(sender)[1].rpartition("@")[2] or "localhost"
    email["Message-ID"] = make_msgid(domain=domain)
    email["Auto-Submitted"] = "auto-generated"
    # Template name (e.g. reset_password): lets tools and tests find a message
    # in the outbox without parsing its body. Not sensitive.
    email["X-Chessway-Template"] = message.template
    email.set_content(message.text)
    return email


class SmtpMailer:
    def __init__(self, settings: Settings) -> None:
        if not settings.smtp_host:  # pragma: no cover - rejected by Settings
            raise ValueError("SMTP_HOST is required")
        self._host = settings.smtp_host
        self._port = settings.smtp_port
        self._username = settings.smtp_username
        self._password = settings.smtp_password
        self._security = settings.smtp_security
        self._timeout = settings.smtp_timeout_seconds
        self._sender = settings.mail_from

    def _send_sync(self, email: EmailMessage) -> None:
        context = ssl.create_default_context()
        smtp: smtplib.SMTP
        if self._security == "ssl":
            smtp = smtplib.SMTP_SSL(self._host, self._port, timeout=self._timeout, context=context)
        else:
            smtp = smtplib.SMTP(self._host, self._port, timeout=self._timeout)
        with smtp:
            if self._security == "starttls":
                smtp.starttls(context=context)
            if self._username and self._password is not None:
                smtp.login(self._username, self._password.get_secret_value())
            smtp.send_message(email)

    async def send(self, message: OutgoingEmail) -> None:
        await asyncio.to_thread(self._send_sync, _build(message, self._sender))


class OutboxMailer:
    """Development delivery: one private `.eml` file per message."""

    def __init__(self, settings: Settings) -> None:
        self.directory = Path(settings.mail_outbox_dir).resolve()
        self._sender = settings.mail_from

    def _write(self, email: EmailMessage) -> Path:
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        path = self.directory / f"{stamp}-{uuid.uuid4().hex[:8]}.eml"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(email.as_bytes())
        return path

    async def send(self, message: OutgoingEmail) -> None:
        path = await asyncio.to_thread(self._write, _build(message, self._sender))
        logger.info("mail: %s written to outbox file %s", message.template, path.name)


class NullMailer:
    async def send(self, message: OutgoingEmail) -> None:
        logger.warning("mail: %s dropped (MAIL_BACKEND=disabled)", message.template)


def make_mailer(settings: Settings) -> Mailer:
    if settings.mail_backend == "smtp":
        return SmtpMailer(settings)
    if settings.mail_backend == "outbox":
        return OutboxMailer(settings)
    return NullMailer()


async def deliver(mailer: Mailer, message: OutgoingEmail) -> None:
    """Send from a background task: failures are logged, never raised."""
    try:
        await mailer.send(message)
    except Exception as exc:
        # Exception type only: SMTP errors can echo recipient or message data.
        logger.error("mail: %s delivery failed (%s)", message.template, type(exc).__name__)
