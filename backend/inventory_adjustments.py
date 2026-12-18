"""Inventory counts, opening stock, damage and inventory read snapshots."""

from uuid import UUID

from catalog import get_product, product_view
from inventory import product_quantity, quantity_as_text, stock_pool, stock_posting_time
from ledger import LedgerError, check_business_date, conflict, datetime_at
from schemas import (
    MAX_BALANCE_PAISA,
    InventoryAdjustmentReceipt,
    InventoryAdjustmentRequest,
    InventoryItem,
    StockMovementView,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from table import InventoryAdjustment, InventoryMovement, Product, PurchaseOrderLine, Shop


def inventory_item(db: Session, product: Product) -> InventoryItem:
    product_id, shop_id = product.id, product.shop_id
    catalog = product_view(db, product)
    pool = stock_pool(db, shop_id, product_id)
    received = (
        select(func.coalesce(func.sum(InventoryMovement.quantity_milli), 0))
        .where(
            InventoryMovement.shop_id == PurchaseOrderLine.shop_id,
            InventoryMovement.order_line_id == PurchaseOrderLine.id,
        )
        .correlate(PurchaseOrderLine)
        .scalar_subquery()
    )
    open_quantity = sum(
        db.scalars(
            select(PurchaseOrderLine.base_quantity_milli - received).where(
                PurchaseOrderLine.shop_id == shop_id, PurchaseOrderLine.product_id == product_id
            )
        )
    )
    return InventoryItem(
        product_id=product_id,
        name=product.name,
        base_unit=catalog.base_unit,
        unit_version=catalog.unit_version,
        archived=product.archived,
        stock_version=pool.version,
        sellable_quantity=quantity_as_text(pool.quantity),
        known_cost_quantity=quantity_as_text(pool.quantity - pool.unknown),
        unknown_cost_quantity=quantity_as_text(pool.unknown),
        known_carrying_value_paisa=pool.value,
        carrying_value_paisa=None if pool.unknown else pool.value,
        open_order_quantity=quantity_as_text(open_quantity),
    )


def movement_view(
    source_id,
    line_id,
    kind,
    business_date,
    occurred,
    quantity,
    value,
    unknown,
    reason,
    loss,
    unknown_loss,
):
    return StockMovementView(
        source_id=source_id,
        line_id=line_id,
        kind=kind,
        business_date=business_date,
        occurred_at=datetime_at(occurred),
        quantity_delta=quantity_as_text(quantity),
        known_value_delta_paisa=value,
        unknown_cost_quantity_delta=quantity_as_text(unknown),
        known_loss_paisa=loss,
        unknown_loss_quantity=quantity_as_text(unknown_loss),
        reason=reason,
    )


def adjust_inventory(
    db: Session, shop_id: UUID, now_us: int, body: InventoryAdjustmentRequest
) -> InventoryAdjustmentReceipt:
    check_business_date(body.expected_business_date, now_us)
    product = get_product(db, shop_id, body.product_id)
    if product.archived:
        raise conflict("PRODUCT_ARCHIVED", "পণ্যটি আর্কাইভ করা আছে।")
    catalog = product_view(db, product)
    pool = stock_pool(db, shop_id, product.id)
    if body.expected_version != pool.version or body.unit_version != catalog.unit_version:
        raise conflict("VERSION_CONFLICT", "মজুদ বা এককের তথ্য বদলেছে। আবার যাচাই করুন।")
    unit, _, entered, quantity = product_quantity(
        catalog, body.unit, body.quantity, allow_zero=body.kind == "count"
    )
    if body.kind == "opening" and pool.has_movement:
        raise conflict("OPENING_STOCK_EXISTS", "মজুদ চলাচলের পরে শুরুর মজুদ লেখা যায় না।")
    delta = quantity - pool.quantity if body.kind == "count" else quantity
    if body.kind == "damage":
        delta = -quantity
    if delta <= 0 and body.value_paisa is not None:
        raise LedgerError(422, "INVALID_ADJUSTMENT_VALUE", "শুধু বাড়তি মজুদের মূল্য দিন।")
    if delta < 0:
        cost, unknown = pool.issue(-delta)
        value_delta, unknown_delta = -cost, -unknown
    else:
        value_delta = body.value_paisa or 0
        unknown_delta = delta if body.value_paisa is None else 0
        if (
            pool.quantity + delta > MAX_BALANCE_PAISA
            or pool.value + value_delta > MAX_BALANCE_PAISA
        ):
            raise conflict("STOCK_LIMIT", "মজুদের পরিমাণ বা মূল্য অনুমোদিত সীমা ছাড়িয়েছে।")
    adjustment = InventoryAdjustment(
        shop_id=shop_id,
        product_id=product.id,
        unit_version=catalog.unit_version,
        actor_id=db.get(Shop, shop_id).owner_id,
        kind=body.kind,
        unit=unit,
        entered_quantity_milli=entered,
        quantity_delta_milli=delta,
        unknown_delta_milli=unknown_delta,
        value_delta_paisa=value_delta,
        reason=body.reason,
        business_date=body.expected_business_date,
        occurred_at_us=stock_posting_time(db, shop_id, now_us),
        posted_at_us=now_us,
    )
    db.add(adjustment)
    db.flush()
    return InventoryAdjustmentReceipt(
        adjustment_id=adjustment.id,
        inventory=inventory_item(db, product),
        movement=movement_view(
            adjustment.id,
            adjustment.id,
            adjustment.kind,
            adjustment.business_date,
            adjustment.occurred_at_us,
            delta,
            value_delta,
            unknown_delta,
            body.reason,
            max(0, -value_delta),
            max(0, -unknown_delta),
        ),
    )
