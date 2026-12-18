"""Queue approved customer openings and retain atomic posting receipts."""

import sqlalchemy as sa
from alembic import op

revision = "0017_opening_import_batches"
down_revision = "0016_opening_plan_approvals"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "opening_import_batches",
        sa.Column("shop_id", sa.Uuid(), primary_key=True),
        sa.Column("plan_id", sa.Uuid(), primary_key=True),
        sa.Column("customer_id", sa.Uuid(), primary_key=True),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("available_at_us", sa.BigInteger(), nullable=False),
        sa.Column("entry_id", sa.Uuid(), nullable=True),
        sa.Column("error_code", sa.String(40), nullable=True),
        sa.ForeignKeyConstraint(
            ["shop_id", "plan_id"],
            ["opening_plan_approvals.shop_id", "opening_plan_approvals.plan_id"],
        ),
        sa.ForeignKeyConstraint(["shop_id", "customer_id"], ["customers.shop_id", "customers.id"]),
        sa.ForeignKeyConstraint(
            ["shop_id", "customer_id", "entry_id"],
            ["entries.shop_id", "entries.customer_id", "entries.id"],
        ),
        sa.UniqueConstraint("shop_id", "entry_id"),
        sa.CheckConstraint(
            "(status = 'posted' AND entry_id IS NOT NULL AND error_code IS NULL) OR "
            "(status IN ('queued', 'failed', 'canceled') AND entry_id IS NULL)",
            name="ck_opening_import_batch_state",
        ),
    )
    op.create_index(
        "ix_opening_import_batch_queue", "opening_import_batches", ["status", "available_at_us"]
    )
    op.execute(
        "CREATE TRIGGER opening_import_batch_update BEFORE UPDATE ON opening_import_batches "
        "WHEN OLD.status <> 'queued' OR OLD.shop_id <> NEW.shop_id OR OLD.plan_id <> NEW.plan_id "
        "OR OLD.customer_id <> NEW.customer_id "
        "BEGIN SELECT RAISE(ABORT, 'immutable import batch identity or result'); END"
    )
    op.execute(
        "CREATE TRIGGER opening_import_batch_delete BEFORE DELETE ON opening_import_batches "
        "BEGIN SELECT RAISE(ABORT, 'immutable import batch'); END"
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM opening_import_batches)")):
        raise RuntimeError("Downgrade would discard opening batch history")
    op.drop_table("opening_import_batches")
