"""Product performance from posted invoice, correction and return lines."""

from datetime import timedelta

from catalog import get_product, product_view
from day_coverage import coverage_by_day
from inventory import quantity_as_text, round_half_up
from ledger import LedgerError, business_date_at, datetime_at
from schemas import ProductPerformanceReport, ProductRecordingCoverage
from sqlalchemy import case, func, select
from table import (
    SaleChange,
    SaleInvoice,
    SaleLine,
    SalePriceRevisionLine,
    SaleReturnLine,
    SalesModeActivation,
)

MAX_PRODUCT_REPORT_DAYS = 366


def recording_coverage(db, shop_id, first, last):
    rows = coverage_by_day(db, shop_id, first, last)
    activation = db.get(SalesModeActivation, shop_id)
    coverage = ProductRecordingCoverage()
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        row = rows.get(day)
        if activation is None or day < activation.effective_business_date:
            coverage.pre_itemized_days += 1
        elif row is None or row.open_status == "unknown":
            coverage.unknown_days += 1
        elif row.open_status == "closed":
            coverage.closed_days += 1
        elif row.recording_status == "complete":
            coverage.complete_open_days += 1
        elif row.recording_status == "incomplete":
            coverage.incomplete_open_days += 1
        else:
            coverage.unknown_days += 1
    return coverage


def base_sales(db, product, first, last):
    return db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(SaleLine.net_paisa), 0),
            func.coalesce(func.sum(SaleLine.discount_paisa), 0),
            func.coalesce(func.sum(SaleLine.base_quantity_milli), 0),
            func.coalesce(func.sum(SaleLine.cost_paisa), 0),
            func.coalesce(func.sum(SaleLine.unknown_quantity_milli), 0),
        )
        .select_from(SaleLine)
        .join(
            SaleInvoice,
            (SaleInvoice.shop_id == SaleLine.shop_id) & (SaleInvoice.id == SaleLine.invoice_id),
        )
        .where(
            SaleLine.shop_id == product.shop_id,
            SaleLine.product_id == product.id,
            SaleInvoice.business_date.between(first, last),
        )
    ).one()


def sale_returns(db, product, first, last):
    damaged = SaleReturnLine.condition == "damaged"
    return db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(SaleReturnLine.value_paisa), 0),
            func.coalesce(func.sum(SaleReturnLine.base_quantity_milli), 0),
            func.coalesce(func.sum(SaleReturnLine.cost_paisa), 0),
            func.coalesce(func.sum(SaleReturnLine.unknown_quantity_milli), 0),
            func.coalesce(func.sum(case((damaged, SaleReturnLine.cost_paisa), else_=0)), 0),
            func.coalesce(
                func.sum(case((damaged, SaleReturnLine.unknown_quantity_milli), else_=0)), 0
            ),
        )
        .select_from(SaleReturnLine)
        .join(
            SaleChange,
            (SaleChange.shop_id == SaleReturnLine.shop_id)
            & (SaleChange.id == SaleReturnLine.change_id),
        )
        .join(
            SaleLine,
            (SaleLine.shop_id == SaleReturnLine.shop_id)
            & (SaleLine.id == SaleReturnLine.sale_line_id),
        )
        .where(
            SaleLine.shop_id == product.shop_id,
            SaleLine.product_id == product.id,
            SaleChange.business_date.between(first, last),
        )
    ).one()


def price_changes(db, product, first, last):
    net = SalePriceRevisionLine.gross_paisa - SalePriceRevisionLine.discount_paisa
    discount = SalePriceRevisionLine.discount_paisa
    order = {"partition_by": SalePriceRevisionLine.sale_line_id, "order_by": SaleChange.version}
    changes = (
        select(
            SaleChange.business_date,
            (net - func.coalesce(func.lag(net).over(**order), SaleLine.net_paisa)).label(
                "net_delta"
            ),
            (
                discount - func.coalesce(func.lag(discount).over(**order), SaleLine.discount_paisa)
            ).label("discount_delta"),
        )
        .select_from(SalePriceRevisionLine)
        .join(
            SaleChange,
            (SaleChange.shop_id == SalePriceRevisionLine.shop_id)
            & (SaleChange.id == SalePriceRevisionLine.change_id),
        )
        .join(
            SaleLine,
            (SaleLine.shop_id == SalePriceRevisionLine.shop_id)
            & (SaleLine.id == SalePriceRevisionLine.sale_line_id),
        )
        .where(SaleLine.shop_id == product.shop_id, SaleLine.product_id == product.id)
        .subquery()
    )
    return db.execute(
        select(
            func.count(),
            func.coalesce(func.sum(changes.c.net_delta), 0),
            func.coalesce(func.sum(changes.c.discount_delta), 0),
        ).where(changes.c.business_date.between(first, last))
    ).one()


def product_performance(db, shop_id, product_id, first, last, now_us):
    if not 0 <= (last - first).days < MAX_PRODUCT_REPORT_DAYS or last > business_date_at(now_us):
        raise LedgerError(422, "INVALID_PERIOD", "আজ পর্যন্ত সর্বোচ্চ ৩৬৬ দিনের সঠিক সময়সীমা দিন।")
    product = get_product(db, shop_id, product_id)
    coverage = recording_coverage(db, shop_id, first, last)
    sales, revenue, discount, sold, cost, unknown_sold = base_sales(db, product, first, last)
    returns, refund, returned, reversed_cost, unknown_returned, loss, unknown_loss = sale_returns(
        db, product, first, last
    )
    adjustments, price_delta, discount_delta = price_changes(db, product, first, last)
    observed = bool(sales or returns or adjustments or coverage.complete_open_days)
    complete_window = not (
        coverage.pre_itemized_days or coverage.unknown_days or coverage.incomplete_open_days
    )
    net = revenue + price_delta - refund
    known_cost = cost - reversed_cost
    complete_cost = observed and not (unknown_sold or unknown_returned)
    gross = net - known_cost if complete_window and complete_cost else None
    margin = None
    if gross is not None and net > 0:
        magnitude = round_half_up(abs(gross) * 10_000, net)
        margin = -magnitude if gross < 0 else magnitude
    return ProductPerformanceReport(
        product_id=product.id,
        base_unit=product_view(db, product).base_unit,
        date_from=first,
        date_to=last,
        recording_coverage=coverage,
        sold_base_quantity=quantity_as_text(sold),
        returned_base_quantity=quantity_as_text(returned),
        unknown_sale_cost_quantity=quantity_as_text(unknown_sold),
        unknown_return_cost_quantity=quantity_as_text(unknown_returned),
        net_revenue_paisa=net if observed else None,
        discount_paisa=discount + discount_delta,
        returns_paisa=refund,
        price_adjustments_paisa=price_delta,
        cost_of_goods_paisa=known_cost if complete_cost else None,
        cost_of_goods_complete=complete_cost if observed else None,
        known_cost_of_goods_paisa=known_cost,
        known_damaged_return_loss_paisa=loss,
        damaged_return_loss_paisa=loss if observed and not unknown_loss else None,
        gross_profit_paisa=gross,
        gross_margin_basis_points=margin,
        as_of=datetime_at(now_us),
    )
