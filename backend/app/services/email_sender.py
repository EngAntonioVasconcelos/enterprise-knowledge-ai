"""How an e-mail leaves the platform.

The provider is chosen together with hosting (Phase 8). Until then the only
sender writes messages to the console, for development.
"""

import logging
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage as MimeMessage
from typing import Protocol


logger = logging.getLogger("eka.email")


@dataclass(frozen=True)
class EmailMessage:
    sender: str
    recipient: str
    subject: str
    body: str


class EmailSender(Protocol):
    def send(self, message: EmailMessage) -> None:
        """Deliver the message or raise; never return on failure."""


class ConsoleEmailSender:
    """Development only: prints the message, one-time link included."""

    def send(self, message: EmailMessage) -> None:
        logger.warning(
            "DEVELOPMENT EMAIL (not delivered)\n"
            "From: %s\nTo: %s\nSubject: %s\n\n%s",
            message.sender,
            message.recipient,
            message.subject,
            message.body,
        )


class SmtpEmailSender:
    """Any provider that speaks SMTP (Brevo, Scaleway TEM...), with
    STARTTLS and a login. Only the settings change between providers."""

    def __init__(self) -> None:
        from app.core.config import settings

        if not settings.SMTP_HOST:
            raise ValueError("SMTP_HOST is not set")
        self.settings = settings

    def send(self, message: EmailMessage) -> None:
        s = self.settings
        mime = MimeMessage()
        mime["From"] = message.sender
        mime["To"] = message.recipient
        mime["Subject"] = message.subject
        mime.set_content(message.body)
        with smtplib.SMTP(s.SMTP_HOST, s.SMTP_PORT, timeout=30) as server:
            if s.SMTP_STARTTLS:
                server.starttls(context=ssl.create_default_context())
            if s.SMTP_USERNAME:
                server.login(s.SMTP_USERNAME, s.SMTP_PASSWORD or "")
            server.send_message(mime)


SENDERS = {
    "console": ConsoleEmailSender,
    "smtp": SmtpEmailSender,
}

# Senders that do not reach the recipient. While one of them is in use,
# the API hands the invitation link to the person who invites.
DEVELOPMENT_SENDERS = frozenset({"console"})


def delivers_email(name: str) -> bool:
    return name not in DEVELOPMENT_SENDERS


def get_email_sender(name: str) -> EmailSender:
    try:
        return SENDERS[name]()
    except KeyError:
        raise ValueError(f"Unknown email sender: {name}") from None
