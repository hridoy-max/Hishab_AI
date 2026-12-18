"""Versioned reorder quantities and planning assumptions for a shop product."""

from catalog import get_product, product_view
from inventory import product_quantity, quantity_as_text
from ledger import conflict, datetime_at
from schemas import ProductDetail, ReorderSettingsView
from sqlalchemy import select
from table import ProductReorderRevision, ProductUnitVersion, Shop


def latest_settings(db, shop_id, product_id):
    return db.scalar(
        select(ProductReorderRevision)
        .where(
            ProductReorderRevision.shop_id == shop_id,
            ProductReorderRevision.product_id == product_id,
        )
        .order_by(ProductReorderRevision.version.desc())
        .limit(1)
    )


def settings_view(db, settings, product):
    units = db.get(
        ProductUnitVersion, (settings.shop_id, settings.product_id, settings.unit_version)
    )
    return ReorderSettingsView(
        product_id=settings.product_id,
        version=settings.version,
        unit_version=settings.unit_version,
        base_unit=units.base_unit,
        needs_reconfirmation=(units.base_unit.casefold(), units.precision)
        != (product.base_unit.casefold(), product.precision),
        lead_time_days=settings.lead_time_days,
        target_cover_days=settings.target_cover_days,
        review_interval_days=settings.review_interval_days,
        safety_stock=quantity_as_text(settings.safety_stock_milli),
        minimum_order_quantity=quantity_as_text(settings.minimum_order_milli),
        pack_quantity=quantity_as_text(settings.pack_milli),
        updated_at=datetime_at(settings.updated_at_us),
    )


def product_detail(db, shop_id, product_id):
    product = product_view(db, get_product(db, shop_id, product_id))
    settings = latest_settings(db, shop_id, product_id)
    return ProductDetail(
        **product.model_dump(),
        reorder_settings=settings_view(db, settings, product) if settings else None,
    )


def save_reorder_settings(db, shop_id, product_id, body, now_us):
    product = product_view(db, get_product(db, shop_id, product_id))
    if product.archived:
        raise conflict("PRODUCT_ARCHIVED", "পণ্যটি আর্কাইভ করা আছে।")
    if product.unit_version != body.expected_unit_version:
        raise conflict("PRODUCT_VERSION_CONFLICT", "পণ্যের একক বদলেছে। আবার যাচাই করুন।")
    current = latest_settings(db, shop_id, product_id)
    if body.expected_version != (current.version if current else 0):
        raise conflict("VERSION_CONFLICT", "অর্ডারের সেটিংস বদলেছে। আবার যাচাই করুন।")
    parameters = {
        "unit_version": product.unit_version,
        "lead_time_days": body.lead_time_days,
        "target_cover_days": body.target_cover_days,
        "review_interval_days": body.review_interval_days,
        "safety_stock_milli": product_quantity(
            product, product.base_unit, body.safety_stock, allow_zero=True
        )[-1],
        "minimum_order_milli": product_quantity(
            product, product.base_unit, body.minimum_order_quantity, allow_zero=True
        )[-1],
        "pack_milli": product_quantity(product, product.base_unit, body.pack_quantity)[-1],
    }
    if current is not None and all(
        getattr(current, key) == value for key, value in parameters.items()
    ):
        return settings_view(db, current, product)
    new = ProductReorderRevision(
        shop_id=shop_id,
        product_id=product_id,
        version=body.expected_version + 1,
        actor_id=db.get(Shop, shop_id).owner_id,
        updated_at_us=now_us,
        **parameters,
    )
    db.add(new)
    return settings_view(db, new, product)
