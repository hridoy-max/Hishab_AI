"""add itemized sales and tenders

Revision ID: 0009_itemized_sales
Revises: 0008_purchasing_receiving
Create Date: 2026-12-18 01:03:34.426787
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_itemized_sales"
down_revision: str | Sequence[str] | None = "0008_purchasing_receiving"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sales_mode_activations",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("effective_business_date", sa.Date(), nullable=False),
        sa.Column("activated_at_us", sa.BigInteger(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("version = 2 AND activated_at_us >= 0", name="ck_sales_mode"),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id"],
            ["shops.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id"),
    )
    op.create_table(
        "sale_invoices",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=True),
        sa.Column("due_entry_id", sa.Uuid(), nullable=True),
        sa.Column("gross_paisa", sa.BigInteger(), nullable=False),
        sa.Column("discount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("total_paisa", sa.BigInteger(), nullable=False),
        sa.Column("paid_paisa", sa.BigInteger(), nullable=False),
        sa.Column("due_paisa", sa.BigInteger(), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("posted_at_us", sa.BigInteger(), nullable=False),
        sa.Column("occurred_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "typeof(gross_paisa) = 'integer' AND gross_paisa BETWEEN 1 AND 100000000 AND typeof(discount_paisa) = 'integer' AND discount_paisa >= 0 AND typeof(total_paisa) = 'integer' AND total_paisa = gross_paisa - discount_paisa AND total_paisa > 0 AND typeof(paid_paisa) = 'integer' AND paid_paisa >= 0 AND typeof(due_paisa) = 'integer' AND due_paisa = total_paisa - paid_paisa AND due_paisa >= 0 AND ((due_paisa = 0 AND due_entry_id IS NULL) OR (due_paisa > 0 AND due_entry_id IS NOT NULL AND customer_id IS NOT NULL))",
            name="ck_sale_invoice_amounts",
        ),
        sa.CheckConstraint(
            "posted_at_us >= 0 AND occurred_at_us >= posted_at_us", name="ck_sale_invoice_time"
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "customer_id", "due_entry_id"],
            ["entries.shop_id", "entries.customer_id", "entries.id"],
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
        sa.UniqueConstraint("shop_id", "due_entry_id"),
        sa.UniqueConstraint("shop_id", "occurred_at_us"),
    )
    with op.batch_alter_table("sale_invoices", schema=None) as batch_op:
        batch_op.create_index(
            "ix_sale_invoices_business_day", ["shop_id", "business_date"], unique=False
        )

    op.create_table(
        "sale_lines",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("unit_version", sa.Integer(), nullable=False),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column("quantity_milli", sa.BigInteger(), nullable=False),
        sa.Column("factor_milli", sa.BigInteger(), nullable=False),
        sa.Column("base_quantity_milli", sa.BigInteger(), nullable=False),
        sa.Column("unit_price_paisa", sa.BigInteger(), nullable=False),
        sa.Column("gross_paisa", sa.BigInteger(), nullable=False),
        sa.Column("discount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("net_paisa", sa.BigInteger(), nullable=False),
        sa.Column("cost_paisa", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "position >= 1 AND typeof(quantity_milli) = 'integer' AND quantity_milli > 0 AND typeof(base_quantity_milli) = 'integer' AND base_quantity_milli > 0 AND typeof(factor_milli) = 'integer' AND factor_milli > 0 AND typeof(unit_price_paisa) = 'integer' AND unit_price_paisa >= 0 AND typeof(gross_paisa) = 'integer' AND gross_paisa >= 0 AND typeof(discount_paisa) = 'integer' AND discount_paisa >= 0 AND typeof(net_paisa) = 'integer' AND net_paisa = gross_paisa - discount_paisa AND net_paisa >= 0 AND typeof(cost_paisa) = 'integer' AND cost_paisa >= 0",
            name="ck_sale_line",
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "invoice_id"],
            ["sale_invoices.shop_id", "sale_invoices.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "product_id", "unit_version"],
            [
                "product_unit_versions.shop_id",
                "product_unit_versions.product_id",
                "product_unit_versions.version",
            ],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "invoice_id", "position"),
    )
    with op.batch_alter_table("sale_lines", schema=None) as batch_op:
        batch_op.create_index("ix_sale_lines_product", ["shop_id", "product_id"], unique=False)

    op.create_table(
        "sale_tenders",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "method IN ('cash','bkash','nagad','bank')", name="ck_sale_tender_method"
        ),
        sa.CheckConstraint(
            "typeof(amount_paisa) = 'integer' AND amount_paisa > 0", name="ck_sale_tender_amount"
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "invoice_id"],
            ["sale_invoices.shop_id", "sale_invoices.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "invoice_id", "method"),
    )
    for table in ("sales_mode_activations", "sale_invoices", "sale_lines", "sale_tenders"):
        for operation in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {table}_no_{operation.lower()} BEFORE {operation} ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'append-only sales'); END"
            )
    op.execute("""
        CREATE TRIGGER sale_invoices_validate BEFORE INSERT ON sale_invoices
        WHEN NOT EXISTS (
            SELECT 1 FROM sales_mode_activations
            WHERE shop_id = NEW.shop_id AND effective_business_date <= NEW.business_date
        ) OR (NEW.due_entry_id IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM entries
            WHERE shop_id = NEW.shop_id AND id = NEW.due_entry_id AND customer_id = NEW.customer_id
              AND kind = 'credit_sale' AND amount_paisa = NEW.due_paisa
              AND business_date = NEW.business_date AND posted_at_us = NEW.posted_at_us
        ))
        BEGIN SELECT RAISE(ABORT, 'invalid itemized invoice'); END
    """)
    op.execute("""
        CREATE TRIGGER entry_revisions_no_sale_due BEFORE INSERT ON entry_revisions
        WHEN EXISTS (SELECT 1 FROM sale_invoices WHERE shop_id = NEW.shop_id AND due_entry_id = NEW.entry_id)
        BEGIN SELECT RAISE(ABORT, 'invoice-linked due requires source correction'); END
    """)


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM sales_mode_activations UNION ALL SELECT 1 FROM sale_invoices)"
        )
    ):
        raise RuntimeError("Downgrade would discard sales cutover or invoice history")
    op.execute("DROP TRIGGER entry_revisions_no_sale_due")
    op.drop_table("sale_tenders")
    with op.batch_alter_table("sale_lines", schema=None) as batch_op:
        batch_op.drop_index("ix_sale_lines_product")

    op.drop_table("sale_lines")
    with op.batch_alter_table("sale_invoices", schema=None) as batch_op:
        batch_op.drop_index("ix_sale_invoices_business_day")

    op.drop_table("sale_invoices")
    op.drop_table("sales_mode_activations")
