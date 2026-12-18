"""Explain reorder quantities using the current stock and dated open orders."""

from collections import Counter
from datetime import timedelta
from fractions import Fraction
from math import ceil

from catalog import product_view
from demand_reports import WINDOW_DAYS, demand_exposures, eligible_mean, mean_quantity, recent_start
from inventory import quantity_as_text, stock_position
from purchasing import received_order_line_quantity
from reorder_settings import latest_settings, settings_view
from schemas import MAX_BALANCE_PAISA, ReorderArrival, ReorderRecommendation
from sqlalchemy import select
from table import PurchaseOrder, PurchaseOrderLine


def remaining_inbound(db, shop_id, product_id):
    remaining = PurchaseOrderLine.base_quantity_milli - received_order_line_quantity()
    inbound = Counter()
    for delivery, quantity in db.execute(
        select(PurchaseOrder.expected_receipt_date, remaining)
        .select_from(PurchaseOrderLine)
        .join(
            PurchaseOrder,
            (PurchaseOrder.shop_id == PurchaseOrderLine.shop_id)
            & (PurchaseOrder.id == PurchaseOrderLine.order_id),
        )
        .where(
            PurchaseOrderLine.shop_id == shop_id,
            PurchaseOrderLine.product_id == product_id,
            remaining > 0,
        )
    ):
        inbound[delivery] += quantity
    return inbound


def order_projection(today, on_hand, arrivals, rate, settings, horizon):
    balance = on_hand
    pre_arrival_shortage = 0
    first_shortage = None
    post_arrival_minimum = None
    for offset in range(horizon + 1):
        day = today + timedelta(days=offset)
        balance += arrivals.get(day, 0)
        if offset < horizon:
            balance -= rate
        if balance < 0 and first_shortage is None:
            first_shortage = day
        if offset < settings.lead_time_days:
            pre_arrival_shortage = max(pre_arrival_shortage, -balance)
        else:
            post_arrival_minimum = (
                balance if post_arrival_minimum is None else min(post_arrival_minimum, balance)
            )
    shortfall = max(0, settings.safety_stock_milli - post_arrival_minimum)
    order_quantity = (
        ceil(Fraction(max(shortfall, settings.minimum_order_milli), settings.pack_milli))
        * settings.pack_milli
        if shortfall
        else 0
    )
    return {
        "status": "ready" if order_quantity <= MAX_BALANCE_PAISA else "quantity_limit",
        "first_projected_shortage_date": first_shortage,
        "shortage_before_new_receipt_quantity": quantity_as_text(ceil(pre_arrival_shortage)),
        "projected_horizon_stock_quantity": mean_quantity(balance),
        "shortfall_quantity": quantity_as_text(ceil(shortfall)),
        "recommended_order_quantity": (
            quantity_as_text(order_quantity) if order_quantity <= MAX_BALANCE_PAISA else None
        ),
    }


def reorder_recommendation(db, product, today, on_hand=None):
    shop_id, product_id = product.shop_id, product.id
    catalog = product_view(db, product)
    stock = stock_position(db, shop_id, product_id)[0] if on_hand is None else on_hand
    result = {
        "product_id": product_id,
        "base_unit": catalog.base_unit,
        "sellable_quantity": quantity_as_text(stock),
    }
    if product.archived:
        return ReorderRecommendation(status="archived_product", **result)
    settings = latest_settings(db, shop_id, product_id)
    if settings is None:
        return ReorderRecommendation(status="settings_required", **result)
    result["settings_version"] = settings.version
    if settings_view(db, settings, catalog).needs_reconfirmation:
        return ReorderRecommendation(status="settings_need_reconfirmation", **result)

    horizon = settings.lead_time_days + settings.review_interval_days + settings.target_cover_days
    end = today + timedelta(days=horizon)
    inbound = remaining_inbound(db, shop_id, product_id)
    undated = inbound.pop(None, 0)
    arrivals = {day: quantity for day, quantity in inbound.items() if today <= day <= end}
    last = today - timedelta(days=1)
    quantities = [
        sold
        for _, _, _, sold, _, status in demand_exposures(
            db, shop_id, product_id, recent_start(last, WINDOW_DAYS - 1), last
        )
        if status == "eligible"
    ]
    rate = eligible_mean(quantities)
    result.update(
        horizon_days=horizon,
        horizon_end_date=end,
        earliest_new_receipt_date=today + timedelta(days=settings.lead_time_days),
        safety_stock_quantity=quantity_as_text(settings.safety_stock_milli),
        minimum_order_quantity=quantity_as_text(settings.minimum_order_milli),
        pack_quantity=quantity_as_text(settings.pack_milli),
        demand_eligible_days=len(quantities),
        daily_demand_quantity=mean_quantity(rate),
        inbound=[
            ReorderArrival(date=day, quantity=quantity_as_text(quantity))
            for day, quantity in sorted(arrivals.items())
        ],
        undated_inbound_quantity=quantity_as_text(undated),
        overdue_inbound_quantity=quantity_as_text(
            sum(quantity for day, quantity in inbound.items() if day < today)
        ),
        beyond_horizon_quantity=quantity_as_text(
            sum(quantity for day, quantity in inbound.items() if day > end)
        ),
    )
    if rate is None:
        return ReorderRecommendation(status="insufficient_demand_coverage", **result)
    return ReorderRecommendation(
        **result, **order_projection(today, stock, arrivals, rate, settings, horizon)
    )
