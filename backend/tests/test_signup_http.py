"""Complete public flow with isolated email delivery; no external email is sent."""

import asyncio

import httpx
import pytest
from auth.auth import hash_password, utc_now_us
from auth.delivery import DeliveryUnavailable
from auth.http import MAX_AUTH_BODY_BYTES
from config import Settings
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from table import PendingSignup, User

NOW = 1_800_000_000_000_000
EMAIL = "synthetic.signup@example.com"
PASSWORD = "A1!b2#"
PAYLOAD = {"email": EMAIL, "password": PASSWORD}


class CaptureDelivery:
    def __init__(self):
        self.messages = []

    def ensure_available(self):
        pass

    def send(self, email, token):
        self.messages.append((email, token))

    send_reset = send


@pytest.fixture
def signup_app(migrated_engine, test_settings):
    from app import create_app

    delivery = CaptureDelivery()
    application = create_app(settings=test_settings, verification_delivery=delivery)
    application.dependency_overrides[utc_now_us] = lambda: NOW
    return application, delivery


def request(application, path, method="POST", peer="127.0.0.1", **kwargs):
    async def run():
        async with (
            application.router.lifespan_context(application),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=application, client=(peer, 1234)),
                base_url="http://test",
            ) as client,
        ):
            return await client.request(method, path, **kwargs)

    return asyncio.run(run())


def activate(application, delivery):
    result = request(application, "/api/v1/auth/signup", json=PAYLOAD)
    assert result.status_code == 202
    token = delivery.messages[-1][1]
    result = request(application, "/api/v1/auth/verify-email", json={"verification_token": token})
    assert result.status_code == 200


@pytest.mark.contract
def test_signup_login_me_logout_complete_http_flow(signup_app, migrated_engine):
    application, delivery = signup_app
    signup = request(application, "/api/v1/auth/signup", json=PAYLOAD)
    assert signup.status_code == 202 and signup.json()["status"] == "verification_pending"
    token = delivery.messages[0][1]
    assert token not in signup.text and PASSWORD not in signup.text
    assert request(application, "/api/v1/auth/login", json=PAYLOAD).status_code == 401
    confirmed = request(
        application, "/api/v1/auth/verify-email", json={"verification_token": token}
    )
    assert confirmed.json() == {"status": "verified"}
    login = request(application, "/api/v1/auth/login", json=PAYLOAD)
    assert login.status_code == 200 and login.headers["cache-control"] == "no-store"
    assert login.json()["expires_in"] == 1800 and login.json()["token_type"] == "bearer"
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    me = request(application, "/api/v1/me", "GET", headers=headers)
    assert me.status_code == 200 and me.json()["shop"] is None
    assert request(application, "/api/v1/auth/logout", headers=headers).status_code == 204
    assert request(application, "/api/v1/me", "GET", headers=headers).status_code == 401
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 1
        assert db.scalar(select(func.count()).select_from(PendingSignup)) == 0


def test_case_insensitive_login_and_duplicate_signup_preserve_account(signup_app, migrated_engine):
    application, delivery = signup_app
    activate(application, delivery)
    with Session(migrated_engine) as db:
        original_hash = db.scalar(select(User.password_hash))
    result = request(
        application, "/api/v1/auth/signup", json={**PAYLOAD, "password": "C3$d4%"}
    )
    assert result.status_code == 202
    assert len(delivery.messages) == 1
    with Session(migrated_engine) as db:
        assert db.scalar(select(User.password_hash)) == original_hash
        assert db.scalar(select(func.count()).select_from(User)) == 1
    result = request(application, "/api/v1/auth/login", json={**PAYLOAD, "email": EMAIL.upper()})
    assert result.status_code == 200


def test_login_failures_are_generic_for_wrong_missing_disabled_accounts(
    signup_app, migrated_engine
):
    application, delivery = signup_app
    activate(application, delivery)
    responses = [
        request(
            application,
            "/api/v1/auth/login",
            json={**PAYLOAD, "password": "incorrect password here"},
        ),
        request(
            application, "/api/v1/auth/login", json={**PAYLOAD, "email": "missing@example.com"}
        ),
    ]
    with migrated_engine.begin() as connection:
        connection.execute(update(User).values(disabled=True))
    responses.append(request(application, "/api/v1/auth/login", json=PAYLOAD))
    for response in responses:
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"
        assert EMAIL not in response.text and PASSWORD not in response.text
        assert response.headers["www-authenticate"] == "Bearer"


