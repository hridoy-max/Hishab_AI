"""add verified signup and auth throttling

Revision ID: 0002_signup
Revises: 0001_identity
Create Date: 2026-12-02 14:41:31.246166
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from email_validator import EmailNotValidError, validate_email

revision: str = "0002_signup"
down_revision: str | Sequence[str] | None = "0001_identity"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Do not silently rename existing identities or merge accounts. Reconcile
    # noncanonical legacy data explicitly before exposing case-insensitive login.
    for email in op.get_bind().execute(sa.text("SELECT email FROM users")).scalars():
        try:
            canonical = validate_email(
                email, check_deliverability=False, allow_smtputf8=False
            ).ascii_email.lower()
        except EmailNotValidError:
            raise RuntimeError(
                "Existing identity emails need reconciliation before signup migration"
            ) from None
        if canonical != email:
            raise RuntimeError(
                "Existing identity emails need reconciliation before signup migration"
            )
    op.create_table(
        "auth_rate_limits",
        sa.Column("key_digest", sa.String(length=64), nullable=False),
        sa.Column("window_start_us", sa.BigInteger(), nullable=False),
        sa.Column("expires_at_us", sa.BigInteger(), nullable=False),
        sa.Column("attempts", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("attempts > 0", name="ck_auth_rate_attempts"),
        sa.CheckConstraint("expires_at_us > window_start_us", name="ck_auth_rate_expiry"),
        sa.CheckConstraint("length(key_digest) = 64", name="ck_auth_rate_key"),
        sa.CheckConstraint("window_start_us >= 0", name="ck_auth_rate_start"),
        sa.PrimaryKeyConstraint("key_digest"),
    )
    with op.batch_alter_table("auth_rate_limits", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_auth_rate_limits_expires_at_us"), ["expires_at_us"], unique=False
        )

    op.create_table(
        "pending_signups",
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("token_digest", sa.String(length=64), nullable=False),
        sa.Column("created_at_us", sa.BigInteger(), nullable=False),
        sa.Column("expires_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("created_at_us >= 0", name="ck_pending_created"),
        sa.CheckConstraint("expires_at_us > created_at_us", name="ck_pending_expiry"),
        sa.CheckConstraint("length(password_hash) > 0", name="ck_pending_password_hash"),
        sa.CheckConstraint("length(token_digest) = 64", name="ck_pending_token_digest"),
        sa.PrimaryKeyConstraint("email"),
        sa.UniqueConstraint("token_digest"),
    )


def downgrade() -> None:
    # Destructive on real data: requires explicit approval and a recovery plan.
    op.drop_table("pending_signups")
    with op.batch_alter_table("auth_rate_limits", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_auth_rate_limits_expires_at_us"))

    op.drop_table("auth_rate_limits")
