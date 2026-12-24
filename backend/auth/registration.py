"""Signup, verification and throttled public login; no shop or financial writes."""

import hashlib
import math
import secrets
from collections.abc import Callable

from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session
from table import AuthRateLimit, AuthSession, PendingSignup, User

from auth.auth import (
    AuthenticationError,
    IssuedSession,
    dummy_password_hash,
    hash_new_password,
    issue_session,
    token_digest,
    verify_password,
)

VERIFICATION_LIFETIME_US = 15 * 60 * 1_000_000
RATE_WINDOW_US = 15 * 60 * 1_000_000
# Counts include successes. All processes share the same SQLite counters.
LIMITS = {
    "signup": (3, 20, 100),
    "verify": (10, 50, 300),
    "login": (10, 50, 300),
    "forgot": (3, 20, 100),
    "reset": (10, 50, 300),
    "refresh": (30, 120, 1200),
}


class RateLimitError(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__("Authentication rate limit")


class VerificationError(Exception):
    pass


class CredentialsError(AuthenticationError):
    pass


def consume_rate_limit(db: Session, action: str, email: str, peer: str, now_us: int) -> None:
    """Reserve attempts before password work; failed requests still consume quota."""
    if db.in_transaction():
        raise RuntimeError("Rate limiting requires a clean session")
    limits = LIMITS[action]
    subjects = ("email:" + email, "peer:" + peer, "global")
    try:
        db.execute(text("BEGIN IMMEDIATE"))
        db.execute(delete(AuthRateLimit).where(AuthRateLimit.expires_at_us <= now_us))
        rows = []
        for subject, limit in zip(subjects, limits, strict=True):
            key = hashlib.sha256(f"{action}:{subject}".encode()).hexdigest()
            row = db.get(AuthRateLimit, key)
            if row is not None and row.attempts >= limit:
                raise RateLimitError(max(1, math.ceil((row.expires_at_us - now_us) / 1_000_000)))
            if row is None:
                row = AuthRateLimit(
                    key_digest=key,
                    window_start_us=now_us,
                    expires_at_us=now_us + RATE_WINDOW_US,
                    attempts=0,
                )
            rows.append(row)
        for row in rows:
            row.attempts += 1
            db.add(row)
        db.commit()
    except Exception:
        db.rollback()
        raise


def signup(
    db: Session,
    email: str,
    password: str,
    now_us: int,
    deliver: Callable[[str, str], None],
) -> None:
    # Compute a hash even for duplicates; no account-existence-specific response.
    password_hash = hash_new_password(password)
    token = secrets.token_urlsafe(32)
    digest = token_digest(token)
    try:
        db.execute(text("BEGIN IMMEDIATE"))
        db.execute(
            delete(PendingSignup).where(
                PendingSignup.expires_at_us + 24 * 60 * 60 * 1_000_000 <= now_us
            )
        )
        user = db.scalar(select(User).where(User.email == email))
        if user is not None and (user.disabled or user.email_verified_at_us is not None):
            db.commit()
            return
        pending = db.get(PendingSignup, email)
        if pending is None:
            pending = PendingSignup(email=email)
        # Repeating signup replaces only the pending request, never a verified account.
        pending.password_hash = password_hash
        pending.token_digest = digest
        pending.created_at_us = now_us
        pending.expires_at_us = now_us + VERIFICATION_LIFETIME_US
        db.add(pending)
        db.commit()
    except Exception:
        db.rollback()
        raise
    # Delivery must not hold a SQLite writer lock. A failed delivery can be retried
    # by submitting signup again; that invalidates the earlier verification token.
    deliver(email, token)


def verify_email(db: Session, token: str, now_us: int) -> None:
    try:
        digest = token_digest(token)
    except AuthenticationError:
        raise VerificationError() from None
    try:
        db.execute(text("BEGIN IMMEDIATE"))
        pending = db.scalar(select(PendingSignup).where(PendingSignup.token_digest == digest))
        if pending is None or not pending.created_at_us <= now_us < pending.expires_at_us:
            raise VerificationError()
        user = db.scalar(select(User).where(User.email == pending.email))
        if user is not None and (user.disabled or user.email_verified_at_us is not None):
            raise VerificationError()
        if user is None:
            user = User(email=pending.email, created_at_us=now_us, disabled=False)
        else:
            db.execute(
                update(AuthSession)
                .where(AuthSession.user_id == user.id, AuthSession.revoked_at_us.is_(None))
                .values(revoked_at_us=now_us)
            )
            user.auth_generation += 1
        user.password_hash = pending.password_hash
        user.email_verified_at_us = now_us
        db.add(user)
        db.delete(pending)
        db.commit()
    except Exception:
        db.rollback()
        raise


def resend_verification(
    db: Session, email: str, now_us: int, deliver: Callable[[str, str], None]
) -> None:
    token = secrets.token_urlsafe(32)
    try:
        db.execute(text("BEGIN IMMEDIATE"))
        pending = db.get(PendingSignup, email)
        user = db.scalar(select(User).where(User.email == email))
        if (
            pending is None
            or pending.created_at_us > now_us
            or pending.expires_at_us + 24 * 60 * 60 * 1_000_000 <= now_us
            or (user is not None and (user.disabled or user.email_verified_at_us is not None))
        ):
            db.commit()
            return
        pending.token_digest = token_digest(token)
        pending.created_at_us = now_us
        pending.expires_at_us = now_us + VERIFICATION_LIFETIME_US
        db.commit()
    except Exception:
        db.rollback()
        raise
    deliver(email, token)


def login(db: Session, email: str, password: str, now_us: int) -> IssuedSession:
    user_id = db.scalar(select(User.id).where(User.email == email))
    db.rollback()
    if user_id is None:
        verify_password(password, dummy_password_hash())
        raise CredentialsError()
    # Reuse the one password/session implementation, including revocation race checks.
    try:
        return issue_session(db, user_id, password, now_us)
    except AuthenticationError:
        raise CredentialsError() from None
