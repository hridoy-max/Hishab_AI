"""Store independently managed in-app stock alert episodes."""

import sqlalchemy as sa
from alembic import op

revision = "0020_stock_alert_episodes"
down_revision = "0019_product_reorder_settings"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "stock_alert_episodes",
        sa.Column("shop_id", sa.Uuid(), primary_key=True),
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(18), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("has_current_evidence", sa.Boolean(create_constraint=True), nullable=False),
        sa.Column("opened_at_us", sa.BigInteger(), nullable=False),
        sa.Column("last_checked_at_us", sa.BigInteger(), nullable=False),
        sa.Column("resolved_at_us", sa.BigInteger(), nullable=True),
        sa.Column("read_at_us", sa.BigInteger(), nullable=True),
        sa.Column("dismissed_at_us", sa.BigInteger(), nullable=True),
        sa.Column("snoozed_until_us", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(["shop_id", "product_id"], ["products.shop_id", "products.id"]),
        sa.CheckConstraint(
            "kind IN ('stockout', 'projected_shortage') AND version >= 1 "
            "AND last_checked_at_us >= opened_at_us",
            name="ck_stock_alert_episode_state",
        ),
    )
    op.create_index(
        "uq_active_stock_alert_product_kind",
        "stock_alert_episodes",
        ["shop_id", "product_id", "kind"],
        unique=True,
        sqlite_where=sa.text("resolved_at_us IS NULL"),
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM stock_alert_episodes)")):
        raise RuntimeError("Downgrade would discard stock alert history")
    op.drop_table("stock_alert_episodes")
