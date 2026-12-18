from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from config import BACKEND_DIR
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session
from table import AuthSession, User


def upgrade(engine, revision):
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, revision)


def old_user(engine, email):
    upgrade(engine, "0001_identity")
    user_id = uuid4()
    with Session(engine) as db:
        db.add(
            User(
                id=user_id,
                email=email,
                password_hash="synthetic-migration-sentinel",
                created_at_us=10,
                email_verified_at_us=20,
                disabled=False,
                auth_generation=3,
            )
        )
        db.commit()
    return user_id


def test_signup_migration_preserves_existing_identity(db_engine):
    user_id = old_user(db_engine, "existing@example.com")
    upgrade(db_engine, "0002_signup")
    with Session(db_engine) as db:
        user = db.get(User, user_id)
        assert user.email == "existing@example.com"
        assert user.auth_generation == 3 and user.email_verified_at_us == 20
        assert user.password_hash == "synthetic-migration-sentinel"
    assert {"pending_signups", "auth_rate_limits"} <= set(inspect(db_engine).get_table_names())
    with db_engine.connect() as connection:
        assert connection.scalar(text("PRAGMA foreign_keys")) == 1
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0002_signup"


def test_recovery_migration_preserves_existing_access_only_session(db_engine):
    from auth.auth import DatabaseIdentityVerifier, token_digest

    user_id = old_user(db_engine, "existing@example.com")
    upgrade(db_engine, "0002_signup")
    token = "x" * 43
    with Session(db_engine) as db:
        db.add(
            AuthSession(
                user_id=user_id,
                token_digest=token_digest(token),
                created_at_us=25,
                expires_at_us=50,
            )
        )
        db.commit()
    upgrade(db_engine, "head")
    with Session(db_engine) as db:
        assert DatabaseIdentityVerifier().verify(db, token, 30).user_id == user_id
        assert db.scalar(text("SELECT count(*) FROM refresh_tokens")) == 0


@pytest.mark.parametrize("email", ["Existing@Example.com", "not-an-email"])
def test_legacy_email_reconciliation_is_required_without_rewriting_data(db_engine, email):
    user_id = old_user(db_engine, email)
    with pytest.raises(RuntimeError, match="need reconciliation"):
        upgrade(db_engine, "head")
    with Session(db_engine) as db:
        assert db.get(User, user_id).email == email
    assert "pending_signups" not in inspect(db_engine).get_table_names()
