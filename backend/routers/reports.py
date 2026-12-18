"""Authenticated daily and outstanding reports and CSV export."""

from bisect import bisect_right
from typing import Annotated
from uuid import UUID

from auth.auth import current_identity
from fastapi import APIRouter, Depends, Query, Response
from ledger import LedgerError, business_date_at, datetime_at
from reports import daily_report, entries_csv, outstanding_snapshot
from schemas import BusinessDate, DailyReport, ErrorEnvelope, OutstandingReport

from routers.ledger import LedgerRequestDep, Limit, cursor_position, signed_cursor

router = APIRouter(
    prefix="/api/v1",
    tags=["reports"],
    dependencies=[Depends(current_identity)],
    responses={code: {"model": ErrorEnvelope} for code in (400, 401, 403, 409, 422, 500, 503)},
)


@router.get("/reports/daily", response_model=DailyReport)
def get_daily_report(ledger: LedgerRequestDep, date: BusinessDate | None = None):
    with ledger.scope() as (db, shop_id, now_us):
        return daily_report(db, shop_id, date or business_date_at(now_us), now_us)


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
