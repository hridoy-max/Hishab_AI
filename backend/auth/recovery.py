"""One-time password recovery for verified identities."""

import secrets
from collections.abc import Callable

from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session
from table import AuthSession, PasswordReset, User

from auth.auth import (
    AuthenticationError,
    hash_new_password,
    sql_revocation_time,
    token_digest,
    user_can_authenticate,
)

RESET_LIFETIME_MINUTES = 15
RESET_LIFETIME_US = RESET_LIFETIME_MINUTES * 60 * 1_000_000


class ResetError(Exception):
    pass


def request_reset(
    db: Session, email: str, now_us: int, deliver: Callable[[str, str], None]
) -> None:
    token = secrets.token_urlsafe(32)
    try:
        db.execute(text("BEGIN IMMEDIATE"))
        db.execute(delete(PasswordReset).where(PasswordReset.expires_at_us <= now_us))
        user = db.scalar(select(User).where(User.email == email))
        if not user_can_authenticate(user, now_us):
            db.commit()
            return
        pending = db.get(PasswordReset, user.id) or PasswordReset(user_id=user.id)
        pending.token_digest = token_digest(token)
        pending.created_at_us = now_us
        pending.expires_at_us = now_us + RESET_LIFETIME_US
        db.add(pending)
        db.commit()
    except Exception:
        db.rollback()
        raise
    deliver(email, token)


def reset_password(db: Session, token: str, password: str, now_us: int) -> None:
    try:
        digest = token_digest(token)
    except AuthenticationError:
        raise ResetError() from None

    # Avoid password hashing for unknown tokens and keep it outside the writer lock.
    def eligible_reset():
        pending = db.scalar(select(PasswordReset).where(PasswordReset.token_digest == digest))
        if pending is None or not pending.created_at_us <= now_us < pending.expires_at_us:
            raise ResetError()
        return pending

    try:
        eligible_reset()
        db.rollback()
        password_hash = hash_new_password(password)
        db.execute(text("BEGIN IMMEDIATE"))
        pending = eligible_reset()
        user = db.get(User, pending.user_id)
        if not user_can_authenticate(user, now_us):
            raise ResetError()
        user.password_hash = password_hash
        user.auth_generation += 1
        db.execute(
            update(AuthSession)
            .where(AuthSession.user_id == user.id, AuthSession.revoked_at_us.is_(None))
            .values(revoked_at_us=sql_revocation_time(now_us))
        )
        db.delete(pending)
        db.commit()
    except Exception:
        db.rollback()
        raise
