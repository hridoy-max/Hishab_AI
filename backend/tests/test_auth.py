"""Isolated synthetic accounts only; never provision a development account."""

import asyncio
import secrets
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import httpx
import pytest
from auth.auth import (
    SESSION_LIFETIME_US,
    AuthenticationError,
    DatabaseIdentityVerifier,
    Identity,
    hash_password,
    issue_session,
    revoke_sessions,
    token_digest,
    utc_now_us,
    verify_password,
)
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from table import AuthSession, User

NOW = 1_800_000_000_000_000
PASSWORD = "synthetic test password only"


@pytest.fixture(scope="module")
def password_hash():
    return hash_password(PASSWORD)


@pytest.fixture
def owners(migrated_engine, password_hash):
    ids = (uuid4(), uuid4())
    with Session(migrated_engine) as db:
        for index, user_id in enumerate(ids):
            db.add(
                User(
                    id=user_id,
                    email=f"owner{index}@example.invalid",
                    password_hash=password_hash,
                    created_at_us=NOW - 100,
                    email_verified_at_us=NOW - 50,
                    disabled=False,
                )
            )
        db.commit()
    return ids


def issued(engine, user_id, password=PASSWORD, now=NOW):
    with Session(engine) as db:
        return issue_session(db, user_id, password, now)


def verify(engine, token, now=NOW):
    with Session(engine) as db:
        return DatabaseIdentityVerifier().verify(db, token, now)


def send(app, path="/api/v1/me", token=None, method="GET", **kwargs):
    async def run():
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client,
        ):
            headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
            return await client.request(method, path, headers=headers, **kwargs)

    return asyncio.run(run())


@pytest.fixture
def auth_app(migrated_engine, test_settings):
    from app import create_app

    application = create_app(settings=test_settings)
    application.dependency_overrides[utc_now_us] = lambda: NOW
    return application


@pytest.mark.unit
def test_password_hashes_are_salted_and_preserve_unicode():
    password = "  বাংলা পাসওয়ার্ড পরীক্ষার জন্য  "
    first, second = hash_password(password), hash_password(password)
    assert first.startswith("$argon2id$") and first != second
    assert password not in first
    assert verify_password(password, first) == (True, None)
    assert verify_password(password.strip(), first) == (False, None)
    assert verify_password("different password", first) == (False, None)


@pytest.mark.parametrize("password", ["", "x" * 14, "x" * 129, None, 123])
def test_password_bounds(password):
    with pytest.raises(ValueError):
        hash_password(password)
    assert verify_password(password, "invalid hash") == (False, None)


@pytest.mark.parametrize("stored_hash", ["invalid hash", "$argon2id$broken"])
def test_corrupt_hash_fails_safely(stored_hash):
    assert verify_password(PASSWORD, stored_hash) == (False, None)


def test_old_argon2_parameters_are_upgraded():
    from pwdlib import PasswordHash
    from pwdlib.hashers.argon2 import Argon2Hasher

    old_hash = PasswordHash((Argon2Hasher(time_cost=1, memory_cost=8192),)).hash(PASSWORD)
    valid, replacement = verify_password(PASSWORD, old_hash)
    assert valid and replacement != old_hash
    assert verify_password(PASSWORD, replacement) == (True, None)


@pytest.mark.integration
def test_issue_persists_only_digest_and_multiple_devices(migrated_engine, owners):
    first = issued(migrated_engine, owners[0])
    second = issued(migrated_engine, owners[0])
    assert first.token != second.token
    assert first.expires_at_us == NOW + SESSION_LIFETIME_US
    assert first.token not in repr(first)
    assert verify(migrated_engine, first.token).user_id == owners[0]
    with Session(migrated_engine) as db:
        rows = db.scalars(select(AuthSession)).all()
        assert len(rows) == 2
        assert {row.token_digest for row in rows} == {
            token_digest(first.token),
            token_digest(second.token),
        }
    with migrated_engine.connect() as connection:
        dump = "\n".join(connection.connection.driver_connection.iterdump())
    assert first.token not in dump and second.token not in dump and PASSWORD not in dump


