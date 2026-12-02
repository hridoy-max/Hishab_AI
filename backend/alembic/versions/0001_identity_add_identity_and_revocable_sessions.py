"""add identity and revocable sessions

Revision ID: 0001_identity
Revises:
Create Date: 2026-12-02 10:58:53.577068
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_identity"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Reviewed initial schema: no existing tables or merchant data are replaced.
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("created_at_us", sa.BigInteger(), nullable=False),
        sa.Column("email_verified_at_us", sa.BigInteger(), nullable=True),
        sa.Column("disabled", sa.Boolean(create_constraint=True), nullable=False),
        sa.Column("auth_generation", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("auth_generation >= 0", name="ck_users_auth_generation"),
        sa.CheckConstraint("created_at_us >= 0", name="ck_users_created"),
        sa.CheckConstraint(
            "email_verified_at_us IS NULL OR email_verified_at_us >= created_at_us",
            name="ck_users_verified_time",
        ),
        sa.CheckConstraint("length(password_hash) > 0", name="ck_users_password_hash"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_digest", sa.String(length=64), nullable=False),
        sa.Column("created_at_us", sa.BigInteger(), nullable=False),
        sa.Column("expires_at_us", sa.BigInteger(), nullable=False),
        sa.Column("revoked_at_us", sa.BigInteger(), nullable=True),
        sa.CheckConstraint("created_at_us >= 0", name="ck_auth_sessions_created"),
        sa.CheckConstraint("expires_at_us > created_at_us", name="ck_auth_sessions_expiry"),
        sa.CheckConstraint("length(token_digest) = 64", name="ck_auth_sessions_digest"),
        sa.CheckConstraint(
            "revoked_at_us IS NULL OR revoked_at_us >= created_at_us",
            name="ck_auth_sessions_revoked_time",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_digest"),
    )
    with op.batch_alter_table("auth_sessions", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_auth_sessions_user_id"), ["user_id"], unique=False)


def downgrade() -> None:
    # Destructive reversal: only with explicit approval on a real installation.
    with op.batch_alter_table("auth_sessions", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_auth_sessions_user_id"))

    op.drop_table("auth_sessions")
    op.drop_table("users")
