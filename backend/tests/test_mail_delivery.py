import json
import re
import secrets
from email import policy
from email.parser import BytesParser
from urllib.request import urlopen
from uuid import uuid4

import pytest
from auth.delivery import DeliveryUnavailable, SmtpDelivery
from config import Settings
from pydantic import ValidationError

from tests.test_signup_http import PASSWORD


class FakeSMTP:
    def __init__(self, *args, **kwargs):
        self.calls = []
        self.messages = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        pass

    def ehlo(self):
        self.calls.append("ehlo")

    def starttls(self, *, context):
        assert context.check_hostname
        self.calls.append("starttls")

    def login(self, username, password):
        self.calls.append("login")

    def noop(self):
        return 250, b"OK"

    def send_message(self, message):
        self.messages.append(message)
        return {}


@pytest.mark.parametrize("security", ["starttls", "tls"])
def test_smtp_security_and_trusted_link_origin(monkeypatch, security):
    import auth.delivery as delivery_module

    client = FakeSMTP()

    def connect(*args, **kwargs):
        if security == "tls":
            assert kwargs["context"].check_hostname
        assert kwargs["timeout"] == 5
        return client

    monkeypatch.setattr(delivery_module.smtplib, "SMTP", connect)
    monkeypatch.setattr(delivery_module.smtplib, "SMTP_SSL", connect)
    settings = Settings(
        _env_file=None,
        verification_mail_mode="smtp",
        smtp_security=security,
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_username="synthetic-user",
        smtp_password="synthetic-smtp-password",
        smtp_from_email="no-reply@example.com",
        public_base_url="https://app.example.com",
    )
    delivery = SmtpDelivery(settings)
    delivery.ensure_available()
    token = secrets.token_urlsafe(32)
    delivery.send("test@example.com", token)
    assert "login" in client.calls
    if security == "starttls":
        assert client.calls[:3] == ["ehlo", "starttls", "ehlo"]
    message = client.messages[0]
    assert (
        f"https://app.example.com/auth/verify-email#token={token}"
        in message.get_body(preferencelist=("plain",)).get_content()
    )
    assert token not in message["Subject"]
    assert "synthetic-smtp-password" not in repr(settings)


@pytest.mark.parametrize(
    "values",
    [
        {"verification_mail_mode": "smtp"},
        {"verification_mail_mode": "mailpit", "smtp_host": "remote.example.com"},
        {
            "verification_mail_mode": "smtp",
            "smtp_security": "tls",
            "public_base_url": "http://remote.example.com",
        },
        {"public_base_url": "https://user:pass@example.com"},
        {"public_base_url": "https://example.com?token=bad"},
        {"smtp_username": "user"},
    ],
)
def test_unsafe_mail_configuration_rejected(values):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)


def test_smtp_failure_is_sanitized(monkeypatch):
    import auth.delivery as delivery_module

    def fail(*_args, **_kwargs):
        raise delivery_module.smtplib.SMTPAuthenticationError(535, b"synthetic-private-diagnostic")

    monkeypatch.setattr(delivery_module.smtplib, "SMTP", fail)
    settings = Settings(_env_file=None, verification_mail_mode="mailpit")
    with pytest.raises(DeliveryUnavailable) as failure:
        SmtpDelivery(settings).ensure_available()
    assert "synthetic-private-diagnostic" not in str(failure.value)


@pytest.mark.integration
def test_real_mailpit_signup_resend_verify_login_logout(request, migrated_engine, test_settings):
    if not request.config.getoption("--mailpit"):
        pytest.skip("Start local Mailpit and pass --mailpit for the SMTP/API integration test")
    from app import create_app
    from auth.auth import utc_now_us

    from tests.test_signup_http import request as send

    settings = test_settings.model_copy(update={"verification_mail_mode": "mailpit"})
    application = create_app(settings=settings)
    now = utc_now_us()
    application.dependency_overrides[utc_now_us] = lambda: now
    email = f"integration-{uuid4().hex}@example.com"
    payload = {"email": email, "password": PASSWORD}
    assert send(application, "/api/v1/auth/signup", json=payload).status_code == 202

    def received_token(path="verify-email"):
        with urlopen("http://127.0.0.1:8025/api/v1/messages", timeout=5) as response:
            listing = json.load(response)
        message = next(
            m for m in listing["messages"] if any(t["Address"] == email for t in m["To"])
        )
        with urlopen(
            "http://127.0.0.1:8025/api/v1/message/" + message["ID"] + "/raw", timeout=5
        ) as response:
            parsed = BytesParser(policy=policy.default).parsebytes(response.read())
        text = parsed.get_body(preferencelist=("plain",)).get_content()
        return re.search(rf"/auth/{path}#token=([A-Za-z0-9_-]{{43}})", text).group(1)

    old_token = received_token()
    assert send(application, "/api/v1/auth/login", json=payload).status_code == 401
    assert (
        send(application, "/api/v1/auth/resend-verification", json={"email": email}).status_code
        == 202
    )
    new_token = received_token()
    assert old_token != new_token
    assert (
        send(
            application, "/api/v1/auth/verify-email", json={"verification_token": old_token}
        ).status_code
        == 400
    )
    assert send(application, "/auth/verify-email", "GET").status_code == 200
    assert (
        send(
            application, "/api/v1/auth/verify-email", json={"verification_token": new_token}
        ).status_code
        == 200
    )
    assert (
        send(
            application, "/api/v1/auth/verify-email", json={"verification_token": new_token}
        ).status_code
        == 400
    )
    logged_in = send(application, "/api/v1/auth/login", json=payload)
    assert logged_in.status_code == 200
    headers = {"Authorization": "Bearer " + logged_in.json()["access_token"]}
    assert send(application, "/api/v1/me", "GET", headers=headers).status_code == 200
    assert send(application, "/api/v1/auth/logout-all", headers=headers).status_code == 204
    assert send(application, "/api/v1/me", "GET", headers=headers).status_code == 401
    credentials = send(application, "/api/v1/auth/login", json=payload).json()
    assert (
        send(application, "/api/v1/auth/forgot-password", json={"email": email}).status_code == 202
    )
    reset_token = received_token("reset-password")
    assert send(application, "/auth/reset-password", "GET").status_code == 200
    updated = {"email": email, "password": "replacement synthetic password"}
    assert (
        send(
            application,
            "/api/v1/auth/reset-password",
            json={
                "reset_token": reset_token,
                "new_password": updated["password"],
            },
        ).status_code
        == 204
    )
    assert (
        send(
            application,
            "/api/v1/auth/refresh",
            json={
                "refresh_token": credentials["refresh_token"],
            },
        ).status_code
        == 401
    )
    assert send(application, "/api/v1/auth/login", json=updated).status_code == 200
