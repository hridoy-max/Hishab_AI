"""Add password reset and rotating refresh credentials."""

import sqlalchemy as sa
from alembic import op

revision = "0003_recovery_refresh"
down_revision = "0002_signup"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "password_resets",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("token_digest", sa.String(64), nullable=False, unique=True),
        sa.Column("created_at_us", sa.BigInteger(), nullable=False),
        sa.Column("expires_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("length(token_digest) = 64", name="ck_reset_digest"),
        sa.CheckConstraint(
            "created_at_us >= 0 AND expires_at_us > created_at_us", name="ck_reset_time"
        ),
    )
    op.create_index("ix_password_resets_expires_at_us", "password_resets", ["expires_at_us"])
    op.create_table(
        "refresh_tokens",
        sa.Column("token_digest", sa.String(64), primary_key=True),
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("auth_sessions.id"), nullable=False),
        sa.Column("expires_at_us", sa.BigInteger(), nullable=False),
        sa.Column("consumed", sa.Boolean(create_constraint=True), nullable=False),
        sa.CheckConstraint("length(token_digest) = 64", name="ck_refresh_digest"),
        sa.CheckConstraint("expires_at_us > 0", name="ck_refresh_expiry"),
    )
    op.create_index("ix_refresh_tokens_session_id", "refresh_tokens", ["session_id"])
    op.create_index("ix_refresh_tokens_expires_at_us", "refresh_tokens", ["expires_at_us"])


def downgrade():
    op.drop_table("refresh_tokens")
    op.drop_table("password_resets")
