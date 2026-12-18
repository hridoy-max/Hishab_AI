"""Authenticated stock snapshots, stock history and adjustments."""

from uuid import UUID

from auth.auth import current_identity
from catalog import get_product
from fastapi import APIRouter, Depends
from inventory import stock_effects
from inventory_adjustments import adjust_inventory, inventory_item, movement_view
from ledger import datetime_at, receipted_post
from schemas import (
    ErrorEnvelope,
    InventoryAdjustmentReceipt,
    InventoryAdjustmentRequest,
    InventoryItem,
    Page,
    StockMovementView,
)
from sqlalchemy import select, tuple_
from table import Product

from routers.ledger import (
    REPLAY_HEADER,
    Cursor,
    IdempotencyKey,
    LedgerRequestDep,
    Limit,
    cursor_position,
    signed_cursor,
    write_response,
)

router = APIRouter(
    prefix="/api/v1/inventory",
    tags=["inventory"],
    dependencies=[Depends(current_identity)],
    responses={
        code: {"model": ErrorEnvelope}
        for code in (400, 401, 403, 404, 409, 413, 415, 422, 500, 503)
    },
)


@router.get("/summary", response_model=Page[InventoryItem])
def inventory_summary(
    ledger: LedgerRequestDep,
    product_id: UUID | None = None,
    cursor: Cursor = None,
    limit: Limit = 25,
):
    with ledger.scope() as (db, shop_id, now_us):
        scope = (shop_id, "inventory_summary", product_id)
        query = select(Product).where(Product.shop_id == shop_id)
        if product_id is not None:
            get_product(db, shop_id, product_id)
            query = query.where(Product.id == product_id)
        if cursor is not None:
            query = query.where(Product.id > UUID(cursor_position(cursor, scope)))
        products = list(db.scalars(query.order_by(Product.id).limit(limit + 1)))
        return Page[InventoryItem](
            items=[inventory_item(db, product) for product in products[:limit]],
            as_of=datetime_at(now_us),
            next_cursor=signed_cursor(str(products[limit - 1].id), scope)
            if len(products) > limit
            else None,
        )


@router.get("/products/{product_id}/movements", response_model=Page[StockMovementView])
def product_movements(
    product_id: UUID, ledger: LedgerRequestDep, cursor: Cursor = None, limit: Limit = 25
):
    with ledger.scope() as (db, shop_id, now_us):
        get_product(db, shop_id, product_id)
        scope = (shop_id, "inventory_movements", product_id)
        journal = stock_effects(shop_id, product_id)
        query = select(journal)
        if cursor is not None:
            time, line_id = cursor_position(cursor, scope).split(":", 1)
            query = query.where(
                tuple_(journal.c.occurred, journal.c.line_id) < (int(time), UUID(line_id))
            )
        rows = db.execute(
            query.order_by(journal.c.occurred.desc(), journal.c.line_id.desc()).limit(limit + 1)
        ).all()
        next_cursor = (
            signed_cursor(f"{rows[limit - 1].occurred}:{rows[limit - 1].line_id}", scope)
            if len(rows) > limit
            else None
        )
        return Page[StockMovementView](
            items=[
                movement_view(
                    row.source_id,
                    row.line_id,
                    row.kind,
                    row.business_date,
                    row.occurred,
                    row.quantity,
                    row.value,
                    row.unknown,
                    row.reason,
                    row.loss,
                    row.unknown_loss,
                )
                for row in rows[:limit]
            ],
            as_of=datetime_at(now_us),
            next_cursor=next_cursor,
        )


@router.post(
    "/adjustments",
    response_model=InventoryAdjustmentReceipt,
    status_code=201,
    responses=REPLAY_HEADER,
)
def add_adjustment(body: InventoryAdjustmentRequest, key: IdempotencyKey, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            "/api/v1/inventory/adjustments",
            body,
            lambda: adjust_inventory(db, shop_id, now_us, body),
        )
    return write_response(receipt, replay)
