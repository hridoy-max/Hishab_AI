"""Shared SQLAlchemy models for the implemented backend."""

from datetime import date
from uuid import UUID, uuid4

from database import Base
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("created_at_us >= 0", name="ck_users_created"),
        CheckConstraint("length(password_hash) > 0", name="ck_users_password_hash"),
        CheckConstraint("auth_generation >= 0", name="ck_users_auth_generation"),
        CheckConstraint(
            "email_verified_at_us IS NULL OR email_verified_at_us >= created_at_us",
            name="ck_users_verified_time",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    created_at_us: Mapped[int] = mapped_column(BigInteger)
    email_verified_at_us: Mapped[int | None] = mapped_column(BigInteger)
    disabled: Mapped[bool] = mapped_column(Boolean(create_constraint=True), default=False)
    auth_generation: Mapped[int] = mapped_column(BigInteger, default=0)


class Shop(Base):
    __tablename__ = "shops"
    __table_args__ = (CheckConstraint("length(name) BETWEEN 1 AND 100", name="ck_shop_name"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), unique=True)
    name: Mapped[str] = mapped_column(String(100))


class ShopDayCoverageRevision(Base):
    __tablename__ = "shop_day_coverage_revisions"
    __table_args__ = (
        CheckConstraint("version >= 1", name="ck_shop_day_coverage_version"),
        CheckConstraint(
            "(open_status = 'open' AND recording_status IN ('complete', 'incomplete', 'unknown')) "
            "OR (open_status = 'closed' AND recording_status = 'not_applicable') "
            "OR (open_status = 'unknown' AND recording_status = 'unknown')",
            name="ck_shop_day_coverage_states",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    business_date: Mapped[date] = mapped_column(Date, primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    open_status: Mapped[str] = mapped_column(String(7))
    recording_status: Mapped[str] = mapped_column(String(14))
    confirmed_at_us: Mapped[int] = mapped_column(BigInteger)


class ShopBootstrapReceipt(Base):
    __tablename__ = "shop_bootstrap_receipts"
    __table_args__ = (
        CheckConstraint("length(fingerprint) = 64", name="ck_shop_bootstrap_fingerprint"),
        CheckConstraint("status_code = 201", name="ck_shop_bootstrap_status"),
    )

    owner_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("shops.owner_id"), primary_key=True)
    idempotency_key: Mapped[UUID] = mapped_column(Uuid)
    fingerprint: Mapped[str] = mapped_column(String(64))
    status_code: Mapped[int]
    response_body: Mapped[dict] = mapped_column(JSON)


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (
        Index("ix_customers_shop_name", "shop_id", "search_name", "id"),
        CheckConstraint(
            "length(name) BETWEEN 1 AND 100 AND version >= 1", name="ck_customer_fields"
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(100))
    search_name: Mapped[str] = mapped_column(Text)
    label: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(16))
    version: Mapped[int] = mapped_column(default=1)
    archived: Mapped[bool] = mapped_column(Boolean(create_constraint=True), default=False)


class LedgerEntry(Base):
    __tablename__ = "entries"
    __table_args__ = (
        ForeignKeyConstraint(["shop_id", "customer_id"], ["customers.shop_id", "customers.id"]),
        UniqueConstraint("shop_id", "customer_id", "id"),
        UniqueConstraint("shop_id", "occurred_at_us"),
        Index("ix_entries_customer_order", "shop_id", "customer_id", "occurred_at_us"),
        Index(
            "uq_entries_opening",
            "shop_id",
            "customer_id",
            unique=True,
            sqlite_where=text("kind = 'opening'"),
        ),
        Index(
            "ix_entries_cash_day",
            "shop_id",
            "business_date",
            sqlite_where=text("kind = 'cash_sales'"),
        ),
        CheckConstraint(
            "(kind IN ('opening','credit_sale','collection','debit_adjustment','credit_adjustment') "
            "AND customer_id IS NOT NULL) OR "
            "(kind IN ('cash_sales','expense') AND customer_id IS NULL)",
            name="ck_entry_kind_owner",
        ),
        CheckConstraint(
            "typeof(amount_paisa) = 'integer' AND amount_paisa BETWEEN 0 AND 100000000 "
            "AND (amount_paisa > 0 OR kind = 'cash_sales')",
            name="ck_entry_amount",
        ),
        CheckConstraint(
            "(kind = 'expense' AND category IS NOT NULL AND category IN "
            "('transport','rent','utilities','wages','repairs','supplies','other')) "
            "OR (kind <> 'expense' AND category IS NULL)",
            name="ck_entry_category",
        ),
        CheckConstraint(
            "posted_at_us >= 0 AND occurred_at_us >= posted_at_us", name="ck_entry_time"
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    customer_id: Mapped[UUID | None] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(20))
    amount_paisa: Mapped[int] = mapped_column(BigInteger)
    category: Mapped[str | None] = mapped_column(String(12))
    note: Mapped[str | None] = mapped_column(String(200))
    business_date: Mapped[date] = mapped_column(Date)
    occurred_at_us: Mapped[int] = mapped_column(BigInteger)
    posted_at_us: Mapped[int] = mapped_column(BigInteger)


class CustomerWriteoff(Base):
    __tablename__ = "customer_writeoffs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "customer_id", "entry_id"],
            ["entries.shop_id", "entries.customer_id", "entries.id"],
        ),
        CheckConstraint("customer_version >= 1", name="ck_customer_writeoff_version"),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    entry_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    customer_id: Mapped[UUID] = mapped_column(Uuid)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    customer_version: Mapped[int]


class CustomerAllocation(Base):
    __tablename__ = "customer_allocations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "customer_id", "source_id"],
            ["entries.shop_id", "entries.customer_id", "entries.id"],
        ),
        ForeignKeyConstraint(
            ["shop_id", "customer_id", "obligation_id"],
            ["entries.shop_id", "entries.customer_id", "entries.id"],
        ),
        Index("ix_allocations_obligation", "shop_id", "customer_id", "obligation_id"),
        CheckConstraint(
            "source_id <> obligation_id AND typeof(amount_paisa) = 'integer' "
            "AND amount_paisa BETWEEN 1 AND 100000000",
            name="ck_customer_allocation",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    customer_id: Mapped[UUID] = mapped_column(Uuid)
    source_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    obligation_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    amount_paisa: Mapped[int] = mapped_column(BigInteger)


class LedgerWriteReceipt(Base):
    __tablename__ = "ledger_write_receipts"
    __table_args__ = (
        CheckConstraint(
            "length(fingerprint) = 64 AND status_code IN (200, 201)", name="ck_ledger_receipt"
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    key: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    status_code: Mapped[int]
    response_body: Mapped[dict] = mapped_column(JSON)


class CustomerIdentityRevision(Base):
    __tablename__ = "customer_identity_revisions"
    __table_args__ = (
        ForeignKeyConstraint(["shop_id", "customer_id"], ["customers.shop_id", "customers.id"]),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    customer_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    before: Mapped[dict] = mapped_column(JSON)
    after: Mapped[dict] = mapped_column(JSON)
    posted_at_us: Mapped[int] = mapped_column(BigInteger)


class CorrectionPlan(Base):
    __tablename__ = "correction_plans"
    __table_args__ = (
        CheckConstraint("length(plan_hash) = 64 AND created_at_us >= 0", name="ck_correction_plan"),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    plan_hash: Mapped[str] = mapped_column(String(64))
    request_body: Mapped[dict] = mapped_column(JSON)
    impact: Mapped[dict] = mapped_column(JSON)
    created_at_us: Mapped[int] = mapped_column(BigInteger)


class CorrectionGroup(Base):
    __tablename__ = "correction_groups"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "plan_id"], ["correction_plans.shop_id", "correction_plans.id"]
        ),
        UniqueConstraint("shop_id", "plan_id"),
        CheckConstraint(
            "posted_at_us >= 0 AND length(reason) BETWEEN 3 AND 200", name="ck_correction_group"
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    plan_id: Mapped[UUID | None] = mapped_column(Uuid)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(200))
    impact: Mapped[dict] = mapped_column(JSON)
    posted_at_us: Mapped[int] = mapped_column(BigInteger)


class EntryRevision(Base):
    __tablename__ = "entry_revisions"
    __table_args__ = (
        ForeignKeyConstraint(["shop_id", "entry_id"], ["entries.shop_id", "entries.id"]),
        ForeignKeyConstraint(
            ["shop_id", "group_id"], ["correction_groups.shop_id", "correction_groups.id"]
        ),
        CheckConstraint(
            "version >= 2 AND typeof(amount_paisa) = 'integer' "
            "AND amount_paisa BETWEEN 0 AND 100000000 AND (NOT voided OR amount_paisa = 0)",
            name="ck_entry_revision",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    entry_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[UUID] = mapped_column(Uuid)
    amount_paisa: Mapped[int] = mapped_column(BigInteger)
    voided: Mapped[bool] = mapped_column(Boolean(create_constraint=True))


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("shop_id", "sku_key"),
        UniqueConstraint("shop_id", "barcode"),
        Index("ix_products_shop_name", "shop_id", "search_name", "id"),
        CheckConstraint(
            "length(name) BETWEEN 1 AND 100 AND version >= 1", name="ck_product_fields"
        ),
        CheckConstraint(
            "selling_price_paisa IS NULL OR "
            "(typeof(selling_price_paisa) = 'integer' AND selling_price_paisa >= 0)",
            name="ck_product_price",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(100))
    search_name: Mapped[str] = mapped_column(Text)
    sku: Mapped[str | None] = mapped_column(String(64))
    sku_key: Mapped[str | None] = mapped_column(Text)
    barcode: Mapped[str | None] = mapped_column(String(64))
    selling_price_paisa: Mapped[int | None] = mapped_column(BigInteger)
    version: Mapped[int] = mapped_column(default=1)
    archived: Mapped[bool] = mapped_column(Boolean(create_constraint=True), default=False)


class ProductUnitVersion(Base):
    __tablename__ = "product_unit_versions"
    __table_args__ = (
        ForeignKeyConstraint(["shop_id", "product_id"], ["products.shop_id", "products.id"]),
        CheckConstraint(
            "version >= 1 AND typeof(precision) = 'integer' AND precision BETWEEN 0 AND 3 "
            "AND length(base_unit) BETWEEN 1 AND 32 "
            "AND typeof(unit_count) = 'integer' AND unit_count BETWEEN 0 AND 30",
            name="ck_product_unit_version",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    product_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    base_unit: Mapped[str] = mapped_column(String(32))
    precision: Mapped[int]
    unit_count: Mapped[int]


class ProductUnit(Base):
    __tablename__ = "product_units"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "product_id", "unit_version"],
            [
                "product_unit_versions.shop_id",
                "product_unit_versions.product_id",
                "product_unit_versions.version",
            ],
        ),
        CheckConstraint(
            "length(name) BETWEEN 1 AND 32 AND typeof(base_quantity_milli) = 'integer' "
            "AND base_quantity_milli > 0",
            name="ck_product_unit_fields",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    product_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    unit_version: Mapped[int] = mapped_column(primary_key=True)
    unit_key: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(String(32))
    base_quantity_milli: Mapped[int] = mapped_column(BigInteger)


class ProductReorderRevision(Base):
    __tablename__ = "product_reorder_revisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "product_id", "unit_version"],
            [
                "product_unit_versions.shop_id",
                "product_unit_versions.product_id",
                "product_unit_versions.version",
            ],
        ),
        CheckConstraint(
            "version >= 1 AND lead_time_days BETWEEN 0 AND 366 AND target_cover_days BETWEEN 0 AND 366 "
            "AND review_interval_days BETWEEN 0 AND 366",
            name="ck_reorder_revision_days",
        ),
        CheckConstraint(
            "typeof(safety_stock_milli) = 'integer' AND safety_stock_milli >= 0 "
            "AND typeof(minimum_order_milli) = 'integer' AND minimum_order_milli >= 0 "
            "AND typeof(pack_milli) = 'integer' AND pack_milli > 0",
            name="ck_reorder_revision_quantities",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    product_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    unit_version: Mapped[int]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    lead_time_days: Mapped[int]
    target_cover_days: Mapped[int]
    review_interval_days: Mapped[int]
    safety_stock_milli: Mapped[int] = mapped_column(BigInteger)
    minimum_order_milli: Mapped[int] = mapped_column(BigInteger)
    pack_milli: Mapped[int] = mapped_column(BigInteger)
    updated_at_us: Mapped[int] = mapped_column(BigInteger)


class StockAlertEpisode(Base):
    __tablename__ = "stock_alert_episodes"
    __table_args__ = (
        ForeignKeyConstraint(["shop_id", "product_id"], ["products.shop_id", "products.id"]),
        Index(
            "uq_active_stock_alert_product_kind",
            "shop_id",
            "product_id",
            "kind",
            unique=True,
            sqlite_where=text("resolved_at_us IS NULL"),
        ),
        CheckConstraint(
            "kind IN ('stockout', 'projected_shortage') AND version >= 1 "
            "AND last_checked_at_us >= opened_at_us",
            name="ck_stock_alert_episode_state",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    product_id: Mapped[UUID] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(18))
    version: Mapped[int]
    has_current_evidence: Mapped[bool] = mapped_column(Boolean(create_constraint=True))
    opened_at_us: Mapped[int] = mapped_column(BigInteger)
    last_checked_at_us: Mapped[int] = mapped_column(BigInteger)
    resolved_at_us: Mapped[int | None] = mapped_column(BigInteger)
    read_at_us: Mapped[int | None] = mapped_column(BigInteger)
    dismissed_at_us: Mapped[int | None] = mapped_column(BigInteger)
    snoozed_until_us: Mapped[int | None] = mapped_column(BigInteger)


class Supplier(Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        Index("ix_suppliers_shop_name", "shop_id", "search_name", "id"),
        CheckConstraint("length(name) BETWEEN 1 AND 100", name="ck_supplier_name"),
        CheckConstraint(
            "lead_time_days IS NULL OR (typeof(lead_time_days) = 'integer' AND lead_time_days >= 0)",
            name="ck_supplier_lead_time",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(100))
    search_name: Mapped[str] = mapped_column(Text)
    label: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(16))
    terms: Mapped[str | None] = mapped_column(String(200))
    lead_time_days: Mapped[int | None]


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        ForeignKeyConstraint(["shop_id", "supplier_id"], ["suppliers.shop_id", "suppliers.id"]),
        UniqueConstraint("shop_id", "id", "supplier_id"),
        CheckConstraint("version >= 1 AND created_at_us >= 0", name="ck_purchase_order"),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    supplier_id: Mapped[UUID] = mapped_column(Uuid)
    expected_receipt_date: Mapped[date | None] = mapped_column(Date)
    created_at_us: Mapped[int] = mapped_column(BigInteger)
    version: Mapped[int] = mapped_column(default=1)


class PurchaseOrderLine(Base):
    __tablename__ = "purchase_order_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "order_id"], ["purchase_orders.shop_id", "purchase_orders.id"]
        ),
        ForeignKeyConstraint(
            ["shop_id", "product_id", "unit_version"],
            [
                "product_unit_versions.shop_id",
                "product_unit_versions.product_id",
                "product_unit_versions.version",
            ],
        ),
        UniqueConstraint("shop_id", "order_id", "id", "product_id"),
        UniqueConstraint("shop_id", "order_id", "position"),
        Index("ix_purchase_lines_product", "shop_id", "product_id"),
        CheckConstraint(
            "position >= 1 AND typeof(base_quantity_milli) = 'integer' AND base_quantity_milli > 0 "
            "AND typeof(quantity_milli) = 'integer' AND quantity_milli > 0 "
            "AND typeof(factor_milli) = 'integer' AND factor_milli > 0 "
            "AND (estimated_cost_paisa IS NULL OR (typeof(estimated_cost_paisa) = 'integer' AND estimated_cost_paisa >= 0))",
            name="ck_purchase_line",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(Uuid)
    product_id: Mapped[UUID] = mapped_column(Uuid)
    position: Mapped[int]
    unit_version: Mapped[int]
    unit: Mapped[str] = mapped_column(String(32))
    quantity_milli: Mapped[int] = mapped_column(BigInteger)
    factor_milli: Mapped[int] = mapped_column(BigInteger)
    base_quantity_milli: Mapped[int] = mapped_column(BigInteger)
    estimated_cost_paisa: Mapped[int | None] = mapped_column(BigInteger)


class PurchaseInvoice(Base):
    __tablename__ = "purchase_invoices"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "order_id", "supplier_id"],
            ["purchase_orders.shop_id", "purchase_orders.id", "purchase_orders.supplier_id"],
        ),
        UniqueConstraint("shop_id", "supplier_id", "reference_key"),
        UniqueConstraint("shop_id", "order_id", "id"),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(Uuid)
    supplier_id: Mapped[UUID] = mapped_column(Uuid)
    reference: Mapped[str] = mapped_column(String(100))
    reference_key: Mapped[str] = mapped_column(Text)


class PurchaseReceipt(Base):
    __tablename__ = "purchase_receipts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "order_id", "supplier_id"],
            ["purchase_orders.shop_id", "purchase_orders.id", "purchase_orders.supplier_id"],
        ),
        ForeignKeyConstraint(
            ["shop_id", "order_id", "invoice_id"],
            ["purchase_invoices.shop_id", "purchase_invoices.order_id", "purchase_invoices.id"],
        ),
        UniqueConstraint("shop_id", "order_id", "id"),
        UniqueConstraint("shop_id", "supplier_id", "id"),
        UniqueConstraint("shop_id", "order_id", "invoice_id", "id"),
        UniqueConstraint("shop_id", "occurred_at_us"),
        Index("ix_purchase_receipts_supplier", "shop_id", "supplier_id", "occurred_at_us"),
        CheckConstraint(
            "posted_at_us >= 0 AND occurred_at_us >= posted_at_us", name="ck_purchase_receipt_time"
        ),
        CheckConstraint(
            "invoice_id IS NULL OR charges_reconciled", name="ck_purchase_receipt_invoice"
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(Uuid)
    supplier_id: Mapped[UUID] = mapped_column(Uuid)
    invoice_id: Mapped[UUID | None] = mapped_column(Uuid)
    invoice_ref: Mapped[str | None] = mapped_column(String(100))
    charges_reconciled: Mapped[bool] = mapped_column(Boolean(create_constraint=True))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    business_date: Mapped[date] = mapped_column(Date)
    posted_at_us: Mapped[int] = mapped_column(BigInteger)
    occurred_at_us: Mapped[int] = mapped_column(BigInteger)


class ReceivingReview(Base):
    __tablename__ = "receiving_reviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "order_id", "receipt_id"],
            ["purchase_receipts.shop_id", "purchase_receipts.order_id", "purchase_receipts.id"],
        ),
        ForeignKeyConstraint(
            ["shop_id", "order_id", "previous_id"],
            ["receiving_reviews.shop_id", "receiving_reviews.order_id", "receiving_reviews.id"],
        ),
        UniqueConstraint("shop_id", "order_id", "id"),
        UniqueConstraint("shop_id", "order_id", "receipt_id", "id"),
        UniqueConstraint("shop_id", "previous_id"),
        CheckConstraint(
            "(reason IS NULL AND accepted = 1) OR (reason IS NOT NULL AND accepted = 0)",
            name="ck_receiving_review_status",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(Uuid)
    receipt_id: Mapped[UUID] = mapped_column(Uuid)
    previous_id: Mapped[UUID | None] = mapped_column(Uuid)
    candidate: Mapped[dict] = mapped_column(JSON)
    reason: Mapped[str | None] = mapped_column(String(40))
    accepted: Mapped[bool] = mapped_column(Boolean(create_constraint=True))


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "order_id", "invoice_id", "receipt_id"],
            [
                "purchase_receipts.shop_id",
                "purchase_receipts.order_id",
                "purchase_receipts.invoice_id",
                "purchase_receipts.id",
            ],
        ),
        ForeignKeyConstraint(
            ["shop_id", "order_id", "order_line_id", "product_id"],
            [
                "purchase_order_lines.shop_id",
                "purchase_order_lines.order_id",
                "purchase_order_lines.id",
                "purchase_order_lines.product_id",
            ],
        ),
        ForeignKeyConstraint(
            ["shop_id", "order_id", "receipt_id", "review_id"],
            [
                "receiving_reviews.shop_id",
                "receiving_reviews.order_id",
                "receiving_reviews.receipt_id",
                "receiving_reviews.id",
            ],
        ),
        UniqueConstraint("shop_id", "invoice_id", "invoice_line_key"),
        UniqueConstraint("shop_id", "review_id"),
        Index("ix_inventory_shop_product", "shop_id", "product_id"),
        Index("ix_inventory_shop_order_line", "shop_id", "order_line_id"),
        Index("ix_inventory_shop_receipt", "shop_id", "receipt_id"),
        CheckConstraint(
            "typeof(quantity_milli) = 'integer' AND quantity_milli > 0 "
            "AND typeof(cost_paisa) = 'integer' AND cost_paisa >= 0",
            name="ck_inventory_receipt_effect",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(Uuid)
    order_line_id: Mapped[UUID] = mapped_column(Uuid)
    invoice_id: Mapped[UUID] = mapped_column(Uuid)
    invoice_line_key: Mapped[str] = mapped_column(Text)
    receipt_id: Mapped[UUID] = mapped_column(Uuid)
    review_id: Mapped[UUID] = mapped_column(Uuid)
    product_id: Mapped[UUID] = mapped_column(Uuid)
    quantity_milli: Mapped[int] = mapped_column(BigInteger)
    cost_paisa: Mapped[int] = mapped_column(BigInteger)


class SupplierPayment(Base):
    __tablename__ = "supplier_payments"
    __table_args__ = (
        ForeignKeyConstraint(["shop_id", "supplier_id"], ["suppliers.shop_id", "suppliers.id"]),
        UniqueConstraint("shop_id", "supplier_id", "id"),
        UniqueConstraint("shop_id", "occurred_at_us"),
        Index("ix_supplier_payments_supplier", "shop_id", "supplier_id", "occurred_at_us"),
        CheckConstraint(
            "typeof(amount_paisa) = 'integer' AND amount_paisa > 0",
            name="ck_supplier_payment_amount",
        ),
        CheckConstraint(
            "method IN ('cash','bkash','nagad','bank')", name="ck_supplier_payment_method"
        ),
        CheckConstraint(
            "posted_at_us >= 0 AND occurred_at_us >= posted_at_us", name="ck_supplier_payment_time"
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    supplier_id: Mapped[UUID] = mapped_column(Uuid)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    amount_paisa: Mapped[int] = mapped_column(BigInteger)
    method: Mapped[str] = mapped_column(String(8))
    business_date: Mapped[date] = mapped_column(Date)
    posted_at_us: Mapped[int] = mapped_column(BigInteger)
    occurred_at_us: Mapped[int] = mapped_column(BigInteger)


class SupplierPaymentAllocation(Base):
    __tablename__ = "supplier_payment_allocations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "supplier_id", "payment_id"],
            ["supplier_payments.shop_id", "supplier_payments.supplier_id", "supplier_payments.id"],
        ),
        ForeignKeyConstraint(
            ["shop_id", "supplier_id", "receipt_id"],
            ["purchase_receipts.shop_id", "purchase_receipts.supplier_id", "purchase_receipts.id"],
        ),
        Index("ix_payment_allocations_receipt", "shop_id", "receipt_id"),
        CheckConstraint(
            "typeof(amount_paisa) = 'integer' AND amount_paisa > 0", name="ck_supplier_allocation"
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    payment_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    receipt_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    supplier_id: Mapped[UUID] = mapped_column(Uuid)
    amount_paisa: Mapped[int] = mapped_column(BigInteger)


class SalesModeActivation(Base):
    __tablename__ = "sales_mode_activations"
    __table_args__ = (
        CheckConstraint("version = 2 AND activated_at_us >= 0", name="ck_sales_mode"),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    effective_business_date: Mapped[date] = mapped_column(Date)
    activated_at_us: Mapped[int] = mapped_column(BigInteger)
    version: Mapped[int] = mapped_column(default=2)


class SaleInvoice(Base):
    __tablename__ = "sale_invoices"
    __table_args__ = (
        ForeignKeyConstraint(["shop_id", "customer_id"], ["customers.shop_id", "customers.id"]),
        ForeignKeyConstraint(
            ["shop_id", "customer_id", "due_entry_id"],
            ["entries.shop_id", "entries.customer_id", "entries.id"],
        ),
        UniqueConstraint("shop_id", "due_entry_id"),
        UniqueConstraint("shop_id", "occurred_at_us"),
        Index("ix_sale_invoices_business_day", "shop_id", "business_date"),
        CheckConstraint(
            "typeof(gross_paisa) = 'integer' AND gross_paisa BETWEEN 1 AND 100000000 "
            "AND typeof(discount_paisa) = 'integer' AND discount_paisa >= 0 "
            "AND typeof(total_paisa) = 'integer' AND total_paisa = gross_paisa - discount_paisa AND total_paisa > 0 "
            "AND typeof(paid_paisa) = 'integer' AND paid_paisa >= 0 "
            "AND typeof(due_paisa) = 'integer' AND due_paisa = total_paisa - paid_paisa AND due_paisa >= 0 "
            "AND ((due_paisa = 0 AND due_entry_id IS NULL) "
            "OR (due_paisa > 0 AND due_entry_id IS NOT NULL AND customer_id IS NOT NULL))",
            name="ck_sale_invoice_amounts",
        ),
        CheckConstraint(
            "posted_at_us >= 0 AND occurred_at_us >= posted_at_us", name="ck_sale_invoice_time"
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    customer_id: Mapped[UUID | None] = mapped_column(Uuid)
    due_entry_id: Mapped[UUID | None] = mapped_column(Uuid)
    gross_paisa: Mapped[int] = mapped_column(BigInteger)
    discount_paisa: Mapped[int] = mapped_column(BigInteger)
    total_paisa: Mapped[int] = mapped_column(BigInteger)
    paid_paisa: Mapped[int] = mapped_column(BigInteger)
    due_paisa: Mapped[int] = mapped_column(BigInteger)
    business_date: Mapped[date] = mapped_column(Date)
    posted_at_us: Mapped[int] = mapped_column(BigInteger)
    occurred_at_us: Mapped[int] = mapped_column(BigInteger)


class SaleLine(Base):
    __tablename__ = "sale_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "invoice_id"], ["sale_invoices.shop_id", "sale_invoices.id"]
        ),
        ForeignKeyConstraint(
            ["shop_id", "product_id", "unit_version"],
            [
                "product_unit_versions.shop_id",
                "product_unit_versions.product_id",
                "product_unit_versions.version",
            ],
        ),
        UniqueConstraint("shop_id", "invoice_id", "position"),
        Index("ix_sale_lines_product", "shop_id", "product_id"),
        CheckConstraint(
            "position >= 1 AND typeof(quantity_milli) = 'integer' AND quantity_milli > 0 "
            "AND typeof(base_quantity_milli) = 'integer' AND base_quantity_milli > 0 "
            "AND typeof(factor_milli) = 'integer' AND factor_milli > 0 "
            "AND typeof(unit_price_paisa) = 'integer' AND unit_price_paisa >= 0 "
            "AND typeof(gross_paisa) = 'integer' AND gross_paisa >= 0 "
            "AND typeof(discount_paisa) = 'integer' AND discount_paisa >= 0 "
            "AND typeof(net_paisa) = 'integer' AND net_paisa = gross_paisa - discount_paisa AND net_paisa >= 0 "
            "AND typeof(cost_paisa) = 'integer' AND cost_paisa >= 0",
            name="ck_sale_line",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    invoice_id: Mapped[UUID] = mapped_column(Uuid)
    product_id: Mapped[UUID] = mapped_column(Uuid)
    position: Mapped[int]
    unit_version: Mapped[int]
    unit: Mapped[str] = mapped_column(String(32))
    quantity_milli: Mapped[int] = mapped_column(BigInteger)
    factor_milli: Mapped[int] = mapped_column(BigInteger)
    base_quantity_milli: Mapped[int] = mapped_column(BigInteger)
    unit_price_paisa: Mapped[int] = mapped_column(BigInteger)
    gross_paisa: Mapped[int] = mapped_column(BigInteger)
    discount_paisa: Mapped[int] = mapped_column(BigInteger)
    net_paisa: Mapped[int] = mapped_column(BigInteger)
    cost_paisa: Mapped[int] = mapped_column(BigInteger)
    unknown_quantity_milli: Mapped[int] = mapped_column(BigInteger, server_default="0")


class SaleTender(Base):
    __tablename__ = "sale_tenders"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "invoice_id"], ["sale_invoices.shop_id", "sale_invoices.id"]
        ),
        CheckConstraint("method IN ('cash','bkash','nagad','bank')", name="ck_sale_tender_method"),
        CheckConstraint(
            "typeof(amount_paisa) = 'integer' AND amount_paisa > 0", name="ck_sale_tender_amount"
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    invoice_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    method: Mapped[str] = mapped_column(String(8), primary_key=True)
    amount_paisa: Mapped[int] = mapped_column(BigInteger)


class SaleChange(Base):
    __tablename__ = "sale_changes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "invoice_id"], ["sale_invoices.shop_id", "sale_invoices.id"]
        ),
        ForeignKeyConstraint(
            ["shop_id", "customer_id", "ledger_entry_id"],
            ["entries.shop_id", "entries.customer_id", "entries.id"],
        ),
        UniqueConstraint("shop_id", "invoice_id", "version"),
        UniqueConstraint("shop_id", "invoice_id", "id"),
        UniqueConstraint("shop_id", "ledger_entry_id"),
        UniqueConstraint("shop_id", "occurred_at_us"),
        Index("ix_sale_changes_day", "shop_id", "business_date"),
        CheckConstraint(
            "kind IN ('return','adjustment') AND version > 1", name="ck_sale_change_kind"
        ),
        CheckConstraint(
            "typeof(revenue_delta_paisa) = 'integer' AND typeof(tender_delta_paisa) = 'integer' "
            "AND (kind <> 'return' OR revenue_delta_paisa <= 0) "
            "AND ((tender_delta_paisa = 0 AND method IS NULL) "
            "OR (tender_delta_paisa <> 0 AND method IS NOT NULL AND method IN ('cash','bkash','nagad','bank'))) "
            "AND ((ledger_entry_id IS NULL AND revenue_delta_paisa = tender_delta_paisa) "
            "OR (ledger_entry_id IS NOT NULL AND customer_id IS NOT NULL AND revenue_delta_paisa <> tender_delta_paisa))",
            name="ck_sale_change_amount",
        ),
        CheckConstraint(
            "posted_at_us >= 0 AND occurred_at_us >= posted_at_us", name="ck_sale_change_time"
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    invoice_id: Mapped[UUID] = mapped_column(Uuid)
    customer_id: Mapped[UUID | None] = mapped_column(Uuid)
    ledger_entry_id: Mapped[UUID | None] = mapped_column(Uuid)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    version: Mapped[int]
    kind: Mapped[str] = mapped_column(String(12))
    reason: Mapped[str] = mapped_column(String(200))
    revenue_delta_paisa: Mapped[int] = mapped_column(BigInteger)
    tender_delta_paisa: Mapped[int] = mapped_column(BigInteger)
    method: Mapped[str | None] = mapped_column(String(8))
    business_date: Mapped[date] = mapped_column(Date)
    posted_at_us: Mapped[int] = mapped_column(BigInteger)
    occurred_at_us: Mapped[int] = mapped_column(BigInteger)


class SaleReturnLine(Base):
    __tablename__ = "sale_return_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "invoice_id", "change_id"],
            ["sale_changes.shop_id", "sale_changes.invoice_id", "sale_changes.id"],
        ),
        ForeignKeyConstraint(["shop_id", "sale_line_id"], ["sale_lines.shop_id", "sale_lines.id"]),
        Index("ix_sale_returns_line", "shop_id", "sale_line_id"),
        CheckConstraint(
            "condition IN ('sellable','damaged') AND typeof(base_quantity_milli) = 'integer' "
            "AND base_quantity_milli > 0 AND typeof(value_paisa) = 'integer' AND value_paisa >= 0 "
            "AND typeof(cost_paisa) = 'integer' AND cost_paisa >= 0",
            name="ck_sale_return_line",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    change_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    sale_line_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    invoice_id: Mapped[UUID] = mapped_column(Uuid)
    condition: Mapped[str] = mapped_column(String(8))
    base_quantity_milli: Mapped[int] = mapped_column(BigInteger)
    value_paisa: Mapped[int] = mapped_column(BigInteger)
    cost_paisa: Mapped[int] = mapped_column(BigInteger)
    unknown_quantity_milli: Mapped[int] = mapped_column(BigInteger, server_default="0")


class SalePriceRevisionLine(Base):
    __tablename__ = "sale_price_revision_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "invoice_id", "change_id"],
            ["sale_changes.shop_id", "sale_changes.invoice_id", "sale_changes.id"],
        ),
        ForeignKeyConstraint(["shop_id", "sale_line_id"], ["sale_lines.shop_id", "sale_lines.id"]),
        CheckConstraint(
            "typeof(unit_price_paisa) = 'integer' AND unit_price_paisa >= 0 "
            "AND typeof(gross_paisa) = 'integer' AND gross_paisa >= 0 "
            "AND typeof(discount_paisa) = 'integer' AND discount_paisa BETWEEN 0 AND gross_paisa",
            name="ck_sale_price_revision_line",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    change_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    sale_line_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    invoice_id: Mapped[UUID] = mapped_column(Uuid)
    unit_price_paisa: Mapped[int] = mapped_column(BigInteger)
    gross_paisa: Mapped[int] = mapped_column(BigInteger)
    discount_paisa: Mapped[int] = mapped_column(BigInteger)


class SupplierReturn(Base):
    __tablename__ = "supplier_returns"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "supplier_id", "receipt_id"],
            ["purchase_receipts.shop_id", "purchase_receipts.supplier_id", "purchase_receipts.id"],
        ),
        UniqueConstraint("shop_id", "occurred_at_us"),
        Index("ix_supplier_returns_receipt", "shop_id", "receipt_id"),
        Index("ix_supplier_returns_supplier", "shop_id", "supplier_id", "occurred_at_us"),
        CheckConstraint(
            "version > 1 AND typeof(payable_credit_paisa) = 'integer' AND payable_credit_paisa >= 0 "
            "AND typeof(refund_paisa) = 'integer' AND refund_paisa >= 0 "
            "AND ((refund_paisa = 0 AND method IS NULL) "
            "OR (refund_paisa > 0 AND method IS NOT NULL AND method IN ('cash','bkash','nagad','bank')))",
            name="ck_supplier_return_amount",
        ),
        CheckConstraint(
            "posted_at_us >= 0 AND occurred_at_us >= posted_at_us", name="ck_supplier_return_time"
        ),
        UniqueConstraint("shop_id", "receipt_id", "version"),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    supplier_id: Mapped[UUID] = mapped_column(Uuid)
    receipt_id: Mapped[UUID] = mapped_column(Uuid)
    version: Mapped[int]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(200))
    payable_credit_paisa: Mapped[int] = mapped_column(BigInteger)
    refund_paisa: Mapped[int] = mapped_column(BigInteger)
    method: Mapped[str | None] = mapped_column(String(8))
    business_date: Mapped[date] = mapped_column(Date)
    posted_at_us: Mapped[int] = mapped_column(BigInteger)
    occurred_at_us: Mapped[int] = mapped_column(BigInteger)


class SupplierReturnLine(Base):
    __tablename__ = "supplier_return_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "return_id"], ["supplier_returns.shop_id", "supplier_returns.id"]
        ),
        ForeignKeyConstraint(
            ["shop_id", "movement_id"], ["inventory_movements.shop_id", "inventory_movements.id"]
        ),
        Index("ix_supplier_return_movement", "shop_id", "movement_id"),
        CheckConstraint(
            "typeof(base_quantity_milli) = 'integer' AND base_quantity_milli > 0 "
            "AND typeof(value_paisa) = 'integer' AND value_paisa >= 0 "
            "AND typeof(cost_paisa) = 'integer' AND cost_paisa >= 0",
            name="ck_supplier_return_line",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    return_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    movement_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    base_quantity_milli: Mapped[int] = mapped_column(BigInteger)
    value_paisa: Mapped[int] = mapped_column(BigInteger)
    cost_paisa: Mapped[int] = mapped_column(BigInteger)


class InventoryAdjustment(Base):
    __tablename__ = "inventory_adjustments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "product_id", "unit_version"],
            [
                "product_unit_versions.shop_id",
                "product_unit_versions.product_id",
                "product_unit_versions.version",
            ],
        ),
        UniqueConstraint("shop_id", "occurred_at_us"),
        Index("ix_stock_adjustments_product", "shop_id", "product_id", "occurred_at_us"),
        Index(
            "uq_stock_opening_product",
            "shop_id",
            "product_id",
            unique=True,
            sqlite_where=text("kind = 'opening'"),
        ),
        CheckConstraint(
            "kind IN ('opening','count','damage') AND entered_quantity_milli >= 0 "
            "AND (kind <> 'opening' OR quantity_delta_milli > 0) "
            "AND (kind <> 'damage' OR quantity_delta_milli < 0) "
            "AND ((quantity_delta_milli >= 0 AND unknown_delta_milli BETWEEN 0 AND quantity_delta_milli "
            "AND value_delta_paisa >= 0) OR (quantity_delta_milli < 0 "
            "AND unknown_delta_milli BETWEEN quantity_delta_milli AND 0 AND value_delta_paisa <= 0)) "
            "AND (quantity_delta_milli <> 0 OR value_delta_paisa = 0)",
            name="ck_inventory_adjustment_effect",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    product_id: Mapped[UUID] = mapped_column(Uuid)
    unit_version: Mapped[int]
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(8))
    unit: Mapped[str] = mapped_column(String(32))
    entered_quantity_milli: Mapped[int] = mapped_column(BigInteger)
    quantity_delta_milli: Mapped[int] = mapped_column(BigInteger)
    unknown_delta_milli: Mapped[int] = mapped_column(BigInteger)
    value_delta_paisa: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(String(200))
    business_date: Mapped[date] = mapped_column(Date)
    occurred_at_us: Mapped[int] = mapped_column(BigInteger)
    posted_at_us: Mapped[int] = mapped_column(BigInteger)


class MigrationSession(Base):
    __tablename__ = "migration_sessions"
    __table_args__ = (
        CheckConstraint(
            "source_start <= source_end AND created_at_us >= 0", name="ck_import_session_period"
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    purpose: Mapped[str] = mapped_column(String(200))
    source_start: Mapped[date] = mapped_column(Date)
    source_end: Mapped[date] = mapped_column(Date)
    created_at_us: Mapped[int] = mapped_column(BigInteger)
    version: Mapped[int] = mapped_column(server_default="1")
    canceled_at_us: Mapped[int | None] = mapped_column(BigInteger)
    cancellation_reason: Mapped[str | None] = mapped_column(String(200))


class SourceFile(Base):
    __tablename__ = "source_files"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "session_id"], ["migration_sessions.shop_id", "migration_sessions.id"]
        ),
        UniqueConstraint("shop_id", "session_id", "sha256"),
        Index("uq_source_files_session_id", "shop_id", "session_id", "id", unique=True),
        CheckConstraint(
            "size_bytes BETWEEN 1 AND 10485760 AND length(sha256) = 64 AND created_at_us >= 0 "
            "AND format IN ('pdf','png','jpeg','csv','xlsx')",
            name="ck_source_file_metadata",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(Uuid)
    filename: Mapped[str] = mapped_column(String(200))
    label: Mapped[str | None] = mapped_column(String(100))
    format: Mapped[str] = mapped_column(String(4))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    created_at_us: Mapped[int] = mapped_column(BigInteger)


class ExtractionJob(Base):
    __tablename__ = "extraction_jobs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "session_id"], ["migration_sessions.shop_id", "migration_sessions.id"]
        ),
        UniqueConstraint("shop_id", "session_id", "id"),
        UniqueConstraint("shop_id", "session_id", "fingerprint"),
        Index("ix_extraction_jobs_session", "shop_id", "session_id", "created_at_us"),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(Uuid)
    fingerprint: Mapped[str] = mapped_column(String(64))
    parser_version: Mapped[str] = mapped_column(String(32))
    created_at_us: Mapped[int] = mapped_column(BigInteger)


class ExtractionTask(Base):
    __tablename__ = "extraction_tasks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "session_id", "job_id"],
            ["extraction_jobs.shop_id", "extraction_jobs.session_id", "extraction_jobs.id"],
        ),
        ForeignKeyConstraint(
            ["shop_id", "session_id", "file_id"],
            ["source_files.shop_id", "source_files.session_id", "source_files.id"],
        ),
        UniqueConstraint("shop_id", "job_id", "file_id"),
        UniqueConstraint("shop_id", "session_id", "id"),
        Index("ix_extraction_tasks_queue", "status", "available_at_us", "lease_until_us"),
        CheckConstraint(
            "attempts BETWEEN 0 AND 3 AND record_count >= 0 AND "
            "status IN ('queued','running','succeeded','needs_ocr','failed','canceled') AND "
            "((status = 'running' AND lease_token IS NOT NULL AND lease_until_us IS NOT NULL) OR "
            "(status <> 'running' AND lease_token IS NULL AND lease_until_us IS NULL))",
            name="ck_extraction_task_state",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(Uuid)
    job_id: Mapped[UUID] = mapped_column(Uuid)
    file_id: Mapped[UUID] = mapped_column(Uuid)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    attempts: Mapped[int] = mapped_column(default=0)
    lease_token: Mapped[UUID | None] = mapped_column(Uuid)
    lease_until_us: Mapped[int | None] = mapped_column(BigInteger)
    available_at_us: Mapped[int] = mapped_column(BigInteger)
    record_count: Mapped[int] = mapped_column(default=0)
    ocr_pages: Mapped[list] = mapped_column(JSON, default=list)
    error_code: Mapped[str | None] = mapped_column(String(40))


class ExtractedEvidence(Base):
    __tablename__ = "extracted_evidence"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "session_id", "task_id"],
            ["extraction_tasks.shop_id", "extraction_tasks.session_id", "extraction_tasks.id"],
        ),
        Index("ix_extracted_evidence_session", "shop_id", "session_id", "task_id", "ordinal"),
        CheckConstraint("ordinal >= 1", name="ck_extracted_evidence_ordinal"),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    task_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    ordinal: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[UUID] = mapped_column(Uuid)
    locator: Mapped[dict] = mapped_column(JSON)
    raw: Mapped[dict] = mapped_column(JSON)


class EvidenceReviewRevision(Base):
    __tablename__ = "evidence_review_revisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "task_id", "ordinal"],
            [
                "extracted_evidence.shop_id",
                "extracted_evidence.task_id",
                "extracted_evidence.ordinal",
            ],
        ),
        CheckConstraint(
            "version >= 2 AND status IN ('unreviewed', 'eligible', 'archived')",
            name="ck_evidence_review_revision",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    task_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    ordinal: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(10))
    candidate: Mapped[dict | None] = mapped_column(JSON)
    reason: Mapped[str] = mapped_column(String(200))
    created_at_us: Mapped[int] = mapped_column(BigInteger)


class OpeningImportPlan(Base):
    __tablename__ = "opening_import_plans"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "session_id"], ["migration_sessions.shop_id", "migration_sessions.id"]
        ),
        Index("ix_opening_import_plans_session", "shop_id", "session_id"),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(Uuid)
    plan_hash: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at_us: Mapped[int] = mapped_column(BigInteger)


class OpeningPlanApproval(Base):
    __tablename__ = "opening_plan_approvals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "plan_id"], ["opening_import_plans.shop_id", "opening_import_plans.id"]
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    plan_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    plan_hash: Mapped[str] = mapped_column(String(64))
    approved_at_us: Mapped[int] = mapped_column(BigInteger)


class OpeningImportBatch(Base):
    __tablename__ = "opening_import_batches"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "plan_id"],
            ["opening_plan_approvals.shop_id", "opening_plan_approvals.plan_id"],
        ),
        ForeignKeyConstraint(["shop_id", "customer_id"], ["customers.shop_id", "customers.id"]),
        ForeignKeyConstraint(
            ["shop_id", "customer_id", "entry_id"],
            ["entries.shop_id", "entries.customer_id", "entries.id"],
        ),
        UniqueConstraint("shop_id", "entry_id"),
        CheckConstraint(
            "(status = 'posted' AND entry_id IS NOT NULL AND error_code IS NULL) OR "
            "(status IN ('queued', 'failed', 'canceled') AND entry_id IS NULL)",
            name="ck_opening_import_batch_state",
        ),
        Index("ix_opening_import_batch_queue", "status", "available_at_us"),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    plan_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    customer_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    status: Mapped[str] = mapped_column(String(8))
    available_at_us: Mapped[int] = mapped_column(BigInteger)
    entry_id: Mapped[UUID | None] = mapped_column(Uuid)
    error_code: Mapped[str | None] = mapped_column(String(40))


