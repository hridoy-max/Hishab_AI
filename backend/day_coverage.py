"""Versioned shop-owner attestations about historical business days."""

from ledger import business_date_at, conflict, datetime_at
from schemas import ShopDayCoverageView
from sqlalchemy import func, select
from table import Shop, ShopDayCoverageRevision


def coverage_view(db, shop_id, day):
    latest = db.scalar(
        select(ShopDayCoverageRevision)
        .where(
            ShopDayCoverageRevision.shop_id == shop_id, ShopDayCoverageRevision.business_date == day
        )
        .order_by(ShopDayCoverageRevision.version.desc())
        .limit(1)
    )
    if latest is None:
        return ShopDayCoverageView(date=day)
    return ShopDayCoverageView(
        date=day,
        open_status=latest.open_status,
        recording_status=latest.recording_status,
        version=latest.version,
        confirmed_at=datetime_at(latest.confirmed_at_us),
    )


def coverage_by_day(db, shop_id, date_from, date_to):
    latest = (
        select(
            ShopDayCoverageRevision.business_date,
            func.max(ShopDayCoverageRevision.version).label("version"),
        )
        .where(
            ShopDayCoverageRevision.shop_id == shop_id,
            ShopDayCoverageRevision.business_date.between(date_from, date_to),
        )
        .group_by(ShopDayCoverageRevision.business_date)
        .subquery()
    )
    return {
        row.business_date: row
        for row in db.scalars(
            select(ShopDayCoverageRevision)
            .join(
                latest,
                (ShopDayCoverageRevision.business_date == latest.c.business_date)
                & (ShopDayCoverageRevision.version == latest.c.version),
            )
            .where(ShopDayCoverageRevision.shop_id == shop_id)
        )
    }


def confirm_coverage(db, shop_id, day, body, now_us):
    if day >= business_date_at(now_us):
        raise conflict("DAY_NOT_ENDED", "দিন শেষ হলে হিসাবের অবস্থা নিশ্চিত করুন।")
    current = coverage_view(db, shop_id, day)
    if current.version != body.expected_version:
        raise conflict("VERSION_CONFLICT", "দিনের তথ্য বদলেছে। আবার চেষ্টা করুন।")
    revision = ShopDayCoverageRevision(
        shop_id=shop_id,
        business_date=day,
        version=current.version + 1,
        actor_id=db.get(Shop, shop_id).owner_id,
        open_status=body.open_status,
        recording_status=body.recording_status,
        confirmed_at_us=now_us,
    )
    db.add(revision)
    return ShopDayCoverageView(
        date=day,
        open_status=revision.open_status,
        recording_status=revision.recording_status,
        version=revision.version,
        confirmed_at=datetime_at(now_us),
    )