def test_login_rate_limit_is_persistent_and_does_not_trust_forwarded_headers(signup_app):
    application, _delivery = signup_app
    for index in range(10):
        result = request(
            application,
            "/api/v1/auth/login",
            json=PAYLOAD,
            headers={"X-Forwarded-For": f"192.0.2.{index}"},
        )
        assert result.status_code == 401
    result = request(application, "/api/v1/auth/login", json=PAYLOAD)
    assert result.status_code == 429 and result.headers["retry-after"] == "900"
    assert result.json()["error"]["code"] == "RATE_LIMITED"


def test_signup_limit_is_uniform_for_existing_and_new_email(signup_app):
    application, _delivery = signup_app
    for _ in range(3):
        assert request(application, "/api/v1/auth/signup", json=PAYLOAD).status_code == 202
    assert request(application, "/api/v1/auth/signup", json=PAYLOAD).status_code == 429


@pytest.mark.parametrize(
    "payload",
    [
        {"email": EMAIL, "password": "short"},
        {**PAYLOAD, "password": "A1!b2#c3$"},
        {**PAYLOAD, "owner_id": "forged"},
        {**PAYLOAD, "email_verified": True},
        {**PAYLOAD, "password": 12345},
        {**PAYLOAD, "email": "invalid"},
    ],
)
def test_invalid_input_safe_and_has_no_effect(signup_app, migrated_engine, payload):
    application, delivery = signup_app
    response = request(application, "/api/v1/auth/signup", json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_INPUT"
    assert PASSWORD not in response.text
    assert not delivery.messages
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(PendingSignup)) == 0


