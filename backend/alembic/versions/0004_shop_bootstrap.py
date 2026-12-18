"""Add shops and owner-scoped bootstrap receipts."""

import sqlalchemy as sa
from alembic import op

revision = "0004_shop_bootstrap"
down_revision = "0003_recovery_refresh"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "shops",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id"), unique=True, nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.CheckConstraint("length(name) BETWEEN 1 AND 100", name="ck_shop_name"),
    )
    op.create_table(
        "shop_bootstrap_receipts",
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("shops.owner_id"), primary_key=True),
        sa.Column("idempotency_key", sa.Uuid(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("response_body", sa.JSON(), nullable=False),
        sa.CheckConstraint("length(fingerprint) = 64", name="ck_shop_bootstrap_fingerprint"),
        sa.CheckConstraint("status_code = 201", name="ck_shop_bootstrap_status"),
    )


def downgrade():
    op.drop_table("shop_bootstrap_receipts")
    op.drop_table("shops")
