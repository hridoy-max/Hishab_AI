"""Record shop-owner privacy requests for later review."""

import sqlalchemy as sa
from alembic import op

revision = "0022_privacy_requests"
down_revision = "0021_account_exports"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "privacy_requests",
        sa.Column("shop_id", sa.Uuid(), sa.ForeignKey("shops.id"), primary_key=True),
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("requested_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("request_type", sa.String(10), nullable=False),
        sa.Column("details", sa.String(500), nullable=True),
        sa.Column("submitted_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "request_type IN ('access', 'correction', 'erasure') AND submitted_at_us >= 0 "
            "AND (details IS NULL OR length(details) BETWEEN 1 AND 500)",
            name="ck_privacy_request_intake",
        ),
    )
    for operation in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER privacy_request_no_{operation.lower()} BEFORE {operation} "
            "ON privacy_requests BEGIN SELECT RAISE(ABORT, 'immutable privacy request'); END"
        )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM privacy_requests)")):
        raise RuntimeError("Downgrade would discard privacy request history")
    op.drop_table("privacy_requests")
