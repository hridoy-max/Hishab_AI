"""Preserve reorder settings as product-scoped revisions."""

import sqlalchemy as sa
from alembic import op

revision = "0019_product_reorder_settings"
down_revision = "0018_shop_day_coverage"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "product_reorder_revisions",
        sa.Column("shop_id", sa.Uuid(), primary_key=True),
        sa.Column("product_id", sa.Uuid(), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("unit_version", sa.Integer(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("lead_time_days", sa.Integer(), nullable=False),
        sa.Column("target_cover_days", sa.Integer(), nullable=False),
        sa.Column("review_interval_days", sa.Integer(), nullable=False),
        sa.Column("safety_stock_milli", sa.BigInteger(), nullable=False),
        sa.Column("minimum_order_milli", sa.BigInteger(), nullable=False),
        sa.Column("pack_milli", sa.BigInteger(), nullable=False),
        sa.Column("updated_at_us", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["shop_id", "product_id", "unit_version"],
            [
                "product_unit_versions.shop_id",
                "product_unit_versions.product_id",
                "product_unit_versions.version",
            ],
        ),
        sa.CheckConstraint(
            "version >= 1 AND lead_time_days BETWEEN 0 AND 366 AND target_cover_days BETWEEN 0 AND 366 "
            "AND review_interval_days BETWEEN 0 AND 366",
            name="ck_reorder_revision_days",
        ),
        sa.CheckConstraint(
            "typeof(safety_stock_milli) = 'integer' AND safety_stock_milli >= 0 "
            "AND typeof(minimum_order_milli) = 'integer' AND minimum_order_milli >= 0 "
            "AND typeof(pack_milli) = 'integer' AND pack_milli > 0",
            name="ck_reorder_revision_quantities",
        ),
    )
    for operation in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER product_reorder_no_{operation.lower()} BEFORE {operation} "
            "ON product_reorder_revisions BEGIN SELECT RAISE(ABORT, 'immutable reorder settings'); END"
        )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM product_reorder_revisions)")):
        raise RuntimeError("Downgrade would discard reorder setting history")
    op.drop_table("product_reorder_revisions")
