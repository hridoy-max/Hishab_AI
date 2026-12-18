"""Persist append-only owner attestations of shop day coverage."""

import sqlalchemy as sa
from alembic import op

revision = "0018_shop_day_coverage"
down_revision = "0017_opening_import_batches"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "shop_day_coverage_revisions",
        sa.Column("shop_id", sa.Uuid(), sa.ForeignKey("shops.id"), primary_key=True),
        sa.Column("business_date", sa.Date(), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("open_status", sa.String(7), nullable=False),
        sa.Column("recording_status", sa.String(14), nullable=False),
        sa.Column("confirmed_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("version >= 1", name="ck_shop_day_coverage_version"),
        sa.CheckConstraint(
            "(open_status = 'open' AND recording_status IN ('complete', 'incomplete', 'unknown')) "
            "OR (open_status = 'closed' AND recording_status = 'not_applicable') "
            "OR (open_status = 'unknown' AND recording_status = 'unknown')",
            name="ck_shop_day_coverage_states",
        ),
    )
    for operation in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER shop_coverage_no_{operation.lower()} BEFORE {operation} "
            "ON shop_day_coverage_revisions BEGIN SELECT RAISE(ABORT, 'immutable shop coverage'); END"
        )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM shop_day_coverage_revisions)")):
        raise RuntimeError("Downgrade would discard shop day coverage history")
    op.drop_table("shop_day_coverage_revisions")
