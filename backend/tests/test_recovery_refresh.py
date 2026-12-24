from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from auth.auth import REFRESH_LIFETIME_US, SESSION_LIFETIME_US, token_digest, utc_now_us
from auth.delivery import DeliveryUnavailable
from auth.recovery import RESET_LIFETIME_US
from sqlalchemy import select
from sqlalchemy.orm import Session
from table import AuthSession, PasswordReset, RefreshToken

from tests.test_signup_http import EMAIL, NOW, PAYLOAD, activate, request

pytest_plugins = ["tests.test_signup_http"]

AUTH = "/api/v1/auth"
NEW_PASSWORD = "A1!🚀b2#z"


def login(application, payload=PAYLOAD):
    response = request(application, AUTH + "/login", json=payload)
    assert response.status_code == 200
    return response.json()


def refresh(application, credentials):
    return request(
        application, AUTH + "/refresh", json={"refresh_token": credentials["refresh_token"]}
    )


def bearer(credentials):
    return {"Authorization": "Bearer " + credentials["access_token"]}


def me(application, credentials):
    return request(application, "/api/v1/me", "GET", headers=bearer(credentials)).status_code


def reset(application, token):
    return request(
        application,
        AUTH + "/reset-password",
        json={"reset_token": token, "new_password": NEW_PASSWORD},
    )


@pytest.mark.contract
def test_recovery_rotates_proof_and_revokes_every_device(signup_app):
    application, delivery = signup_app
    activate(application, delivery)
    first, second = login(application), login(application)

    def forgot(email):
        return request(application, AUTH + "/forgot-password", json={"email": email})

    known = forgot(EMAIL)
    old_token = delivery.messages[-1][1]
    assert forgot("missing@example.com").json() == known.json()
    assert forgot(EMAIL).status_code == 202
    current_token = delivery.messages[-1][1]
    assert current_token not in known.text
    assert reset(application, old_token).status_code == 400
    page = request(application, "/auth/reset-password", "GET")
    assert page.status_code == 200 and page.headers["referrer-policy"] == "no-referrer"
    assert "length < 6 || length > 8" in page.text
    for invalid in ("short", "A1!b2#c3$"):
        rejected = request(
            application, AUTH + "/reset-password",
            json={"reset_token": current_token, "new_password": invalid},
        )
        assert rejected.status_code == 422
    assert reset(application, current_token).status_code == 204
    assert reset(application, current_token).json()["error"]["code"] == "RESET_INVALID"
    for credentials in (first, second):
        assert me(application, credentials) == 401
        assert refresh(application, credentials).status_code == 401
    assert request(application, AUTH + "/login", json=PAYLOAD).status_code == 401
    assert me(application, login(application, {**PAYLOAD, "password": NEW_PASSWORD})) == 200


@pytest.mark.integration
def test_reset_expiry_and_concurrent_consumption(signup_app):
    application, delivery = signup_app
    activate(application, delivery)
    request(application, AUTH + "/forgot-password", json={"email": EMAIL})
    application.dependency_overrides[utc_now_us] = lambda: NOW + RESET_LIFETIME_US
    assert reset(application, delivery.messages[-1][1]).status_code == 400
    request(application, AUTH + "/forgot-password", json={"email": EMAIL})
    token = delivery.messages[-1][1]
    start = Barrier(2)

    def confirm():
        start.wait(timeout=5)
        return reset(application, token).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(confirm) for _ in range(2)]
        assert sorted(attempt.result(timeout=15) for attempt in attempts) == [204, 400]


@pytest.mark.contract
def test_refresh_extends_access_then_reuse_revokes_only_one_device(signup_app):
    application, delivery = signup_app
    activate(application, delivery)
    first, other = login(application), login(application)
    initial_access_expiry = NOW + SESSION_LIFETIME_US
    application.dependency_overrides[utc_now_us] = lambda: initial_access_expiry
    assert me(application, first) == 401
    renewed = refresh(application, first)
    assert renewed.status_code == 200
    assert (
        renewed.json()["refresh_expires_in"]
        == (REFRESH_LIFETIME_US - SESSION_LIFETIME_US) // 1_000_000
    )
    assert me(application, renewed.json()) == 200
    assert refresh(application, first).status_code == 401
    assert me(application, renewed.json()) == 401
    assert refresh(application, renewed.json()).status_code == 401
    assert refresh(application, other).status_code == 200


@pytest.mark.integration
def test_concurrent_refresh_reuse_revokes_the_winner(signup_app):
    application, delivery = signup_app
    activate(application, delivery)
    original = login(application)
    start = Barrier(2)

    def rotate():
        start.wait(timeout=5)
        return refresh(application, original)

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(rotate) for _ in range(2)]
        winner, loser = sorted(
            (attempt.result(timeout=15) for attempt in attempts),
            key=lambda result: result.status_code,
        )
    assert (winner.status_code, loser.status_code) == (200, 401)
    assert me(application, winner.json()) == 401


@pytest.mark.parametrize("logout", ["logout", "logout-all"])
def test_refresh_respects_logout_and_absolute_expiry(signup_app, logout):
    application, delivery = signup_app
    activate(application, delivery)
    logged_in, second = login(application), login(application)
    assert request(application, AUTH + "/" + logout, headers=bearer(logged_in)).status_code == 204
    assert refresh(application, logged_in).status_code == 401
    assert refresh(application, second).status_code == (401 if logout == "logout-all" else 200)
    expiring = login(application)
    application.dependency_overrides[utc_now_us] = lambda: NOW + REFRESH_LIFETIME_US - 1_000_000
    renewed = refresh(application, expiring).json()
    assert renewed["expires_in"] == renewed["refresh_expires_in"] == 1
    application.dependency_overrides[utc_now_us] = lambda: NOW + REFRESH_LIFETIME_US
    assert me(application, renewed) == 401
    assert refresh(application, renewed).status_code == 401


def test_reset_and_refresh_credentials_are_stored_only_as_digests(signup_app, migrated_engine):
    application, delivery = signup_app
    activate(application, delivery)
    credentials = login(application)
    request(application, AUTH + "/forgot-password", json={"email": EMAIL})
    with Session(migrated_engine) as db:
        assert db.scalar(select(AuthSession.token_digest)) == token_digest(
            credentials["access_token"]
        )
        assert db.scalar(select(RefreshToken.token_digest)) == token_digest(
            credentials["refresh_token"]
        )
        assert db.scalar(select(PasswordReset.token_digest)) == token_digest(
            delivery.messages[-1][1]
        )


def test_recovery_delivery_failure_has_same_response_as_unknown_account(
    signup_app, monkeypatch, caplog
):
    application, delivery = signup_app
    activate(application, delivery)

    def fail_delivery(*_):
        raise DeliveryUnavailable("synthetic smtp diagnostic")

    monkeypatch.setattr(delivery, "send_reset", fail_delivery)
    registered = request(application, AUTH + "/forgot-password", json={"email": EMAIL})
    unknown = request(application, AUTH + "/forgot-password", json={"email": "unknown@example.com"})
    assert registered.status_code == unknown.status_code == 202
    assert registered.json() == unknown.json()
    assert "synthetic smtp diagnostic" not in caplog.text
