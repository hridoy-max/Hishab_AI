"""Observed product demand and a historical rolling-mean baseline."""

from collections import defaultdict, deque
from datetime import date, timedelta
from fractions import Fraction

from catalog import get_product, product_view
from day_coverage import coverage_by_day
from inventory import quantity_as_text, round_half_up, stock_effects
from ledger import LedgerError, business_date_at, datetime_at
from schemas import DemandDay, DemandReport
from sqlalchemy import case, func, select
from table import SalesModeActivation

WINDOW_DAYS = 28
MINIMUM_ELIGIBLE_DAYS = 14
MAX_REPORT_DAYS = 366


def recent_start(day, days):
    return date.fromordinal(max(date.min.toordinal(), day.toordinal() - days))


def journal_by_day(db, shop_id, product_id, first, last):
    journal = stock_effects(shop_id, product_id)
    opening = db.scalar(select(func.sum(journal.c.quantity)).where(journal.c.business_date < first))
    movements = defaultdict(list)
    for day, _, delta, sold in db.execute(
        select(
            journal.c.business_date,
            journal.c.occurred,
            func.sum(journal.c.quantity),
            func.sum(case((journal.c.kind == "sale", -journal.c.quantity), else_=0)),
        )
        .where(journal.c.business_date.between(first, last))
        .group_by(journal.c.business_date, journal.c.occurred)
        .order_by(journal.c.business_date, journal.c.occurred)
    ):
        movements[day].append((delta, sold))
    return opening, movements


def exposure_status(activation, day, coverage, stock_exposure):
    if activation is None or day < activation.effective_business_date:
        return "pre_itemized"
    if coverage is None or coverage.open_status == "unknown":
        return "unknown"
    if coverage.open_status == "closed":
        return "closed"
    if coverage.recording_status != "complete":
        return "incomplete" if coverage.recording_status == "incomplete" else "unknown"
    if stock_exposure == "unknown":
        return "unknown_stock"
    return "eligible" if stock_exposure == "in_stock" else "stockout"


def quantity_or_none(value):
    return quantity_as_text(value) if value is not None else None


def mean_quantity(mean):
    return (
        quantity_as_text(round_half_up(mean.numerator, mean.denominator))
        if mean is not None
        else None
    )


def demand_exposures(db, shop_id, product_id, first, last):
    activation = db.get(SalesModeActivation, shop_id)
    coverage_by_date = coverage_by_day(db, shop_id, first, last)
    stock, movements = journal_by_day(db, shop_id, product_id, first, last)
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        opening = minimum = stock
        sold = 0
        for delta, quantity_sold in movements.get(day, ()):
            stock = (stock or 0) + delta
            if minimum is not None:
                minimum = min(minimum, stock)
            sold += quantity_sold
        stock_exposure = (
            "unknown" if minimum is None else ("in_stock" if minimum > 0 else "stockout")
        )
        status = exposure_status(activation, day, coverage_by_date.get(day), stock_exposure)
        yield day, opening, stock, sold, stock_exposure, status


def eligible_mean(quantities):
    if len(quantities) < MINIMUM_ELIGIBLE_DAYS:
        return None
    return Fraction(sum(quantities), len(quantities))


def product_demand(db, shop_id, product_id, first, last, now_us):
    if not 0 <= (last - first).days < MAX_REPORT_DAYS or last > business_date_at(now_us):
        raise LedgerError(422, "INVALID_PERIOD", "আজ পর্যন্ত সর্বোচ্চ ৩৬৬ দিনের সঠিক সময়সীমা দিন।")
    product = get_product(db, shop_id, product_id)
    history_start = recent_start(first, WINDOW_DAYS)
    rows = []
    history = deque()
    errors = []
    for day, opening, stock, sold, stock_exposure, status in demand_exposures(
        db, shop_id, product_id, history_start, last
    ):
        history_first = recent_start(day, WINDOW_DAYS)
        while history and history[0][0] < history_first:
            history.popleft()
        if status == "eligible":
            if day >= first and len(history) >= MINIMUM_ELIGIBLE_DAYS:
                previous_mean = Fraction(sum(quantity for _, quantity in history), len(history))
                errors.append(abs(sold - previous_mean))
            history.append((day, sold))
        if day >= first:
            rows.append(
                DemandDay(
                    date=day,
                    status=status,
                    stock_exposure=stock_exposure,
                    opening_stock=quantity_or_none(opening),
                    closing_stock=quantity_or_none(stock),
                    observed_sold_quantity=quantity_or_none(
                        sold
                        if sold or status in {"eligible", "stockout", "unknown_stock"}
                        else None
                    ),
                    eligible_demand_quantity=quantity_or_none(
                        sold if status == "eligible" else None
                    ),
                )
            )

    rolling_start = recent_start(last, WINDOW_DAYS - 1)
    recent = [quantity for day, quantity in history if day >= rolling_start]
    mean = eligible_mean(recent)
    return DemandReport(
        product_id=product_id,
        base_unit=product_view(db, product).base_unit,
        date_from=first,
        date_to=last,
        days=rows,
        rolling_window_start=rolling_start,
        rolling_eligible_days=len(recent),
        minimum_eligible_days=MINIMUM_ELIGIBLE_DAYS,
        rolling_mean_daily_quantity=mean_quantity(mean),
        baseline_evaluated_days=len(errors),
        baseline_mae_quantity=mean_quantity(sum(errors) / len(errors) if errors else None),
        as_of=datetime_at(now_us),
    )
