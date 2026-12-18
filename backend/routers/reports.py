"""Authenticated daily and outstanding reports and CSV export."""

from bisect import bisect_right
from typing import Annotated
from uuid import UUID

from auth.auth import current_identity
from catalog import get_product
from day_coverage import confirm_coverage
from demand_reports import product_demand
from fastapi import APIRouter, Depends, Query, Response
from ledger import LedgerError, business_date_at, datetime_at
from product_reports import product_performance
from reorder_reports import reorder_recommendation
from reports import daily_report, entries_csv, outstanding_snapshot
from schemas import (
    BusinessDate,
    DailyReport,
    DemandReport,
    ErrorEnvelope,
    OutstandingReport,
    ProductPerformanceReport,
    ReorderReport,
    ShopDayCoverageRequest,
    ShopDayCoverageView,
)
from sqlalchemy import select
from table import Product

from routers.ledger import Cursor, LedgerRequestDep, Limit, cursor_position, signed_cursor

router = APIRouter(
    prefix="/api/v1",
    tags=["reports"],
    dependencies=[Depends(current_identity)],
    responses={code: {"model": ErrorEnvelope} for code in (400, 401, 403, 404, 409, 422, 500, 503)},
)


@router.get("/reports/daily", response_model=DailyReport)
def get_daily_report(ledger: LedgerRequestDep, date: BusinessDate | None = None):
    with ledger.scope() as (db, shop_id, now_us):
        return daily_report(db, shop_id, date or business_date_at(now_us), now_us)


@router.put("/shop/day-coverage/{date}", response_model=ShopDayCoverageView)
def put_day_coverage(date: BusinessDate, body: ShopDayCoverageRequest, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        return confirm_coverage(db, shop_id, date, body, now_us)


@router.get("/reports/product-performance", response_model=ProductPerformanceReport)
def get_product_performance(
    product_id: UUID, date_from: BusinessDate, date_to: BusinessDate, ledger: LedgerRequestDep
):
    with ledger.scope() as (db, shop_id, now_us):
        return product_performance(db, shop_id, product_id, date_from, date_to, now_us)


@router.get("/reports/demand", response_model=DemandReport)
def get_product_demand(
    product_id: UUID, date_from: BusinessDate, date_to: BusinessDate, ledger: LedgerRequestDep
):
    with ledger.scope() as (db, shop_id, now_us):
        return product_demand(db, shop_id, product_id, date_from, date_to, now_us)


@router.get("/reports/reorder", response_model=ReorderReport)
def get_reorder_report(
    ledger: LedgerRequestDep,
    product_id: UUID | None = None,
    as_of: BusinessDate | None = None,
    cursor: Cursor = None,
    limit: Annotated[int, Query(ge=1, le=25)] = 10,
):
    with ledger.scope() as (db, shop_id, now_us):
        today = business_date_at(now_us)
        if as_of is not None and as_of != today:
            raise LedgerError(422, "INVALID_PERIOD", "শুধু আজকের মজুদের জন্য সুপারিশ পাওয়া যায়।")
        scope = (shop_id, "reorder", today, product_id)
        position = UUID(cursor_position(cursor, scope)) if cursor is not None else None
        if product_id is not None:
            product = get_product(db, shop_id, product_id)
            products = [product] if position is None or product.id > position else []
        else:
            query = select(Product).where(Product.shop_id == shop_id, Product.archived.is_(False))
            if position is not None:
                query = query.where(Product.id > position)
            products = list(db.scalars(query.order_by(Product.id).limit(limit + 1)))
        return ReorderReport(
            items=[reorder_recommendation(db, product, today) for product in products[:limit]],
            next_cursor=signed_cursor(str(products[limit - 1].id), scope)
            if len(products) > limit
            else None,
            as_of=datetime_at(now_us),
            business_date=today,
        )


@router.get("/reports/outstanding", response_model=OutstandingReport)
def get_outstanding_report(
    ledger: LedgerRequestDep,
    cursor: Annotated[str | None, Query(max_length=192)] = None,
    limit: Limit = 25,
):
    with ledger.scope() as (db, shop_id, now_us):
        scope = (shop_id, "outstanding")
        position = cursor_position(cursor, scope) if cursor is not None else None
        items, total, digest = outstanding_snapshot(db, shop_id)
        start = 0
        if position is not None:
            customer_id, previous_digest = position.split(":", 1)
            if previous_digest != digest:
                raise LedgerError(409, "REPORT_CHANGED", "বকেয়ার তালিকা বদলেছে। প্রথম পৃষ্ঠা থেকে শুরু করুন।")
            start = bisect_right(items, UUID(customer_id), key=lambda item: item.id)
        end = start + limit
        next_cursor = (
            signed_cursor(f"{items[end - 1].id}:{digest}", scope) if end < len(items) else None
        )
        return OutstandingReport(
            total_outstanding_paisa=total,
            customer_count=len(items),
            items=items[start:end],
            next_cursor=next_cursor,
            as_of=datetime_at(now_us),
        )


@router.get(
    "/exports/entries.csv",
    response_class=Response,
    responses={200: {"content": {"text/csv": {"schema": {"type": "string", "format": "binary"}}}}},
)
def export_entries(ledger: LedgerRequestDep, date_from: BusinessDate, date_to: BusinessDate):
    with ledger.scope() as (db, shop_id, _now_us):
        content = entries_csv(db, shop_id, date_from, date_to)
    return Response(
        content,
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="entries-{date_from}-{date_to}.csv"',
            "X-Content-Type-Options": "nosniff",
        },
    )
