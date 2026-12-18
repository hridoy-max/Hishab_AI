"""Maintain stock condition episodes and independent owner interactions."""

from datetime import datetime, time, timedelta

from auth.auth import user_can_authenticate, utc_now_us
from extraction_queue import writer
from inventory import quantity_as_milli, stock_pool
from ledger import DHAKA, EPOCH, business_date_at, conflict, datetime_at, not_found
from reorder_reports import reorder_recommendation
from schemas import StockNotificationView
from sqlalchemy import or_, select, tuple_
from table import Product, Shop, StockAlertEpisode, User

ALERT_REFRESH_SECONDS = 60
PROJECTED_ALERT_FRESHNESS_US = 300_000_000


def alert_targets(factory):
    position = None
    while True:
        with factory() as db:
            query = select(Product.shop_id, Product.id)
            if position is not None:
                query = query.where(tuple_(Product.shop_id, Product.id) > position)
            targets = db.execute(query.order_by(Product.shop_id, Product.id).limit(100)).all()
        if not targets:
            return
        yield from targets
        position = tuple(targets[-1])


def update_condition(db, product, kind, episode, condition, now_us):
    if episode is None:
        if condition:
            db.add(
                StockAlertEpisode(
                    shop_id=product.shop_id,
                    product_id=product.id,
                    kind=kind,
                    version=1,
                    opened_at_us=now_us,
                    last_checked_at_us=now_us,
                    has_current_evidence=True,
                )
            )
        return
    now_us = max(now_us, episode.last_checked_at_us)
    episode.last_checked_at_us = now_us
    if condition is False:
        episode.resolved_at_us = now_us
        episode.version += 1
    elif episode.has_current_evidence != (condition is True):
        episode.has_current_evidence = condition is True
        episode.version += 1


def refresh_product_alerts(factory, shop_id, product_id, clock=utc_now_us):
    with writer(factory, clock) as (db, now_us):
        product = db.get(Product, (shop_id, product_id))
        shop = db.get(Shop, shop_id)
        if (
            product is None
            or shop is None
            or not user_can_authenticate(db.get(User, shop.owner_id), now_us)
        ):
            return
        active = {
            row.kind: row
            for row in db.scalars(
                select(StockAlertEpisode).where(
                    StockAlertEpisode.shop_id == shop_id,
                    StockAlertEpisode.product_id == product_id,
                    StockAlertEpisode.resolved_at_us.is_(None),
                )
            )
        }
        stockout = projected = False
        if not product.archived:
            pool = stock_pool(db, shop_id, product_id)
            stockout = bool(pool.version and pool.quantity == 0)
            recommendation = reorder_recommendation(
                db, product, business_date_at(now_us), on_hand=pool.quantity
            )
            shortage = recommendation.shortage_before_new_receipt_quantity
            projected = quantity_as_milli(shortage) > 0 if shortage is not None else None
        update_condition(db, product, "stockout", active.get("stockout"), stockout, now_us)
        update_condition(
            db, product, "projected_shortage", active.get("projected_shortage"), projected, now_us
        )


def projection_cutoff(now_us):
    midnight = datetime.combine(business_date_at(now_us), time.min, tzinfo=DHAKA)
    return max(
        (midnight - EPOCH) // timedelta(microseconds=1), now_us - PROJECTED_ALERT_FRESHNESS_US
    )


def stock_notification_view(episode, now_us):
    if episode.resolved_at_us is not None:
        condition = "resolved"
    elif not episode.has_current_evidence or (
        episode.kind == "projected_shortage"
        and episode.last_checked_at_us < projection_cutoff(now_us)
    ):
        condition = "uncertain"
    else:
        condition = "active"
    return StockNotificationView(
        id=episode.id,
        product_id=episode.product_id,
        kind=episode.kind,
        condition_status=condition,
        version=episode.version,
        opened_at=datetime_at(episode.opened_at_us),
        last_checked_at=datetime_at(episode.last_checked_at_us),
        resolved_at=datetime_at(episode.resolved_at_us)
        if episode.resolved_at_us is not None
        else None,
        read_at=datetime_at(episode.read_at_us) if episode.read_at_us is not None else None,
        dismissed_at=datetime_at(episode.dismissed_at_us)
        if episode.dismissed_at_us is not None
        else None,
        snoozed_until=datetime_at(episode.snoozed_until_us)
        if episode.snoozed_until_us is not None
        else None,
    )


def notification_query(shop_id, status, now_us):
    query = select(StockAlertEpisode).where(StockAlertEpisode.shop_id == shop_id)
    if status == "all":
        return query
    if status == "dismissed":
        return query.where(StockAlertEpisode.dismissed_at_us.is_not(None))
    if status == "resolved":
        return query.where(StockAlertEpisode.resolved_at_us.is_not(None))
    query = query.where(
        StockAlertEpisode.resolved_at_us.is_(None),
        StockAlertEpisode.dismissed_at_us.is_(None),
    )
    if status == "snoozed":
        return query.where(StockAlertEpisode.snoozed_until_us > now_us)
    query = query.where(
        StockAlertEpisode.has_current_evidence.is_(True),
        or_(
            StockAlertEpisode.kind == "stockout",
            StockAlertEpisode.last_checked_at_us >= projection_cutoff(now_us),
        ),
        or_(
            StockAlertEpisode.snoozed_until_us.is_(None),
            StockAlertEpisode.snoozed_until_us <= now_us,
        ),
    )
    if status == "unread":
        query = query.where(StockAlertEpisode.read_at_us.is_(None))
    return query


def change_notification(db, shop_id, episode_id, body, now_us):
    episode = db.get(StockAlertEpisode, (shop_id, episode_id))
    if episode is None:
        raise not_found()
    if episode.version != body.expected_version:
        raise conflict("VERSION_CONFLICT", "সতর্কতার তথ্য বদলেছে। আবার যাচাই করুন।")
    if body.action == "read":
        field, value = "read_at_us", episode.read_at_us or now_us
    elif body.action == "dismiss":
        field, value = "dismissed_at_us", episode.dismissed_at_us or now_us
    else:
        field, value = "snoozed_until_us", (body.until - EPOCH) // timedelta(microseconds=1)
        if value <= now_us:
            raise conflict("SNOOZE_TIME_PASSED", "সতর্কতা লুকানোর জন্য ভবিষ্যতের সময় দিন।")
    if getattr(episode, field) != value:
        setattr(episode, field, value)
        episode.version += 1
    return stock_notification_view(episode, now_us)