@pytest.mark.parametrize("condition", ["missing", "wrong_password", "unverified", "disabled"])
def test_ineligible_account_cannot_get_session(migrated_engine, owners, condition):
    user_id, password = owners[0], PASSWORD
    if condition == "missing":
        user_id = uuid4()
    elif condition == "wrong_password":
        password = "this password is wrong"
    else:
        with Session(migrated_engine) as db:
            user = db.get(User, user_id)
            if condition == "disabled":
                user.disabled = True
            else:
                user.email_verified_at_us = None
            db.commit()
    with pytest.raises(AuthenticationError):
        issued(migrated_engine, user_id, password)
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(AuthSession)) == 0


@pytest.mark.parametrize("offset", [-1, SESSION_LIFETIME_US, SESSION_LIFETIME_US + 1])
def test_session_time_boundaries(migrated_engine, owners, offset):
    credential = issued(migrated_engine, owners[0])
    assert verify(migrated_engine, credential.token, NOW + SESSION_LIFETIME_US - 1)
    with pytest.raises(AuthenticationError):
        verify(migrated_engine, credential.token, NOW + offset)


def test_disabled_user_immediately_loses_existing_session(migrated_engine, owners):
    credential = issued(migrated_engine, owners[0])
    with migrated_engine.begin() as connection:
        connection.execute(update(User).where(User.id == owners[0]).values(disabled=True))
    with pytest.raises(AuthenticationError):
        verify(migrated_engine, credential.token)


@pytest.mark.security
def test_device_and_global_logout_are_owner_scoped(auth_app, migrated_engine, owners):
    first = issued(migrated_engine, owners[0])
    second = issued(migrated_engine, owners[0])
    other = issued(migrated_engine, owners[1])
    response = send(auth_app, "/api/v1/auth/logout", first.token, "POST")
    assert response.status_code == 204 and response.content == b""
    assert send(auth_app, token=first.token).status_code == 401
    assert send(auth_app, token=second.token).status_code == 200
    assert send(auth_app, "/api/v1/auth/logout", first.token, "POST").status_code == 401
    third = issued(migrated_engine, owners[0])
    assert send(auth_app, "/api/v1/auth/logout-all", second.token, "POST").status_code == 204
    assert send(auth_app, token=third.token).status_code == 401
    assert send(auth_app, token=second.token).status_code == 401
    assert send(auth_app, token=other.token).json()["user_id"] == str(owners[1])


def test_forged_identity_cannot_revoke_another_owner(migrated_engine, owners):
    first = issued(migrated_engine, owners[0])
    identity = verify(migrated_engine, first.token)
    with Session(migrated_engine) as db, pytest.raises(AuthenticationError):
        revoke_sessions(db, Identity(owners[1], identity.session_id), NOW, all_devices=True)
    assert verify(migrated_engine, first.token) == identity


def test_concurrent_revocation_is_atomic(migrated_engine, owners):
    credential = issued(migrated_engine, owners[0])
    identity = verify(migrated_engine, credential.token)

    def revoke():
        with Session(migrated_engine) as db:
            try:
                revoke_sessions(db, identity, NOW, all_devices=True)
                return "revoked"
            except AuthenticationError:
                return "already_revoked"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: revoke(), range(2))) == ["already_revoked", "revoked"]
    with pytest.raises(AuthenticationError):
        verify(migrated_engine, credential.token)


@pytest.mark.contract
def test_me_discloses_only_current_identity(auth_app, migrated_engine, owners):
    credential = issued(migrated_engine, owners[0])
    response = send(auth_app, token=credential.token, params={"user_id": str(owners[1])})
    assert response.status_code == 200
    assert response.json() == {"user_id": str(owners[0]), "shop": None, "capabilities": []}
    assert response.headers["cache-control"] == "no-store"
    UUID(response.headers["x-request-id"])
    assert "password" not in response.text and "email" not in response.text


