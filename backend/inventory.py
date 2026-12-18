"""Shared exact unit conversion, inventory position and stock posting order."""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from ledger import LedgerError, next_posting_time
from schemas import MAX_BALANCE_PAISA, ProductView
from sqlalchemy import case, literal, select, union_all
from sqlalchemy.orm import Session
from table import (
    InventoryAdjustment,
    InventoryMovement,
    PurchaseReceipt,
    SaleChange,
    SaleInvoice,
    SaleLine,
    SaleReturnLine,
    SupplierPayment,
    SupplierReturn,
    SupplierReturnLine,
)


def quantity_as_text(milli: int) -> str:
    return format(Decimal(milli).scaleb(-3).normalize(), "f")


def quantity_as_milli(quantity: str) -> int:
    return int(Decimal(quantity) * 1000)


def converted_quantity(quantity_milli: int, factor_milli: int, precision: int) -> int | None:
    base_milli, remainder = divmod(quantity_milli * factor_milli, 1000)
    if remainder or not 0 < base_milli <= MAX_BALANCE_PAISA or base_milli % 10 ** (3 - precision):
        return None
    return base_milli


def product_quantity(
    product: ProductView, unit_name: str, entered: str, *, allow_zero: bool = False
) -> tuple[str, int, int, int]:
    name_key = unit_name.casefold()
    if name_key == product.base_unit.casefold():
        unit, factor = product.base_unit, 1000
    else:
        alternate = next((unit for unit in product.units if unit.name.casefold() == name_key), None)
        if alternate is None:
            raise LedgerError(422, "INVALID_UNIT", "পণ্যের এককটি সঠিক নয়।")
        unit, factor = alternate.name, quantity_as_milli(alternate.base_quantity)
    quantity = quantity_as_milli(entered)
    base_quantity = (
        0
        if allow_zero and not quantity
        else converted_quantity(quantity, factor, product.precision)
    )
    if base_quantity is None:
        raise LedgerError(422, "INVALID_QUANTITY", "পণ্যের পরিমাণ মূল এককে সঠিকভাবে লেখা যায় না।")
    return unit, factor, quantity, base_quantity


def stock_effects(shop_id: UUID, product_id: UUID):
    damaged = SaleReturnLine.condition == "damaged"
    removal = InventoryAdjustment.quantity_delta_milli < 0
    return union_all(
        select(
            InventoryMovement.quantity_milli.label("quantity"),
            InventoryMovement.cost_paisa.label("value"),
            literal(0).label("unknown"),
            PurchaseReceipt.occurred_at_us.label("occurred"),
            PurchaseReceipt.business_date.label("business_date"),
            literal("purchase_receipt").label("kind"),
            PurchaseReceipt.id.label("source_id"),
            InventoryMovement.id.label("line_id"),
            literal(None).label("reason"),
            literal(0).label("loss"),
            literal(0).label("unknown_loss"),
        )
        .join(
            PurchaseReceipt,
            (PurchaseReceipt.shop_id == InventoryMovement.shop_id)
            & (PurchaseReceipt.id == InventoryMovement.receipt_id),
        )
        .where(InventoryMovement.shop_id == shop_id, InventoryMovement.product_id == product_id),
        select(
            -SaleLine.base_quantity_milli,
            -SaleLine.cost_paisa,
            -SaleLine.unknown_quantity_milli,
            SaleInvoice.occurred_at_us,
            SaleInvoice.business_date,
            literal("sale"),
            SaleInvoice.id,
            SaleLine.id,
            literal(None),
            literal(0),
            literal(0),
        )
        .join(
            SaleInvoice,
            (SaleInvoice.shop_id == SaleLine.shop_id) & (SaleInvoice.id == SaleLine.invoice_id),
        )
        .where(SaleLine.shop_id == shop_id, SaleLine.product_id == product_id),
        select(
            case((damaged, 0), else_=SaleReturnLine.base_quantity_milli),
            case((damaged, 0), else_=SaleReturnLine.cost_paisa),
            case((damaged, 0), else_=SaleReturnLine.unknown_quantity_milli),
            SaleChange.occurred_at_us,
            SaleChange.business_date,
            case((damaged, "damaged_return"), else_="sale_return"),
            SaleChange.id,
            SaleReturnLine.sale_line_id,
            SaleChange.reason,
            case((damaged, SaleReturnLine.cost_paisa), else_=0),
            case((damaged, SaleReturnLine.unknown_quantity_milli), else_=0),
        )
        .select_from(SaleReturnLine)
        .join(
            SaleLine,
            (SaleLine.shop_id == SaleReturnLine.shop_id)
            & (SaleLine.id == SaleReturnLine.sale_line_id),
        )
        .join(
            SaleChange,
            (SaleChange.shop_id == SaleReturnLine.shop_id)
            & (SaleChange.id == SaleReturnLine.change_id),
        )
        .where(SaleReturnLine.shop_id == shop_id, SaleLine.product_id == product_id),
        select(
            -SupplierReturnLine.base_quantity_milli,
            -SupplierReturnLine.cost_paisa,
            literal(0),
            SupplierReturn.occurred_at_us,
            SupplierReturn.business_date,
            literal("supplier_return"),
            SupplierReturn.id,
            SupplierReturnLine.movement_id,
            SupplierReturn.reason,
            literal(0),
            literal(0),
        )
        .select_from(SupplierReturnLine)
        .join(
            InventoryMovement,
            (InventoryMovement.shop_id == SupplierReturnLine.shop_id)
            & (InventoryMovement.id == SupplierReturnLine.movement_id),
        )
        .join(
            SupplierReturn,
            (SupplierReturn.shop_id == SupplierReturnLine.shop_id)
            & (SupplierReturn.id == SupplierReturnLine.return_id),
        )
        .where(SupplierReturnLine.shop_id == shop_id, InventoryMovement.product_id == product_id),
        select(
            InventoryAdjustment.quantity_delta_milli,
            InventoryAdjustment.value_delta_paisa,
            InventoryAdjustment.unknown_delta_milli,
            InventoryAdjustment.occurred_at_us,
            InventoryAdjustment.business_date,
            InventoryAdjustment.kind,
            InventoryAdjustment.id,
            InventoryAdjustment.id,
            InventoryAdjustment.reason,
            case((removal, -InventoryAdjustment.value_delta_paisa), else_=0),
            case((removal, -InventoryAdjustment.unknown_delta_milli), else_=0),
        ).where(
            InventoryAdjustment.shop_id == shop_id, InventoryAdjustment.product_id == product_id
        ),
    ).subquery()


