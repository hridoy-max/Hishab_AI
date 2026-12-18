"""Identify owner-confirmed debt write-offs in the existing ledger."""

import sqlalchemy as sa
from alembic import op

revision = "0023_customer_writeoffs"
down_revision = "0022_privacy_requests"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "customer_writeoffs",
        sa.Column("shop_id", sa.Uuid(), primary_key=True),
        sa.Column("entry_id", sa.Uuid(), primary_key=True),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("customer_version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["shop_id", "customer_id", "entry_id"],
            ["entries.shop_id", "entries.customer_id", "entries.id"],
        ),
        sa.CheckConstraint("customer_version >= 1", name="ck_customer_writeoff_version"),
    )
    for operation in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER customer_writeoff_no_{operation.lower()} BEFORE {operation} "
            "ON customer_writeoffs BEGIN SELECT RAISE(ABORT, 'immutable write-off audit'); END"
        )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM customer_writeoffs)")):
        raise RuntimeError("Downgrade would discard customer write-off audit")
    op.drop_table("customer_writeoffs")
