"""Queue private shop exports and record download authorization."""

import sqlalchemy as sa
from alembic import op

revision = "0021_account_exports"
down_revision = "0020_stock_alert_episodes"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "account_exports",
        sa.Column("shop_id", sa.Uuid(), sa.ForeignKey("shops.id"), primary_key=True),
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("requested_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(7), nullable=False),
        sa.Column("requested_at_us", sa.BigInteger(), nullable=False),
        sa.Column("available_at_us", sa.BigInteger(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("lease_token", sa.Uuid(), nullable=True),
        sa.Column("lease_until_us", sa.BigInteger(), nullable=True),
        sa.Column("artifact_token", sa.Uuid(), nullable=True),
        sa.Column("completed_at_us", sa.BigInteger(), nullable=True),
        sa.Column("expires_at_us", sa.BigInteger(), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("error_code", sa.String(40), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'ready', 'failed', 'expired') "
            "AND attempts BETWEEN 0 AND 3",
            name="ck_account_export_status",
        ),
    )
    op.create_index(
        "ix_account_export_queue",
        "account_exports",
        ["status", "available_at_us", "lease_until_us"],
    )
    op.create_table(
        "account_export_downloads",
        sa.Column("shop_id", sa.Uuid(), primary_key=True),
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("export_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("authorized_at_us", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["shop_id", "export_id"], ["account_exports.shop_id", "account_exports.id"]
        ),
    )
    for operation in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER export_download_no_{operation.lower()} BEFORE {operation} "
            "ON account_export_downloads BEGIN SELECT RAISE(ABORT, 'immutable export audit'); END"
        )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM account_exports)")):
        raise RuntimeError("Downgrade would discard export history")
    op.drop_table("account_export_downloads")
    op.drop_table("account_exports")