@pytest.mark.parametrize("token", [None, "bad", "x" * 44, "é" * 43, "x" * 43])
def test_invalid_tokens_have_safe_error(auth_app, token):
    # Non-ASCII headers cannot be encoded by HTTPX; exercise the verifier directly.
    if token and not token.isascii():
        with pytest.raises(AuthenticationError):
            token_digest(token)
        return
    response = send(auth_app, token=token)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    error = response.json()["error"]
    assert error == {
        "code": "AUTH_REQUIRED",
        "message_bn": "আবার লগইন করুন।",
        "request_id": response.headers["x-request-id"],
    }
    UUID(error["request_id"])


def test_dependency_failure_is_503_without_details(auth_app, migrated_engine):
    # Real SQLite failure: a missing table on disposable storage.
    with migrated_engine.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE auth_sessions RENAME TO unavailable_sessions")
    response = send(auth_app, token=secrets.token_urlsafe(32))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert "SELECT" not in response.text and "unavailable_sessions" not in response.text
    assert migrated_engine.pool.checkedout() == 0


class SyntheticVerifier:
    """Explicit test double, not imported by application code."""

    def __init__(self, token, identity):
        self.token, self.identity = token, identity

    def verify(self, db, token, now_us):
        if token != self.token:
            raise AuthenticationError()
        return self.identity


def test_explicit_synthetic_verifier_contract(test_settings, db_engine):
    from app import create_app

    token = secrets.token_urlsafe(32)
    identity = Identity(uuid4(), uuid4())
    application = create_app(
        settings=test_settings, identity_verifier=SyntheticVerifier(token, identity)
    )
    assert send(application, token=token).json()["user_id"] == str(identity.user_id)
    assert send(application, token="bad").status_code == 401


@pytest.mark.parametrize("environment", ["development", "production"])
def test_synthetic_identity_is_rejected_outside_tests(test_settings, db_engine, environment):
    from app import create_app

    settings = test_settings.model_copy(update={"app_environment": environment})
    with pytest.raises(RuntimeError, match="require test environment"):
        create_app(settings=settings, identity_verifier=SyntheticVerifier("x", None))
    application = create_app(settings=settings)
    application.dependency_overrides[utc_now_us] = lambda: NOW
    with pytest.raises(RuntimeError, match="require test environment"):
        send(application)


def test_constraints_and_migration_preserve_existing_data(migrated_engine, owners):
    from alembic import command
    from alembic.config import Config
    from config import BACKEND_DIR

    credential = issued(migrated_engine, owners[0])
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    with migrated_engine.begin() as connection:
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, "head")
        command.check(cfg)
        assert connection.scalar(text("PRAGMA foreign_keys")) == 1
    assert verify(migrated_engine, credential.token).user_id == owners[0]
    for user_id, created, expires, digest in [
        (uuid4(), NOW, NOW + 1, "a" * 64),
        (owners[0], NOW, NOW, "b" * 64),
        (owners[0], NOW, NOW + 1, "bad"),
        (owners[0], NOW, NOW + 1, token_digest(credential.token)),
    ]:
        with Session(migrated_engine) as db, pytest.raises(IntegrityError):
            db.add(
                AuthSession(
                    user_id=user_id,
                    created_at_us=created,
                    expires_at_us=expires,
                    token_digest=digest,
                )
            )
            db.commit()


def test_global_logout_cancels_inflight_issuance(migrated_engine, owners, monkeypatch):
    import auth.auth as auth_module

    existing = issued(migrated_engine, owners[0])
    identity = verify(migrated_engine, existing.token)
    original_verify = auth_module.verify_password

    def verify_during_logout(password, stored_hash):
        result = original_verify(password, stored_hash)
        with Session(migrated_engine) as db:
            revoke_sessions(db, identity, NOW, all_devices=True)
        return result

    monkeypatch.setattr(auth_module, "verify_password", verify_during_logout)
    with pytest.raises(AuthenticationError):
        issued(migrated_engine, owners[0])
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(AuthSession)) == 1
        assert db.get(User, owners[0]).auth_generation == 1