def test_body_limit_and_json_type_are_enforced_before_account_work(signup_app):
    application, delivery = signup_app
    response = request(
        application,
        "/api/v1/auth/signup",
        content=b"x" * (MAX_AUTH_BODY_BYTES + 1),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    response = request(application, "/api/v1/auth/signup", content="email=value")
    assert response.status_code == 415
    response = request(
        application,
        "/api/v1/auth/signup",
        content="{broken",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert not delivery.messages


def test_oversized_chunked_body_is_rejected(signup_app):
    application, delivery = signup_app

    async def chunks():
        yield b"x" * 4096
        yield b"x" * 4097

    response = request(
        application,
        "/api/v1/auth/signup",
        content=chunks(),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413 and not delivery.messages


def test_disabled_delivery_fails_closed(migrated_engine, test_settings):
    from app import create_app

    application = create_app(settings=test_settings)
    response = request(application, "/api/v1/auth/signup", json=PAYLOAD)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DELIVERY_UNAVAILABLE"
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(PendingSignup)) == 0


def test_failed_delivery_does_not_leak_credentials(signup_app, caplog):
    application, delivery = signup_app

    def fail(email, token):
        raise DeliveryUnavailable()

    delivery.send = fail
    response = request(application, "/api/v1/auth/signup", json=PAYLOAD)
    assert response.status_code == 503
    assert PASSWORD not in response.text and EMAIL not in response.text
    assert EMAIL not in caplog.text and PASSWORD not in caplog.text
    assert request(application, "/api/v1/auth/login", json=PAYLOAD).status_code == 401


def test_mailpit_development_flow_is_loopback_only(migrated_engine, test_settings):
    from app import create_app

    delivery = CaptureDelivery()
    settings = test_settings.model_copy(update={"verification_mail_mode": "mailpit"})
    application = create_app(settings=settings, verification_delivery=delivery)
    response = request(
        application,
        "/api/v1/auth/signup",
        json=PAYLOAD,
        peer="192.0.2.1",
        headers={"X-Forwarded-For": "127.0.0.1"},
    )
    assert response.status_code == 403 and not delivery.messages
    activate(application, delivery)
    assert request(application, "/api/v1/auth/login", json=PAYLOAD).status_code == 200
    assert request(application, "/api/v1/auth/mail", "GET").status_code == 404


def test_local_delivery_forbidden_in_production(test_settings, db_engine):
    from app import create_app

    with pytest.raises(ValidationError, match="forbidden in production"):
        Settings(_env_file=None, app_environment="production", verification_mail_mode="mailpit")
    settings = test_settings.model_copy(update={"app_environment": "production"})
    with pytest.raises(RuntimeError, match="test environment"):
        create_app(settings=settings, verification_delivery=CaptureDelivery())
    application = create_app(settings=settings)
    application.state.verification_delivery = CaptureDelivery()
    with pytest.raises(RuntimeError, match="test environment"):
        request(application, "/api/v1/auth/signup", json=PAYLOAD)


def test_public_openapi_schemas_and_security(signup_app):
    application, _delivery = signup_app
    schema = application.openapi()
    for path in ("signup", "verify-email", "login", "resend-verification"):
        operation = schema["paths"][f"/api/v1/auth/{path}"]["post"]
        assert not operation.get("security")
        for code in ("400", "401", "413", "415", "422", "429", "500", "503"):
            assert operation["responses"][code]["content"]["application/json"]["schema"][
                "$ref"
            ].endswith("/ErrorEnvelope")
    password = schema["components"]["schemas"]["CredentialsRequest"]["properties"]["password"]
    assert password["format"] == "password" and password["writeOnly"]
    assert (password["minLength"], password["maxLength"]) == (6, 128)
    signup = schema["components"]["schemas"]["SignupRequest"]["properties"]["password"]
    assert (signup["minLength"], signup["maxLength"]) == (6, 8)
    reset = schema["components"]["schemas"]["ResetPasswordRequest"]["properties"]["new_password"]
    assert (reset["minLength"], reset["maxLength"]) == (6, 8)
    assert schema["paths"]["/api/v1/me"]["get"]["security"]


def test_login_accepts_a_password_from_the_previous_policy(signup_app, migrated_engine):
    application, delivery = signup_app
    activate(application, delivery)
    previous_password = "synthetic legacy password"
    with Session(migrated_engine) as db, db.begin():
        db.execute(
            update(User).where(User.email == EMAIL).values(password_hash=hash_password(previous_password))
        )
    response = request(
        application, "/api/v1/auth/login", json={**PAYLOAD, "password": previous_password}
    )
    assert response.status_code == 200


def test_resend_rotates_token_without_changing_password(signup_app, migrated_engine):
    application, delivery = signup_app
    assert request(application, "/api/v1/auth/signup", json=PAYLOAD).status_code == 202
    first = delivery.messages[-1][1]
    with Session(migrated_engine) as db:
        stored_hash = db.get(PendingSignup, EMAIL).password_hash
    result = request(application, "/api/v1/auth/resend-verification", json={"email": EMAIL.upper()})
    assert result.status_code == 202
    second = delivery.messages[-1][1]
    assert second != first
    with Session(migrated_engine) as db:
        assert db.get(PendingSignup, EMAIL).password_hash == stored_hash
    assert (
        request(
            application, "/api/v1/auth/verify-email", json={"verification_token": first}
        ).status_code
        == 400
    )
    assert (
        request(
            application, "/api/v1/auth/verify-email", json={"verification_token": second}
        ).status_code
        == 200
    )
    # Existing, absent and disabled accounts all return the same accepted response.
    for address in (EMAIL, "missing@example.com"):
        assert (
            request(
                application, "/api/v1/auth/resend-verification", json={"email": address}
            ).status_code
            == 202
        )
    assert len(delivery.messages) == 2


def test_resend_can_replace_expired_token_and_shares_send_limit(signup_app):
    application, delivery = signup_app
    request(application, "/api/v1/auth/signup", json=PAYLOAD)
    old = delivery.messages[-1][1]
    application.dependency_overrides[utc_now_us] = lambda: NOW + 901_000_000
    assert (
        request(
            application, "/api/v1/auth/verify-email", json={"verification_token": old}
        ).status_code
        == 400
    )
    assert (
        request(application, "/api/v1/auth/resend-verification", json={"email": EMAIL}).status_code
        == 202
    )
    new = delivery.messages[-1][1]
    assert (
        request(
            application, "/api/v1/auth/verify-email", json={"verification_token": new}
        ).status_code
        == 200
    )


def test_signup_and_resend_cannot_bypass_shared_limit(signup_app):
    application, _delivery = signup_app
    assert request(application, "/api/v1/auth/signup", json=PAYLOAD).status_code == 202
    for _ in range(2):
        assert (
            request(
                application, "/api/v1/auth/resend-verification", json={"email": EMAIL}
            ).status_code
            == 202
        )
    assert request(application, "/api/v1/auth/signup", json=PAYLOAD).status_code == 429
    assert (
        request(application, "/api/v1/auth/resend-verification", json={"email": EMAIL}).status_code
        == 429
    )


def test_verification_page_is_read_only_and_does_not_echo_credentials(signup_app, migrated_engine):
    application, delivery = signup_app
    request(application, "/api/v1/auth/signup", json=PAYLOAD)
    token = delivery.messages[0][1]
    page = request(application, "/auth/verify-email", "GET")
    assert page.status_code == 200 and token not in page.text
    assert "history.replaceState" in page.text and "addEventListener('click'" in page.text
    assert "#token=" not in page.text  # page has no embedded credential
    assert page.headers["referrer-policy"] == "no-referrer"
    assert page.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 0
