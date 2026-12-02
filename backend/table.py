"""Identity storage; accounting and shop models belong to later approved parts."""

from uuid import UUID, uuid4

from database import Base
from sqlalchemy import BigInteger, Boolean, CheckConstraint, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("created_at_us >= 0", name="ck_users_created"),
        CheckConstraint("length(password_hash) > 0", name="ck_users_password_hash"),
        CheckConstraint("auth_generation >= 0", name="ck_users_auth_generation"),
        CheckConstraint(
            "email_verified_at_us IS NULL OR email_verified_at_us >= created_at_us",
            name="ck_users_verified_time",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    created_at_us: Mapped[int] = mapped_column(BigInteger)
    email_verified_at_us: Mapped[int | None] = mapped_column(BigInteger)
    disabled: Mapped[bool] = mapped_column(Boolean(create_constraint=True), default=False)
    auth_generation: Mapped[int] = mapped_column(BigInteger, default=0)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (
        CheckConstraint("length(token_digest) = 64", name="ck_auth_sessions_digest"),
        CheckConstraint("created_at_us >= 0", name="ck_auth_sessions_created"),
        CheckConstraint("expires_at_us > created_at_us", name="ck_auth_sessions_expiry"),
        CheckConstraint(
            "revoked_at_us IS NULL OR revoked_at_us >= created_at_us",
            name="ck_auth_sessions_revoked_time",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    created_at_us: Mapped[int] = mapped_column(BigInteger)
    expires_at_us: Mapped[int] = mapped_column(BigInteger)
    revoked_at_us: Mapped[int | None] = mapped_column(BigInteger)
