"""add product catalog and supplier masters

Revision ID: 0007_catalog_suppliers
Revises: 0006_entry_corrections
Create Date: 2026-12-18 00:08:35.493731
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_catalog_suppliers"
down_revision: str | Sequence[str] | None = "0006_entry_corrections"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "products",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("search_name", sa.Text(), nullable=False),
        sa.Column("sku", sa.String(length=64), nullable=True),
        sa.Column("sku_key", sa.Text(), nullable=True),
        sa.Column("barcode", sa.String(length=64), nullable=True),
        sa.Column("selling_price_paisa", sa.BigInteger(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("archived", sa.Boolean(create_constraint=True), nullable=False),
        sa.CheckConstraint(
            "selling_price_paisa IS NULL OR (typeof(selling_price_paisa) = 'integer' AND selling_price_paisa >= 0)",
            name="ck_product_price",
        ),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 100 AND version >= 1", name="ck_product_fields"
        ),
        sa.ForeignKeyConstraint(
            ["shop_id"],
            ["shops.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
        sa.UniqueConstraint("shop_id", "barcode"),
        sa.UniqueConstraint("shop_id", "sku_key"),
    )
    with op.batch_alter_table("products", schema=None) as batch_op:
        batch_op.create_index(
            "ix_products_shop_name", ["shop_id", "search_name", "id"], unique=False
        )

    op.create_table(
        "suppliers",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("search_name", sa.Text(), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=True),
        sa.Column("phone", sa.String(length=16), nullable=True),
        sa.Column("terms", sa.String(length=200), nullable=True),
        sa.Column("lead_time_days", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "lead_time_days IS NULL OR (typeof(lead_time_days) = 'integer' AND lead_time_days >= 0)",
            name="ck_supplier_lead_time",
        ),
        sa.CheckConstraint("length(name) BETWEEN 1 AND 100", name="ck_supplier_name"),
        sa.ForeignKeyConstraint(
            ["shop_id"],
            ["shops.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "id"),
    )
    with op.batch_alter_table("suppliers", schema=None) as batch_op:
        batch_op.create_index(
            "ix_suppliers_shop_name", ["shop_id", "search_name", "id"], unique=False
        )

    op.create_table(
        "product_unit_versions",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("base_unit", sa.String(length=32), nullable=False),
        sa.Column("precision", sa.Integer(), nullable=False),
        sa.Column("unit_count", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "version >= 1 AND typeof(precision) = 'integer' AND precision BETWEEN 0 AND 3 "
            "AND length(base_unit) BETWEEN 1 AND 32 "
            "AND typeof(unit_count) = 'integer' AND unit_count BETWEEN 0 AND 30",
            name="ck_product_unit_version",
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "product_id"],
            ["products.shop_id", "products.id"],
        ),
        sa.PrimaryKeyConstraint("shop_id", "product_id", "version"),
    )
    op.create_table(
        "product_units",
        sa.Column("shop_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("unit_version", sa.Integer(), nullable=False),
        sa.Column("unit_key", sa.Text(), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("base_quantity_milli", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 32 AND typeof(base_quantity_milli) = 'integer' AND base_quantity_milli > 0",
            name="ck_product_unit_fields",
        ),
        sa.ForeignKeyConstraint(
            ["shop_id", "product_id", "unit_version"],
            [
                "product_unit_versions.shop_id",
                "product_unit_versions.product_id",
                "product_unit_versions.version",
            ],
        ),
        sa.PrimaryKeyConstraint("shop_id", "product_id", "unit_version", "unit_key"),
    )
    for table in ("product_units", "product_unit_versions"):
        for operation in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {table}_no_{operation.lower()} BEFORE {operation} ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'immutable product units'); END"
            )
    op.execute("""
        CREATE TRIGGER product_units_sealed BEFORE INSERT ON product_units
        WHEN EXISTS (
            SELECT 1 FROM product_unit_versions AS v
            WHERE v.shop_id = NEW.shop_id AND v.product_id = NEW.product_id
              AND v.version = NEW.unit_version AND (
                NEW.base_quantity_milli % CASE v.precision
                    WHEN 0 THEN 1000 WHEN 1 THEN 100 WHEN 2 THEN 10 ELSE 1 END <> 0
                OR v.unit_count <= (
                    SELECT COUNT(*) FROM product_units AS u
                    WHERE u.shop_id = NEW.shop_id AND u.product_id = NEW.product_id
                      AND u.unit_version = NEW.unit_version
                )
              )
        )
        BEGIN SELECT RAISE(ABORT, 'invalid or sealed product units'); END
    """)


def downgrade() -> None:
    op.drop_table("product_units")
    op.drop_table("product_unit_versions")
    with op.batch_alter_table("suppliers", schema=None) as batch_op:
        batch_op.drop_index("ix_suppliers_shop_name")

    op.drop_table("suppliers")
    with op.batch_alter_table("products", schema=None) as batch_op:
        batch_op.drop_index("ix_products_shop_name")

    op.drop_table("products")