class AccountExport(Base):
    __tablename__ = "account_exports"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'ready', 'failed', 'expired') "
            "AND attempts BETWEEN 0 AND 3",
            name="ck_account_export_status",
        ),
        Index("ix_account_export_queue", "status", "available_at_us", "lease_until_us"),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(7))
    requested_at_us: Mapped[int] = mapped_column(BigInteger)
    available_at_us: Mapped[int] = mapped_column(BigInteger)
    attempts: Mapped[int] = mapped_column(default=0)
    lease_token: Mapped[UUID | None] = mapped_column(Uuid)
    lease_until_us: Mapped[int | None] = mapped_column(BigInteger)
    artifact_token: Mapped[UUID | None] = mapped_column(Uuid)
    completed_at_us: Mapped[int | None] = mapped_column(BigInteger)
    expires_at_us: Mapped[int | None] = mapped_column(BigInteger)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String(64))
    error_code: Mapped[str | None] = mapped_column(String(40))


class AccountExportDownload(Base):
    __tablename__ = "account_export_downloads"
    __table_args__ = (
        ForeignKeyConstraint(
            ["shop_id", "export_id"], ["account_exports.shop_id", "account_exports.id"]
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    export_id: Mapped[UUID] = mapped_column(Uuid)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    authorized_at_us: Mapped[int] = mapped_column(BigInteger)


class PrivacyRequest(Base):
    __tablename__ = "privacy_requests"
    __table_args__ = (
        CheckConstraint(
            "request_type IN ('access', 'correction', 'erasure') AND submitted_at_us >= 0 "
            "AND (details IS NULL OR length(details) BETWEEN 1 AND 500)",
            name="ck_privacy_request_intake",
        ),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shops.id"), primary_key=True)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    request_type: Mapped[str] = mapped_column(String(10))
    details: Mapped[str | None] = mapped_column(String(500))
    submitted_at_us: Mapped[int] = mapped_column(BigInteger)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    __table_args__ = (
        CheckConstraint("length(token_digest) = 64", name="ck_auth_sessions_digest"),
        CheckConstraint("created_at_us >= 0", name="ck_auth_sessions_created"),
        CheckConstraint("expires_at_us > created_at_us", name="ck_auth_sessions_expiry"),
        CheckConstraint(
            "revoked_at_us IS NULL OR revoked_at_us >= created_at_us",
            name="ck_auth_sessions_revoked_time",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    created_at_us: Mapped[int] = mapped_column(BigInteger)
    expires_at_us: Mapped[int] = mapped_column(BigInteger)
    revoked_at_us: Mapped[int | None] = mapped_column(BigInteger)


class PasswordReset(Base):
    __tablename__ = "password_resets"
    __table_args__ = (
        CheckConstraint("length(token_digest) = 64", name="ck_reset_digest"),
        CheckConstraint(
            "created_at_us >= 0 AND expires_at_us > created_at_us", name="ck_reset_time"
        ),
    )

    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), primary_key=True)
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    created_at_us: Mapped[int] = mapped_column(BigInteger)
    expires_at_us: Mapped[int] = mapped_column(BigInteger, index=True)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (
        CheckConstraint("length(token_digest) = 64", name="ck_refresh_digest"),
        CheckConstraint("expires_at_us > 0", name="ck_refresh_expiry"),
    )

    token_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("auth_sessions.id"), index=True)
    expires_at_us: Mapped[int] = mapped_column(BigInteger, index=True)
    consumed: Mapped[bool] = mapped_column(Boolean(create_constraint=True), default=False)


class PendingSignup(Base):
    """A request is not an account until both password and email proof are verified."""

    __tablename__ = "pending_signups"
    __table_args__ = (
        CheckConstraint("length(password_hash) > 0", name="ck_pending_password_hash"),
        CheckConstraint("length(token_digest) = 64", name="ck_pending_token_digest"),
        CheckConstraint("created_at_us >= 0", name="ck_pending_created"),
        CheckConstraint("expires_at_us > created_at_us", name="ck_pending_expiry"),
    )

    email: Mapped[str] = mapped_column(String(254), primary_key=True)
    password_hash: Mapped[str] = mapped_column(Text)
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    created_at_us: Mapped[int] = mapped_column(BigInteger)
    expires_at_us: Mapped[int] = mapped_column(BigInteger)


class AuthRateLimit(Base):
    """Persistent bounded windows shared by every API process; no raw IP/email."""

    __tablename__ = "auth_rate_limits"
    __table_args__ = (
        CheckConstraint("length(key_digest) = 64", name="ck_auth_rate_key"),
        CheckConstraint("attempts > 0", name="ck_auth_rate_attempts"),
        CheckConstraint("window_start_us >= 0", name="ck_auth_rate_start"),
        CheckConstraint("expires_at_us > window_start_us", name="ck_auth_rate_expiry"),
    )

    key_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_start_us: Mapped[int] = mapped_column(BigInteger)
    expires_at_us: Mapped[int] = mapped_column(BigInteger, index=True)
    attempts: Mapped[int] = mapped_column(BigInteger)