@dataclass
class StockPool:
    quantity: int = 0
    value: int = 0
    unknown: int = 0
    version: int = 0
    has_movement: bool = False

    def issue(self, quantity: int, *, known_only: bool = False) -> tuple[int, int]:
        if quantity > self.quantity:
            raise LedgerError(409, "INSUFFICIENT_STOCK", "পর্যাপ্ত মজুদ নেই।")
        unknown = 0 if known_only else min(quantity, self.unknown)
        known_quantity = quantity - unknown
        known_available = self.quantity - self.unknown
        if known_quantity > known_available:
            raise LedgerError(409, "INSUFFICIENT_KNOWN_COST_STOCK", "যাচাই করা মূল্যসহ পর্যাপ্ত মজুদ নেই।")
        cost = (
            stock_issue_cost(known_available, self.value, known_quantity) if known_quantity else 0
        )
        self.quantity -= quantity
        self.unknown -= unknown
        self.value -= cost
        return cost, unknown


def stock_pool(db: Session, shop_id: UUID, product_id: UUID) -> StockPool:
    journal = stock_effects(shop_id, product_id)
    pool = StockPool()
    for quantity, value, unknown, occurred in db.execute(
        select(journal.c.quantity, journal.c.value, journal.c.unknown, journal.c.occurred)
    ):
        pool.quantity += quantity
        pool.value += value
        pool.unknown += unknown
        pool.version = max(pool.version, occurred)
        pool.has_movement |= bool(quantity)
    return pool


def stock_position(db: Session, shop_id: UUID, product_id: UUID) -> tuple[int, int]:
    pool = stock_pool(db, shop_id, product_id)
    return pool.quantity, pool.value


def stock_posting_time(db: Session, shop_id: UUID, now_us: int) -> int:
    last_events = []
    for model in (
        PurchaseReceipt,
        SupplierPayment,
        SaleInvoice,
        SaleChange,
        SupplierReturn,
        InventoryAdjustment,
    ):
        last = db.execute(
            select(model.occurred_at_us, model.posted_at_us)
            .where(model.shop_id == shop_id)
            .order_by(model.occurred_at_us.desc())
            .limit(1)
        ).one_or_none()
        if last is not None:
            last_events.append(last)
    return next_posting_time(now_us, max(last_events, default=None))


def round_half_up(numerator: int, denominator: int) -> int:
    whole, remainder = divmod(numerator, denominator)
    return whole + (2 * remainder >= denominator)


def stock_issue_cost(available: int, value: int, quantity: int) -> int:
    if quantity > available:
        raise LedgerError(409, "INSUFFICIENT_STOCK", "পর্যাপ্ত মজুদ নেই।")
    return value if quantity == available else round_half_up(value * quantity, available)


def prorated_delta(total: int, quantity: int, before: int, additional: int) -> int:
    return round_half_up(total * (before + additional), quantity) - round_half_up(
        total * before, quantity
    )
