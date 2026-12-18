"""Configurable SMTP delivery for Mailpit and TLS-enabled production providers."""

import smtplib
import ssl
from contextlib import contextmanager
from email.message import EmailMessage
from html import escape
from typing import Protocol

from config import Settings


class DeliveryUnavailable(Exception):
    pass


class VerificationDelivery(Protocol):
    def ensure_available(self) -> None: ...
    def send(self, email: str, token: str) -> None: ...
    def send_reset(self, email: str, token: str) -> None: ...


class DisabledDelivery:
    def ensure_available(self) -> None:
        raise DeliveryUnavailable()

    def send(self, email: str, token: str) -> None:
        raise DeliveryUnavailable()

    send_reset = send


class SmtpDelivery:
    def __init__(self, settings: Settings):
        self.settings = settings

    @contextmanager
    def connection(self):
        settings = self.settings
        try:
            if settings.smtp_security == "tls":
                client = smtplib.SMTP_SSL(
                    settings.smtp_host,
                    settings.smtp_port,
                    timeout=5,
                    context=ssl.create_default_context(),
                )
            else:
                client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5)
            with client:
                client.ehlo()
                if settings.smtp_security == "starttls":
                    client.starttls(context=ssl.create_default_context())
                    client.ehlo()
                if settings.smtp_username is not None:
                    client.login(settings.smtp_username, settings.smtp_password.get_secret_value())
                yield client
        except (OSError, smtplib.SMTPException):
            # SMTP exceptions can embed recipients/credentials. Never propagate their text.
            raise DeliveryUnavailable() from None

    def ensure_available(self) -> None:
        # Probe even for duplicate signup so mail outage responses do not identify accounts.
        with self.connection() as client:
            status, _message = client.noop()
            if status != 250:
                raise DeliveryUnavailable()

    def send(self, email: str, token: str) -> None:
        self.send_link(email, token, "verify-email", "Verify your HishabAI email", "Verify email")

    def send_reset(self, email: str, token: str) -> None:
        self.send_link(
            email, token, "reset-password", "Reset your HishabAI password", "Reset password"
        )

    def send_link(self, email: str, token: str, path: str, subject: str, button: str) -> None:
        link = str(self.settings.public_base_url).rstrip("/") + f"/auth/{path}#token=" + token
        message = EmailMessage()
        message["From"] = str(self.settings.smtp_from_email)
        message["To"] = email
        message["Subject"] = subject
        expiry = "This single-use link expires in 15 minutes."
        ignore = "If you did not request this, ignore this email."
        message.set_content(
            f"{subject} by opening this link and confirming:\n\n{link}\n\n{expiry}\n{ignore}\n"
        )
        message.add_alternative(
            f'<p>{subject}</p><p><a href="'
            + escape(link, quote=True)
            + f'">{button}</a></p><p>{expiry}</p><p>{ignore}</p>',
            subtype="html",
        )
        with self.connection() as client:
            refused = client.send_message(message)
            if refused:
                raise DeliveryUnavailable()


def configured_delivery(settings: Settings) -> VerificationDelivery:
    if settings.verification_mail_mode == "disabled":
        return DisabledDelivery()
    return SmtpDelivery(settings)


def ensure_delivery_configuration(application, settings: Settings) -> None:
    if settings.app_environment == "test":
        return
    expected = DisabledDelivery if settings.verification_mail_mode == "disabled" else SmtpDelivery
    if type(application.state.verification_delivery) is not expected:
        raise RuntimeError("Synthetic mail delivery requires test environment")
    if settings.app_environment == "production" and settings.verification_mail_mode == "mailpit":
        raise RuntimeError("Mailpit is forbidden in production")
