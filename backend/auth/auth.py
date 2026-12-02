"""Password and opaque session security, shared by every protected route.

Session issuance is internal until verified signup, login throttling and
recovery are implemented. No token issuer or test-account route is exposed.
"""

import hashlib
import re
import secrets
import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Annotated, Protocol
from uuid import UUID

from database import get_db
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from pwdlib.exceptions import HashVerificationError, UnknownHashError
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session
from table import AuthSession, User

SESSION_LIFETIME_US = 30 * 60 * 1_000_000
password_hasher = PasswordHash.recommended()
bearer = HTTPBearer(auto_error=False)


class AuthenticationError(Exception):
    """A safe failure with no user, token or password details."""


@dataclass(frozen=True)
class Identity:
    user_id: UUID
    session_id: UUID


@dataclass(frozen=True)
class IssuedSession:
    token: str = field(repr=False)
    expires_at_us: int


def utc_now_us() -> int:
    return time.time_ns() // 1_000


def hash_password(password: str) -> str:
    # Never trim, truncate or normalize a password. Unicode and spaces are valid.
    if not isinstance(password, str) or not 15 <= len(password) <= 128:
        raise ValueError("Password must contain 15 to 128 characters")
    return password_hasher.hash(password)


def verify_password(password: str, stored_hash: str) -> tuple[bool, str | None]:
    if not isinstance(password, str) or not 15 <= len(password) <= 128:
        return False, None
    try:
        return password_hasher.verify_and_update(password, stored_hash)
    except (UnknownHashError, HashVerificationError):
        # Library exceptions can contain the hash; never propagate them.
        return False, None


@lru_cache(maxsize=1)
def dummy_password_hash() -> str:
    return hash_password(secrets.token_urlsafe(32))


def token_digest(token: str) -> str:
    if not isinstance(token, str) or re.fullmatch(r"[A-Za-z0-9_-]{43}", token) is None:
        raise AuthenticationError()
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def user_can_authenticate(user: User | None, now_us: int) -> bool:
    return (
        user is not None
        and not user.disabled
        and user.email_verified_at_us is not None
        and user.created_at_us <= user.email_verified_at_us <= now_us
    )


def issue_session(db: Session, user_id: UUID, password: str, now_us: int) -> IssuedSession:
    """Own the transaction; require an already verified account and its password.

    This never verifies email. Future login must throttle before calling it.
    Call with a dedicated, clean database session.
    """
    if db.in_transaction():
        raise RuntimeError("Session issuance requires a fresh database session")
    user = db.get(User, user_id)
    stored_hash = user.password_hash if user is not None else dummy_password_hash()
    eligible = user_can_authenticate(user, now_us)
    generation = user.auth_generation if user is not None else None
    db.rollback()
    # Argon2 runs outside the write lock.
    valid, replacement = verify_password(password, stored_hash)
    if not valid or not eligible:
        raise AuthenticationError()
    try:
        db.execute(text("BEGIN IMMEDIATE"))
        user = db.get(User, user_id, populate_existing=True)
        if (
            not user_can_authenticate(user, now_us)
            or user.password_hash != stored_hash
            or user.auth_generation != generation
        ):
            raise AuthenticationError()
        if replacement is not None:
            user.password_hash = replacement
        token = secrets.token_urlsafe(32)
        expires = now_us + SESSION_LIFETIME_US
        db.add(
            AuthSession(
                user_id=user_id,
                token_digest=token_digest(token),
                created_at_us=now_us,
                expires_at_us=expires,
            )
        )
        db.commit()
        return IssuedSession(token, expires)
    except Exception:
        db.rollback()
        raise


class IdentityVerifier(Protocol):
    def verify(self, db: Session, token: str, now_us: int) -> Identity: ...


class DatabaseIdentityVerifier:
    def verify(self, db: Session, token: str, now_us: int) -> Identity:
        result = db.execute(
            select(AuthSession, User)
            .join(User, User.id == AuthSession.user_id)
            .where(AuthSession.token_digest == token_digest(token))
            .execution_options(populate_existing=True)
        ).one_or_none()
        if result is None:
            raise AuthenticationError()
        auth_session, user = result
        if (
            not user_can_authenticate(user, now_us)
            or auth_session.revoked_at_us is not None
            or not auth_session.created_at_us <= now_us < auth_session.expires_at_us
        ):
            raise AuthenticationError()
        return Identity(user.id, auth_session.id)


def ensure_real_verifier(request_app, environment: str) -> None:
    if environment != "test" and (
        type(request_app.state.identity_verifier) is not DatabaseIdentityVerifier
        or request_app.dependency_overrides
    ):
        raise RuntimeError("Synthetic identity and dependency overrides require test environment")


def current_identity(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(get_db)],
    now_us: Annotated[int, Depends(utc_now_us)],
) -> Identity:
    ensure_real_verifier(request.app, request.app.state.environment)
    if credentials is None:
        raise AuthenticationError()
    return request.app.state.identity_verifier.verify(db, credentials.credentials, now_us)


def revoke_sessions(db: Session, identity: Identity, now_us: int, *, all_devices: bool) -> None:
    # End the auth read transaction, reserve the writer and recheck real state.
    db.rollback()
    try:
        db.execute(text("BEGIN IMMEDIATE"))
        auth_session = db.get(AuthSession, identity.session_id, populate_existing=True)
        user = db.get(User, identity.user_id, populate_existing=True)
        if (
            auth_session is None
            or auth_session.user_id != identity.user_id
            or auth_session.revoked_at_us is not None
            or not auth_session.created_at_us <= now_us < auth_session.expires_at_us
            or not user_can_authenticate(user, now_us)
        ):
            raise AuthenticationError()
        query = update(AuthSession).where(
            AuthSession.user_id == identity.user_id,
            AuthSession.revoked_at_us.is_(None),
        )
        if not all_devices:
            query = query.where(AuthSession.id == identity.session_id)
        else:
            # Cancel issuance already in progress when global logout commits.
            user.auth_generation += 1
        db.execute(query.values(revoked_at_us=now_us))
        db.commit()
    except Exception:
        db.rollback()
        raise
