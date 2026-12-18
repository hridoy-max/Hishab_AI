"""add product returns and invoice corrections

Revision ID: 0010_returns_corrections
Revises: 0009_itemized_sales
Create Date: 2026-12-18 01:25:15.648295
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_returns_corrections"
down_revision: str | Sequence[str] | None = "0009_itemized_sales"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sale_changes",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=True),
        sa.Column("ledger_entry_id", sa.Uuid(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("reason", sa.String(length=200), nullable=False),
        sa.Column("revenue_delta_paisa", sa.BigInteger(), nullable=False),
        sa.Column("tender_delta_paisa", sa.BigInteger(), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=True),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("posted_at_us", sa.BigInteger(), nullable=False),
        sa.Column("occurred_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('return','adjustment') AND version > 1", name="ck_sale_change_kind"
        ),
        sa.CheckConstraint(
            "typeof(revenue_delta_paisa) = 'integer' AND typeof(tender_delta_paisa) = 'integer' AND (kind <> 'return' OR revenue_delta_paisa <= 0) AND ((tender_delta_paisa = 0 AND method IS NULL) OR (tender_delta_paisa <> 0 AND method IS NOT NULL AND method IN ('cash','bkash','nagad','bank'))) AND ((ledger_entry_id IS NULL AND revenue_delta_paisa = tender_delta_paisa) OR (ledger_entry_id IS NOT NULL AND customer_id IS NOT NULL AND revenue_delta_paisa <> tender_delta_paisa))",
            name="ck_sale_change_amount",
        ),
        sa.CheckConstraint(
            "posted_at_us >= 0 AND occurred_at_us >= posted_at_us", name="ck_sale_change_time"
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "customer_id", "ledger_entry_id"],
            ["entries.shop_id", "entries.customer_id", "entries.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "invoice_id"],
            ["sale_invoices.shop_id", "sale_invoices.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "invoice_id", "id"),
        sa.UniqueConstraint("shop_id", "invoice_id", "version"),
        sa.UniqueConstraint("shop_id", "ledger_entry_id"),
        sa.UniqueConstraint("shop_id", "occurred_at_us"),
    )
    with op.batch_alter_table("sale_changes", schema=None) as batch_op:
        batch_op.create_index("ix_sale_changes_day", ["shop_id", "business_date"], unique=False)

    op.create_table(
        "sale_price_revision_lines",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("change_id", sa.Uuid(), nullable=False),
        sa.Column("sale_line_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("unit_price_paisa", sa.BigInteger(), nullable=False),
        sa.Column("gross_paisa", sa.BigInteger(), nullable=False),
        sa.Column("discount_paisa", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "typeof(unit_price_paisa) = 'integer' AND unit_price_paisa >= 0 AND typeof(gross_paisa) = 'integer' AND gross_paisa >= 0 AND typeof(discount_paisa) = 'integer' AND discount_paisa BETWEEN 0 AND gross_paisa",
            name="ck_sale_price_revision_line",
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "invoice_id", "change_id"],
            ["sale_changes.shop_id", "sale_changes.invoice_id", "sale_changes.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "sale_line_id"],
            ["sale_lines.shop_id", "sale_lines.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "change_id", "sale_line_id"),
    )
    op.create_table(
        "sale_return_lines",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("change_id", sa.Uuid(), nullable=False),
        sa.Column("sale_line_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("condition", sa.String(length=8), nullable=False),
        sa.Column("base_quantity_milli", sa.BigInteger(), nullable=False),
        sa.Column("value_paisa", sa.BigInteger(), nullable=False),
        sa.Column("cost_paisa", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "condition IN ('sellable','damaged') AND typeof(base_quantity_milli) = 'integer' AND base_quantity_milli > 0 AND typeof(value_paisa) = 'integer' AND value_paisa >= 0 AND typeof(cost_paisa) = 'integer' AND cost_paisa >= 0",
            name="ck_sale_return_line",
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "invoice_id", "change_id"],
            ["sale_changes.shop_id", "sale_changes.invoice_id", "sale_changes.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "sale_line_id"],
            ["sale_lines.shop_id", "sale_lines.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "change_id", "sale_line_id"),
    )
    with op.batch_alter_table("sale_return_lines", schema=None) as batch_op:
        batch_op.create_index("ix_sale_returns_line", ["shop_id", "sale_line_id"], unique=False)

    op.create_table(
        "supplier_returns",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("receipt_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(length=200), nullable=False),
        sa.Column("payable_credit_paisa", sa.BigInteger(), nullable=False),
        sa.Column("refund_paisa", sa.BigInteger(), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=True),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("posted_at_us", sa.BigInteger(), nullable=False),
        sa.Column("occurred_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "version > 1 AND typeof(payable_credit_paisa) = 'integer' AND payable_credit_paisa >= 0 AND typeof(refund_paisa) = 'integer' AND refund_paisa >= 0 AND ((refund_paisa = 0 AND method IS NULL) OR (refund_paisa > 0 AND method IS NOT NULL AND method IN ('cash','bkash','nagad','bank')))",
            name="ck_supplier_return_amount",
        ),
        sa.CheckConstraint(
            "posted_at_us >= 0 AND occurred_at_us >= posted_at_us", name="ck_supplier_return_time"
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "supplier_id", "receipt_id"],
            ["purchase_receipts.shop_id", "purchase_receipts.supplier_id", "purchase_receipts.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "occurred_at_us"),
        sa.UniqueConstraint("shop_id", "receipt_id", "version"),
    )
    with op.batch_alter_table("supplier_returns", schema=None) as batch_op:
        batch_op.create_index(
            "ix_supplier_returns_receipt", ["shop_id", "receipt_id"], unique=False
        )
        batch_op.create_index(
            "ix_supplier_returns_supplier",
            ["shop_id", "supplier_id", "occurred_at_us"],
            unique=False,
        )

    op.create_table(
        "supplier_return_lines",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("return_id", sa.Uuid(), nullable=False),
        sa.Column("movement_id", sa.Uuid(), nullable=False),
        sa.Column("base_quantity_milli", sa.BigInteger(), nullable=False),
        sa.Column("value_paisa", sa.BigInteger(), nullable=False),
        sa.Column("cost_paisa", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "typeof(base_quantity_milli) = 'integer' AND base_quantity_milli > 0 AND typeof(value_paisa) = 'integer' AND value_paisa >= 0 AND typeof(cost_paisa) = 'integer' AND cost_paisa >= 0",
            name="ck_supplier_return_line",
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "movement_id"],
            ["inventory_movements.shop_id", "inventory_movements.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "return_id"],
            ["supplier_returns.shop_id", "supplier_returns.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "return_id", "movement_id"),
    )
    with op.batch_alter_table("supplier_return_lines", schema=None) as batch_op:
        batch_op.create_index(
            "ix_supplier_return_movement", ["shop_id", "movement_id"], unique=False
        )

    for table in (
        "sale_changes",
        "sale_return_lines",
        "sale_price_revision_lines",
        "supplier_returns",
        "supplier_return_lines",
    ):
        for operation in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {table}_no_{operation.lower()} BEFORE {operation} ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'append-only returns and corrections'); END"
            )
    op.execute("""
        CREATE TRIGGER supplier_allocations_after_return BEFORE INSERT ON supplier_payment_allocations
        WHEN NEW.amount_paisa > COALESCE((
            SELECT SUM(cost_paisa) FROM inventory_movements
            WHERE shop_id = NEW.shop_id AND receipt_id = NEW.receipt_id
        ), 0) - COALESCE((
            SELECT SUM(amount_paisa) FROM supplier_payment_allocations
            WHERE shop_id = NEW.shop_id AND receipt_id = NEW.receipt_id
        ), 0) - COALESCE((
            SELECT SUM(payable_credit_paisa) FROM supplier_returns
            WHERE shop_id = NEW.shop_id AND receipt_id = NEW.receipt_id
        ), 0)
        BEGIN SELECT RAISE(ABORT, 'allocation exceeds net payable'); END
    """)
    op.execute("""
        CREATE TRIGGER sale_changes_validate_entry BEFORE INSERT ON sale_changes
        WHEN NEW.ledger_entry_id IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM entries
            WHERE shop_id = NEW.shop_id AND id = NEW.ledger_entry_id AND customer_id = NEW.customer_id
              AND business_date = NEW.business_date AND posted_at_us = NEW.posted_at_us
              AND amount_paisa = ABS(NEW.revenue_delta_paisa - NEW.tender_delta_paisa)
              AND kind = CASE WHEN NEW.revenue_delta_paisa > NEW.tender_delta_paisa
                              THEN 'credit_sale' ELSE 'credit_adjustment' END
        )
        BEGIN SELECT RAISE(ABORT, 'invalid invoice correction entry'); END
    """)
    op.execute("""
        CREATE TRIGGER entry_revisions_no_sale_change BEFORE INSERT ON entry_revisions
        WHEN EXISTS (SELECT 1 FROM sale_changes WHERE shop_id = NEW.shop_id AND ledger_entry_id = NEW.entry_id)
        BEGIN SELECT RAISE(ABORT, 'invoice-linked correction requires source correction'); END
    """)


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM sale_changes UNION ALL SELECT 1 FROM supplier_returns)"
        )
    ):
        raise RuntimeError("Downgrade would discard return or correction history")
    op.execute("DROP TRIGGER supplier_allocations_after_return")
    op.execute("DROP TRIGGER entry_revisions_no_sale_change")
    with op.batch_alter_table("supplier_return_lines", schema=None) as batch_op:
        batch_op.drop_index("ix_supplier_return_movement")

    op.drop_table("supplier_return_lines")
    with op.batch_alter_table("supplier_returns", schema=None) as batch_op:
        batch_op.drop_index("ix_supplier_returns_supplier")
        batch_op.drop_index("ix_supplier_returns_receipt")

    op.drop_table("supplier_returns")
    with op.batch_alter_table("sale_return_lines", schema=None) as batch_op:
        batch_op.drop_index("ix_sale_returns_line")

    op.drop_table("sale_return_lines")
    op.drop_table("sale_price_revision_lines")
    with op.batch_alter_table("sale_changes", schema=None) as batch_op:
        batch_op.drop_index("ix_sale_changes_day")

    op.drop_table("sale_changes")
