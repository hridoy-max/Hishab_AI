"""add purchasing receiving and supplier payments

Revision ID: 0008_purchasing_receiving
Revises: 0007_catalog_suppliers
Create Date: 2026-12-18 00:23:05.355551
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_purchasing_receiving"
down_revision: str | Sequence[str] | None = "0007_catalog_suppliers"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "purchase_orders",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("expected_receipt_date", sa.Date(), nullable=True),
        sa.Column("created_at_us", sa.BigInteger(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("version >= 1 AND created_at_us >= 0", name="ck_purchase_order"),
        sa.ForeignKeyConstraint(
            ["shop_id", "supplier_id"],
            ["suppliers.shop_id", "suppliers.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id"],
            ["shops.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "id", "supplier_id"),
    )
    op.create_table(
        "supplier_payments",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("posted_at_us", sa.BigInteger(), nullable=False),
        sa.Column("occurred_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "method IN ('cash','bkash','nagad','bank')", name="ck_supplier_payment_method"
        ),
        sa.CheckConstraint(
            "typeof(amount_paisa) = 'integer' AND amount_paisa > 0",
            name="ck_supplier_payment_amount",
        ),
        sa.CheckConstraint(
            "posted_at_us >= 0 AND occurred_at_us >= posted_at_us", name="ck_supplier_payment_time"
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "supplier_id"],
            ["suppliers.shop_id", "suppliers.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "occurred_at_us"),
        sa.UniqueConstraint("shop_id", "supplier_id", "id"),
    )
    with op.batch_alter_table("supplier_payments", schema=None) as batch_op:
        batch_op.create_index(
            "ix_supplier_payments_supplier",
            ["shop_id", "supplier_id", "occurred_at_us"],
            unique=False,
        )

    op.create_table(
        "purchase_invoices",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("reference", sa.String(length=100), nullable=False),
        sa.Column("reference_key", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["shop_id", "order_id", "supplier_id"],
            ["purchase_orders.shop_id", "purchase_orders.id", "purchase_orders.supplier_id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "order_id", "id"),
        sa.UniqueConstraint("shop_id", "supplier_id", "reference_key"),
    )
    op.create_table(
        "purchase_order_lines",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("unit_version", sa.Integer(), nullable=False),
        sa.Column("unit", sa.String(length=32), nullable=False),
        sa.Column("quantity_milli", sa.BigInteger(), nullable=False),
        sa.Column("factor_milli", sa.BigInteger(), nullable=False),
        sa.Column("base_quantity_milli", sa.BigInteger(), nullable=False),
        sa.Column("estimated_cost_paisa", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "position >= 1 AND typeof(base_quantity_milli) = 'integer' AND base_quantity_milli > 0 AND typeof(quantity_milli) = 'integer' AND quantity_milli > 0 AND typeof(factor_milli) = 'integer' AND factor_milli > 0 AND (estimated_cost_paisa IS NULL OR (typeof(estimated_cost_paisa) = 'integer' AND estimated_cost_paisa >= 0))",
            name="ck_purchase_line",
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "order_id"],
            ["purchase_orders.shop_id", "purchase_orders.id"],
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
        sa.UniqueConstraint("shop_id", "order_id", "id", "product_id"),
        sa.UniqueConstraint("shop_id", "order_id", "position"),
    )
    with op.batch_alter_table("purchase_order_lines", schema=None) as batch_op:
        batch_op.create_index("ix_purchase_lines_product", ["shop_id", "product_id"], unique=False)

    op.create_table(
        "purchase_receipts",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=True),
        sa.Column("invoice_ref", sa.String(length=100), nullable=True),
        sa.Column("charges_reconciled", sa.Boolean(create_constraint=True), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("posted_at_us", sa.BigInteger(), nullable=False),
        sa.Column("occurred_at_us", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "posted_at_us >= 0 AND occurred_at_us >= posted_at_us", name="ck_purchase_receipt_time"
        ),
        sa.CheckConstraint(
            "invoice_id IS NULL OR charges_reconciled", name="ck_purchase_receipt_invoice"
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "order_id", "invoice_id"],
            ["purchase_invoices.shop_id", "purchase_invoices.order_id", "purchase_invoices.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "order_id", "supplier_id"],
            ["purchase_orders.shop_id", "purchase_orders.id", "purchase_orders.supplier_id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "occurred_at_us"),
        sa.UniqueConstraint("shop_id", "order_id", "id"),
        sa.UniqueConstraint("shop_id", "order_id", "invoice_id", "id"),
        sa.UniqueConstraint("shop_id", "supplier_id", "id"),
    )
    with op.batch_alter_table("purchase_receipts", schema=None) as batch_op:
        batch_op.create_index(
            "ix_purchase_receipts_supplier",
            ["shop_id", "supplier_id", "occurred_at_us"],
            unique=False,
        )

    op.create_table(
        "receiving_reviews",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("receipt_id", sa.Uuid(), nullable=False),
        sa.Column("previous_id", sa.Uuid(), nullable=True),
        sa.Column("candidate", sa.JSON(), nullable=False),
        sa.Column("reason", sa.String(length=40), nullable=True),
        sa.Column("accepted", sa.Boolean(create_constraint=True), nullable=False),
        sa.CheckConstraint(
            "(reason IS NULL AND accepted = 1) OR (reason IS NOT NULL AND accepted = 0)",
            name="ck_receiving_review_status",
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "order_id", "previous_id"],
            ["receiving_reviews.shop_id", "receiving_reviews.order_id", "receiving_reviews.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "order_id", "receipt_id"],
            ["purchase_receipts.shop_id", "purchase_receipts.order_id", "purchase_receipts.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "order_id", "id"),
        sa.UniqueConstraint("shop_id", "order_id", "receipt_id", "id"),
        sa.UniqueConstraint("shop_id", "previous_id"),
    )
    op.create_table(
        "supplier_payment_allocations",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=False),
        sa.Column("receipt_id", sa.Uuid(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("amount_paisa", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "typeof(amount_paisa) = 'integer' AND amount_paisa > 0", name="ck_supplier_allocation"
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "supplier_id", "payment_id"],
            ["supplier_payments.shop_id", "supplier_payments.supplier_id", "supplier_payments.id"],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "supplier_id", "receipt_id"],
            ["purchase_receipts.shop_id", "purchase_receipts.supplier_id", "purchase_receipts.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "payment_id", "receipt_id"),
    )
    with op.batch_alter_table("supplier_payment_allocations", schema=None) as batch_op:
        batch_op.create_index(
            "ix_payment_allocations_receipt", ["shop_id", "receipt_id"], unique=False
        )

    op.create_table(
        "inventory_movements",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("order_line_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_line_key", sa.Text(), nullable=False),
        sa.Column("receipt_id", sa.Uuid(), nullable=False),
        sa.Column("review_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("quantity_milli", sa.BigInteger(), nullable=False),
        sa.Column("cost_paisa", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "typeof(quantity_milli) = 'integer' AND quantity_milli > 0 AND typeof(cost_paisa) = 'integer' AND cost_paisa >= 0",
            name="ck_inventory_receipt_effect",
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "order_id", "invoice_id", "receipt_id"],
            [
                "purchase_receipts.shop_id",
                "purchase_receipts.order_id",
                "purchase_receipts.invoice_id",
                "purchase_receipts.id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "order_id", "order_line_id", "product_id"],
            [
                "purchase_order_lines.shop_id",
                "purchase_order_lines.order_id",
                "purchase_order_lines.id",
                "purchase_order_lines.product_id",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "order_id", "receipt_id", "review_id"],
            [
                "receiving_reviews.shop_id",
                "receiving_reviews.order_id",
                "receiving_reviews.receipt_id",
                "receiving_reviews.id",
            ],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "invoice_id", "invoice_line_key"),
        sa.UniqueConstraint("shop_id", "review_id"),
    )
    with op.batch_alter_table("inventory_movements", schema=None) as batch_op:
        batch_op.create_index(
            "ix_inventory_shop_order_line", ["shop_id", "order_line_id"], unique=False
        )
        batch_op.create_index("ix_inventory_shop_product", ["shop_id", "product_id"], unique=False)
        batch_op.create_index("ix_inventory_shop_receipt", ["shop_id", "receipt_id"], unique=False)

    for table in (
        "purchase_order_lines",
        "purchase_invoices",
        "purchase_receipts",
        "receiving_reviews",
        "inventory_movements",
        "supplier_payments",
        "supplier_payment_allocations",
    ):
        for operation in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {table}_no_{operation.lower()} BEFORE {operation} ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'append-only purchasing'); END"
            )
    op.execute("""
        CREATE TRIGGER inventory_movements_match_receipt BEFORE INSERT ON inventory_movements
        WHEN NOT EXISTS (
            SELECT 1 FROM receiving_reviews
            WHERE shop_id = NEW.shop_id AND id = NEW.review_id AND accepted = 1
        ) OR NEW.quantity_milli > (
            SELECT line.base_quantity_milli - COALESCE((
                SELECT SUM(movement.quantity_milli) FROM inventory_movements AS movement
                WHERE movement.shop_id = NEW.shop_id AND movement.order_line_id = NEW.order_line_id
            ), 0) FROM purchase_order_lines AS line
            WHERE line.shop_id = NEW.shop_id AND line.id = NEW.order_line_id
        )
        BEGIN SELECT RAISE(ABORT, 'invalid receipt movement'); END
    """)
    op.execute("""
        CREATE TRIGGER supplier_allocations_check_payable BEFORE INSERT ON supplier_payment_allocations
        WHEN NEW.amount_paisa > COALESCE((
            SELECT SUM(cost_paisa) FROM inventory_movements
            WHERE shop_id = NEW.shop_id AND receipt_id = NEW.receipt_id
        ), 0) - COALESCE((
            SELECT SUM(amount_paisa) FROM supplier_payment_allocations
            WHERE shop_id = NEW.shop_id AND receipt_id = NEW.receipt_id
        ), 0)
        BEGIN SELECT RAISE(ABORT, 'allocation exceeds payable'); END
    """)


def downgrade() -> None:
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM purchase_orders)")):
        raise RuntimeError("Downgrade would discard purchase orders and receiving history")
    with op.batch_alter_table("inventory_movements", schema=None) as batch_op:
        batch_op.drop_index("ix_inventory_shop_receipt")
        batch_op.drop_index("ix_inventory_shop_product")
        batch_op.drop_index("ix_inventory_shop_order_line")

    op.drop_table("inventory_movements")
    with op.batch_alter_table("supplier_payment_allocations", schema=None) as batch_op:
        batch_op.drop_index("ix_payment_allocations_receipt")

    op.drop_table("supplier_payment_allocations")
    op.drop_table("receiving_reviews")
    with op.batch_alter_table("purchase_receipts", schema=None) as batch_op:
        batch_op.drop_index("ix_purchase_receipts_supplier")

    op.drop_table("purchase_receipts")
    with op.batch_alter_table("purchase_order_lines", schema=None) as batch_op:
        batch_op.drop_index("ix_purchase_lines_product")

    op.drop_table("purchase_order_lines")
    op.drop_table("purchase_invoices")
    with op.batch_alter_table("supplier_payments", schema=None) as batch_op:
        batch_op.drop_index("ix_supplier_payments_supplier")

    op.drop_table("supplier_payments")
    op.drop_table("purchase_orders")
