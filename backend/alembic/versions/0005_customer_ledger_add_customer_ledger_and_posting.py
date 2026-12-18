"""add customer ledger and posting

Revision ID: 0005_customer_ledger
Revises: 0004_shop_bootstrap
Create Date: 2026-12-17 23:24:31.714383
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_customer_ledger"
down_revision: str | Sequence[str] | None = "0004_shop_bootstrap"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("search_name", sa.Text(), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=True),
        sa.Column("phone", sa.String(length=16), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("archived", sa.Boolean(create_constraint=True), nullable=False),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 100 AND version >= 1", name="ck_customer_fields"
        ),
        sa.ForeignKeyConstraint(
            ["shop_id"],
            ["shops.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
    )
    with op.batch_alter_table("customers", schema=None) as batch_op:
        batch_op.create_index(
            "ix_customers_shop_name", ["shop_id", "search_name", "id"], unique=False
        )

    op.create_table(
        "ledger_write_receipts",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.Uuid(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("response_body", sa.JSON(), nullable=False),
        sa.CheckConstraint(
            "length(fingerprint) = 64 AND status_code = 201", name="ck_ledger_receipt"
        ),
        sa.ForeignKeyConstraint(
            ["shop_id"],
            ["shops.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "key"),
    )
    op.create_table(
        "customer_identity_revisions",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("before", sa.JSON(), nullable=False),
        sa.Column("after", sa.JSON(), nullable=False),
        sa.Column("posted_at_us", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["shop_id", "customer_id"],
            ["customers.shop_id", "customers.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "customer_id", "version"),
    )
    op.create_table(
        "entries",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("category", sa.String(length=12), nullable=True),
        sa.Column("note", sa.String(length=200), nullable=True),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("occurred_at_us", sa.BigInteger(), nullable=False),
        sa.Column("posted_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "(kind = 'expense' AND category IS NOT NULL AND category IN ('transport','rent','utilities','wages','repairs','supplies','other')) OR (kind <> 'expense' AND category IS NULL)",
            name="ck_entry_category",
        ),
        sa.CheckConstraint(
            "(kind IN ('opening','credit_sale','collection','debit_adjustment','credit_adjustment') AND customer_id IS NOT NULL) OR (kind IN ('cash_sales','expense') AND customer_id IS NULL)",
            name="ck_entry_kind_owner",
        ),
        sa.CheckConstraint(
            "typeof(amount_paisa) = 'integer' AND amount_paisa BETWEEN 0 AND 100000000 AND (amount_paisa > 0 OR kind = 'cash_sales')",
            name="ck_entry_amount",
        ),
        sa.CheckConstraint(
            "posted_at_us >= 0 AND occurred_at_us >= posted_at_us", name="ck_entry_time"
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "customer_id"],
            ["customers.shop_id", "customers.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id"],
            ["shops.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "customer_id", "id"),
        sa.UniqueConstraint("shop_id", "occurred_at_us"),
    )
    with op.batch_alter_table("entries", schema=None) as batch_op:
        batch_op.create_index(
            "ix_entries_customer_order", ["shop_id", "customer_id", "occurred_at_us"], unique=False
        )
        batch_op.create_index(
            "uq_entries_cash_day",
            ["shop_id", "business_date"],
            unique=True,
            sqlite_where=sa.text("kind = 'cash_sales'"),
        )
        batch_op.create_index(
            "uq_entries_opening",
            ["shop_id", "customer_id"],
            unique=True,
            sqlite_where=sa.text("kind = 'opening'"),
        )

    op.create_table(
        "customer_allocations",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("obligation_id", sa.Uuid(), nullable=False),
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "source_id <> obligation_id AND typeof(amount_paisa) = 'integer' AND amount_paisa BETWEEN 1 AND 100000000",
            name="ck_customer_allocation",
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "customer_id", "obligation_id"],
            ["entries.shop_id", "entries.customer_id", "entries.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "customer_id", "source_id"],
            ["entries.shop_id", "entries.customer_id", "entries.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "source_id", "obligation_id"),
    )
    with op.batch_alter_table("customer_allocations", schema=None) as batch_op:
        batch_op.create_index(
            "ix_allocations_obligation", ["shop_id", "customer_id", "obligation_id"], unique=False
        )

    # Preserve the original events and evidence even when changes are made via SQL.
    for table in (
        "entries",
        "customer_allocations",
        "customer_identity_revisions",
        "ledger_write_receipts",
    ):
        for operation in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {table}_no_{operation.lower()} BEFORE {operation} ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'append-only ledger'); END"
            )


def downgrade() -> None:
    for table in (
        "entries",
        "customer_allocations",
        "customer_identity_revisions",
        "ledger_write_receipts",
    ):
        for operation in ("update", "delete"):
            op.execute(f"DROP TRIGGER {table}_no_{operation}")
    with op.batch_alter_table("customer_allocations", schema=None) as batch_op:
        batch_op.drop_index("ix_allocations_obligation")

    op.drop_table("customer_allocations")
    with op.batch_alter_table("entries", schema=None) as batch_op:
        batch_op.drop_index("uq_entries_opening", sqlite_where=sa.text("kind = 'opening'"))
        batch_op.drop_index("uq_entries_cash_day", sqlite_where=sa.text("kind = 'cash_sales'"))
        batch_op.drop_index("ix_entries_customer_order")

    op.drop_table("entries")
    op.drop_table("customer_identity_revisions")
    op.drop_table("ledger_write_receipts")
    with op.batch_alter_table("customers", schema=None) as batch_op:
        batch_op.drop_index("ix_customers_shop_name")

    op.drop_table("customers")
