"""Owner-scoped in-app stock notifications."""

from uuid import UUID

from auth.auth import current_identity
from fastapi import APIRouter, Depends
from ledger import datetime_at
from schemas import (
    ErrorEnvelope,
    NotificationAction,
    NotificationFilter,
    Page,
    StockNotificationView,
)
from sqlalchemy import tuple_
from stock_alerts import change_notification, notification_query, stock_notification_view
from table import StockAlertEpisode

from routers.ledger import Cursor, LedgerRequestDep, Limit, cursor_position, signed_cursor

router = APIRouter(
    prefix="/api/v1/notifications",
    tags=["notifications"],
    dependencies=[Depends(current_identity)],
    responses={
        code: {"model": ErrorEnvelope}
        for code in (400, 401, 403, 404, 409, 413, 415, 422, 500, 503)
    },
)


@router.get("", response_model=Page[StockNotificationView])
def list_notifications(
    ledger: LedgerRequestDep,
    status: NotificationFilter = "active",
    cursor: Cursor = None,
    limit: Limit = 25,
):
    with ledger.scope() as (db, shop_id, now_us):
        scope = (shop_id, "stock_notifications", status)
        query = notification_query(shop_id, status, now_us)
        if cursor is not None:
            stamp, episode_id = cursor_position(cursor, scope).split(":", 1)
            query = query.where(
                tuple_(StockAlertEpisode.opened_at_us, StockAlertEpisode.id)
                < (int(stamp), UUID(episode_id))
            )
        episodes = list(
            db.scalars(
                query.order_by(
                    StockAlertEpisode.opened_at_us.desc(), StockAlertEpisode.id.desc()
                ).limit(limit + 1)
            )
        )
        position = episodes[limit - 1] if len(episodes) > limit else None
        return Page[StockNotificationView](
            items=[stock_notification_view(row, now_us) for row in episodes[:limit]],
            as_of=datetime_at(now_us),
            next_cursor=signed_cursor(f"{position.opened_at_us}:{position.id}", scope)
            if position
            else None,
        )


@router.patch("/{notification_id}", response_model=StockNotificationView)
def patch_notification(notification_id: UUID, body: NotificationAction, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        return change_notification(db, shop_id, notification_id, body, now_us)
