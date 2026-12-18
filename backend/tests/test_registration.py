"""Synthetic signup/verification cases on migrated file-backed SQLite."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from auth.auth import DatabaseIdentityVerifier, token_digest
from auth.registration import (
    RATE_WINDOW_US,
    VERIFICATION_LIFETIME_US,
    CredentialsError,
    RateLimitError,
    VerificationError,
    consume_rate_limit,
    login,
    signup,
    verify_email,
)
from pydantic import ValidationError
from schemas import CredentialsRequest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from table import AuthRateLimit, AuthSession, PendingSignup, User

NOW = 1_800_000_000_000_000
EMAIL = "synthetic.owner@example.com"
PASSWORD = "synthetic password for signup"


def pending_signup(engine, email=EMAIL, password=PASSWORD, now=NOW):
    messages = []
    with Session(engine) as db:
        signup(
            db, email, password, now, lambda recipient, token: messages.append((recipient, token))
        )
    return messages[0][1]


def verified_owner(engine):
    token = pending_signup(engine)
    with Session(engine) as db:
        verify_email(db, token, NOW)
        return db.scalar(select(User.id).where(User.email == EMAIL))


@pytest.mark.integration
def test_signup_verification_login_flow(migrated_engine):
    token = pending_signup(migrated_engine)
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 0
        pending = db.get(PendingSignup, EMAIL)
        assert pending.token_digest == token_digest(token) and pending.password_hash != PASSWORD
        db.rollback()
        with pytest.raises(CredentialsError):
            login(db, EMAIL, PASSWORD, NOW)
        verify_email(db, token, NOW)
        assert db.get(PendingSignup, EMAIL) is None
        owner = db.scalar(select(User).where(User.email == EMAIL))
        assert owner.email_verified_at_us == NOW
        owner_id = owner.id
        db.rollback()
        credential = login(db, EMAIL, PASSWORD, NOW)
        identity = DatabaseIdentityVerifier().verify(db, credential.token, NOW)
        assert identity.user_id == owner_id
    with migrated_engine.connect() as connection:
        dump = "\n".join(connection.connection.driver_connection.iterdump())
    assert token not in dump and PASSWORD not in dump and credential.token not in dump


@pytest.mark.parametrize("error", ["token", "expired", "future"])
def test_invalid_verification_cannot_create_account(migrated_engine, error):
    token = pending_signup(migrated_engine)
    now = NOW
    if error == "token":
        token = "x" * 43
    elif error == "expired":
        now += VERIFICATION_LIFETIME_US
    elif error == "future":
        now -= 1
    with Session(migrated_engine) as db:
        with pytest.raises(VerificationError):
            verify_email(db, token, now)
        assert db.scalar(select(func.count()).select_from(User)) == 0
        assert db.scalar(select(func.count()).select_from(AuthSession)) == 0


def test_repeated_signup_rotates_only_pending_credentials(migrated_engine):
    original = pending_signup(migrated_engine)
    replacement_password = "another synthetic password"
    replacement = pending_signup(migrated_engine, password=replacement_password)
    with Session(migrated_engine) as db:
        with pytest.raises(VerificationError):
            verify_email(db, original, NOW)
        verify_email(db, replacement, NOW)
        with pytest.raises(VerificationError):
            verify_email(db, replacement, NOW)
    sent = []
    with Session(migrated_engine) as db:
        signup(db, EMAIL, PASSWORD, NOW, lambda *args: sent.append(args))
        assert not sent
        credential = login(db, EMAIL, replacement_password, NOW)
        assert credential.token
        with pytest.raises(CredentialsError):
            login(db, EMAIL, PASSWORD, NOW)


def test_simultaneous_verification_consumes_token_once(migrated_engine):
    token = pending_signup(migrated_engine)
    barrier = Barrier(2)

    def verify():
        with Session(migrated_engine) as db:
            barrier.wait(timeout=10)
            try:
                verify_email(db, token, NOW)
                return "verified"
            except VerificationError:
                return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: verify(), range(2))) == ["rejected", "verified"]
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 1


def test_delivery_failure_keeps_account_unusable_and_can_retry(migrated_engine):
    def failed_delivery(*_args):
        raise OSError("synthetic delivery unavailable")

    with Session(migrated_engine) as db:
        with pytest.raises(OSError):
            signup(db, EMAIL, PASSWORD, NOW, failed_delivery)
        with pytest.raises(CredentialsError):
            login(db, EMAIL, PASSWORD, NOW)
    token = pending_signup(migrated_engine)
    with Session(migrated_engine) as db:
        verify_email(db, token, NOW)
        assert login(db, EMAIL, PASSWORD, NOW)


def test_verification_failure_rolls_back_account_and_token(migrated_engine, monkeypatch):
    token = pending_signup(migrated_engine)
    with Session(migrated_engine) as db:

        def fail_commit():
            db.flush()
            raise RuntimeError("synthetic commit failure")

        monkeypatch.setattr(db, "commit", fail_commit)
        with pytest.raises(RuntimeError):
            verify_email(db, token, NOW)
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 0
        assert db.get(PendingSignup, EMAIL) is not None
        db.rollback()
        verify_email(db, token, NOW)


def test_rate_limits_persist_and_reset_at_expiry(migrated_engine):
    for _ in range(3):
        with Session(migrated_engine) as db:
            consume_rate_limit(db, "signup", EMAIL, "127.0.0.1", NOW)
    with Session(migrated_engine) as db:
        with pytest.raises(RateLimitError) as error:
            consume_rate_limit(db, "signup", EMAIL, "127.0.0.2", NOW + 1)
        assert error.value.retry_after == 900
        consume_rate_limit(db, "signup", EMAIL, "127.0.0.1", NOW + RATE_WINDOW_US)
        assert all(row.attempts == 1 for row in db.scalars(select(AuthRateLimit)))


def test_concurrent_rate_limit_reservation(migrated_engine):
    def reserve(_):
        with Session(migrated_engine) as db:
            try:
                consume_rate_limit(db, "signup", EMAIL, "127.0.0.1", NOW)
                return True
            except RateLimitError:
                return False

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(reserve, range(8)))
    assert sum(results) == 3
    with Session(migrated_engine) as db:
        assert [r.attempts for r in db.scalars(select(AuthRateLimit))] == [3, 3, 3]


def test_email_normalization_and_password_remain_distinct():
    request = CredentialsRequest(email="Owner@Example.COM", password="  synthetic password  ")
    assert request.email == "owner@example.com"
    assert request.password.get_secret_value() == "  synthetic password  "
    assert "synthetic password" not in repr(request)
    assert (
        CredentialsRequest(email="owner+tag@example.com", password=PASSWORD).email
        != "owner@example.com"
    )


@pytest.mark.parametrize(
    "email",
    [
        "bad",
        " a@example.com",
        "a@example.com ",
        "a\n@example.com",
        "Display Name <a@example.com>",
        123,
    ],
)
def test_invalid_email_is_rejected(email):
    with pytest.raises(ValidationError):
        CredentialsRequest(email=email, password=PASSWORD)