def test_issue_failure_rolls_back_password_rehash_and_session(migrated_engine, owners, monkeypatch):
    from pwdlib import PasswordHash
    from pwdlib.hashers.argon2 import Argon2Hasher

    old_hash = PasswordHash((Argon2Hasher(time_cost=1, memory_cost=8192),)).hash(PASSWORD)
    with migrated_engine.begin() as connection:
        connection.execute(update(User).where(User.id == owners[0]).values(password_hash=old_hash))
    with Session(migrated_engine) as db:

        def fail_commit():
            db.flush()
            raise RuntimeError("synthetic commit failure")

        monkeypatch.setattr(db, "commit", fail_commit)
        with pytest.raises(RuntimeError, match="synthetic commit failure"):
            issue_session(db, owners[0], PASSWORD, NOW)
    with Session(migrated_engine) as db:
        assert db.get(User, owners[0]).password_hash == old_hash
        assert db.scalar(select(func.count()).select_from(AuthSession)) == 0


def test_issuance_updates_old_hash_atomically(migrated_engine, owners):
    from pwdlib import PasswordHash
    from pwdlib.hashers.argon2 import Argon2Hasher

    old_hash = PasswordHash((Argon2Hasher(time_cost=1, memory_cost=8192),)).hash(PASSWORD)
    with migrated_engine.begin() as connection:
        connection.execute(update(User).where(User.id == owners[0]).values(password_hash=old_hash))
    credential = issued(migrated_engine, owners[0])
    with Session(migrated_engine) as db:
        assert db.get(User, owners[0]).password_hash != old_hash
    assert verify(migrated_engine, credential.token)


def test_logout_rejects_body_supplied_owner(auth_app, migrated_engine, owners):
    credential = issued(migrated_engine, owners[0])
    response = send(
        auth_app,
        "/api/v1/auth/logout-all",
        credential.token,
        "POST",
        json={"user_id": str(owners[1]), "password": PASSWORD},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_INPUT"
    assert PASSWORD not in response.text and str(owners[1]) not in response.text
    assert verify(migrated_engine, credential.token)


def test_unexpected_error_does_not_leak_secret(auth_app, caplog):
    class BrokenVerifier:
        def verify(self, db, token, now_us):
            raise RuntimeError("private diagnostic " + PASSWORD)

    auth_app.state.identity_verifier = BrokenVerifier()
    response = send(auth_app, token=secrets.token_urlsafe(32))
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    assert PASSWORD not in response.text and PASSWORD not in caplog.text
    assert response.headers["x-request-id"] in caplog.text


def test_auth_openapi_is_protected_and_public_issuer_absent(auth_app):
    paths = auth_app.openapi()["paths"]
    for path, method in [
        ("/api/v1/me", "get"),
        ("/api/v1/auth/logout", "post"),
        ("/api/v1/auth/logout-all", "post"),
    ]:
        assert paths[path][method]["security"] == [{"HTTPBearer": []}]
        for status in ("401", "422", "500", "503"):
            assert paths[path][method]["responses"][status]["content"]["application/json"][
                "schema"
            ]["$ref"].endswith("/ErrorEnvelope")
    for path in (
        "/api/v1/auth/login",
        "/api/v1/auth/signup",
        "/api/v1/auth/refresh",
        "/api/v1/shops",
    ):
        assert send(auth_app, path, method="POST").status_code == 404


def test_migration_roundtrip_on_disposable_storage(db_engine):
    from alembic import command
    from alembic.config import Config
    from config import BACKEND_DIR
    from sqlalchemy import inspect

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    with db_engine.begin() as connection:
        # A pre-existing sentinel table must survive upgrade and downgrade.
        connection.exec_driver_sql("CREATE TABLE preserved_probe (value INTEGER)")
        connection.exec_driver_sql("INSERT INTO preserved_probe VALUES (7)")
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "base")
        assert set(inspect(connection).get_table_names()) == {"alembic_version", "preserved_probe"}
        command.upgrade(cfg, "head")
        assert connection.scalar(text("SELECT value FROM preserved_probe")) == 7
