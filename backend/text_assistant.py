"""Local intent matching over owner-authorized read services."""

import re
import unicodedata
from datetime import timedelta

from catalog import get_product
from demand_reports import product_demand
from evidence import get_session, session_view
from inventory_adjustments import inventory_item
from ledger import LedgerError, business_date_at, customer_summary, datetime_at, get_customer
from product_reports import product_performance
from purchasing import supplier_ledger
from reorder_reports import reorder_recommendation
from reports import daily_report, outstanding_snapshot
from schemas import (
    AssistantAnswer,
    AssistantChoice,
    AssistantClarify,
    AssistantMetric,
    AssistantSource,
)
from sqlalchemy import func, literal, select
from table import Customer, Product, Supplier

PHRASES = {
    "daily_sales": ("daily sales", "sales", "বিক্রি", "বিক্রয়", "বিক্রির হিসাব"),
    "new_due": ("new due", "new credit sales", "নতুন বাকি", "নতুন বকেয়া"),
    "collections": ("collections", "collection", "আদায়", "টাকা আদায়"),
    "expenses": ("expenses", "expense", "খরচ", "ব্যয়"),
    "outstanding": ("total outstanding", "outstanding", "মোট বাকি", "মোট বকেয়া"),
    "customer_balance": ("customer balance", "গ্রাহকের বাকি", "গ্রাহকের বকেয়া"),
    "supplier_balance": ("supplier balance", "supplier payable", "সরবরাহকারীর পাওনা"),
    "stock": ("product stock", "stock", "মজুদ", "স্টক"),
    "product_performance": ("product performance", "product sales", "পণ্যের বিক্রি", "পণ্যের লাভ"),
    "demand": ("product demand", "demand", "চাহিদা"),
    "reorder": ("reorder", "পুনরায় অর্ডার", "আবার অর্ডার"),
    "migration_status": ("migration status", "import status", "আমদানির অবস্থা", "খাতা আমদানির অবস্থা"),
}
DAY_METRICS = {
    "daily_sales": "recorded_sales_paisa",
    "new_due": "recorded_new_due_paisa",
    "collections": "recorded_collections_paisa",
    "expenses": "recorded_expenses_paisa",
}
ENTITY_BY_INTENT = {
    "customer_balance": "customer",
    "supplier_balance": "supplier",
    "stock": "product",
    "product_performance": "product",
    "demand": "product",
    "reorder": "product",
    "migration_status": "session",
}
ENTITY_MODELS = {"customer": Customer, "supplier": Supplier, "product": Product}
PERIOD_INTENTS = {"product_performance", "demand"}


def normalized_text(value):
    value = unicodedata.normalize("NFC", value).casefold()
    return " ".join(
        "".join(
            " " if unicodedata.category(char).startswith("P") else char for char in value
        ).split()
    )


def has_phrase(text, phrase):
    return f" {normalized_text(phrase)} " in f" {text} "


def matching_intents(text):
    matches = [
        (intent, phrase)
        for intent, phrases in PHRASES.items()
        for phrase in phrases
        if has_phrase(text, phrase)
    ]
    return {
        intent
        for intent, phrase in matches
        if not any(
            other != phrase and has_phrase(normalized_text(other), phrase) for _, other in matches
        )
    }


def choose_entity(db, shop_id, kind, text, explicit_id):
    if explicit_id is not None:
        return explicit_id, []
    if kind == "session":
        return None, []
    model = ENTITY_MODELS[kind]
    matches = list(
        db.scalars(
            select(model)
            .where(
                model.shop_id == shop_id,
                func.instr(f" {text} ", literal(" ") + model.search_name + " ") > 0,
            )
            .order_by(model.search_name, model.id)
            .limit(10)
        )
    )
    if len(matches) == 1:
        return matches[0].id, []
    return None, [
        AssistantChoice(id=row.id, name=row.name, label=getattr(row, "label", None))
        for row in matches
    ]


def choose_period(body, text, intent, today):
    if body.period is not None:
        bounds = body.period.date_from, body.period.date_to
        if bounds[1] > today:
            raise LedgerError(422, "INVALID_PERIOD", "আজ পর্যন্ত একটি সঠিক সময়সীমা দিন।")
    else:
        yesterday = any(has_phrase(text, alias) for alias in ("yesterday", "গতকাল"))
        explicit_today = any(has_phrase(text, alias) for alias in ("today", "আজ", "আজকের"))
        ambiguous = re.search(
            r"\d{4}-\d{1,2}-\d{1,2}|\d+\s*(?:days?\b|দিন)", body.question, re.IGNORECASE
        ) or any(has_phrase(text, word) for word in ("week", "month", "year", "সপ্তাহ", "মাস", "বছর"))
        if (
            ambiguous
            or (yesterday and explicit_today)
            or (intent in PERIOD_INTENTS and not (yesterday or explicit_today))
        ):
            return None
        day = today - timedelta(days=yesterday)
        bounds = day, day
    if intent in DAY_METRICS and bounds[0] != bounds[1]:
        return None
    if intent not in DAY_METRICS and intent not in PERIOD_INTENTS and bounds != (today, today):
        return None
    return bounds


def metric(key, value, unit="paisa"):
    return AssistantMetric(key=key, unit=unit, value=value)


def product_answer(db, shop_id, entity_id, intent, first, last, now_us):
    product = get_product(db, shop_id, entity_id)
    params = {"product_id": str(entity_id)}
    if intent == "stock":
        report = inventory_item(db, product)
        return (
            "/api/v1/inventory/summary",
            params,
            report.stock_version,
            report.base_unit,
            [metric("sellable_quantity", report.sellable_quantity, "base_unit")],
        )
    if intent == "reorder":
        report = reorder_recommendation(db, product, first)
        return (
            "/api/v1/reports/reorder",
            params,
            report.settings_version,
            report.base_unit,
            [
                metric("status", report.status, "status"),
                metric(
                    "recommended_order_quantity", report.recommended_order_quantity, "base_unit"
                ),
            ],
        )
    params.update(date_from=first.isoformat(), date_to=last.isoformat())
    if intent == "demand":
        report = product_demand(db, shop_id, entity_id, first, last, now_us)
        return (
            "/api/v1/reports/demand",
            params,
            None,
            report.base_unit,
            [
                metric(
                    "rolling_mean_daily_quantity", report.rolling_mean_daily_quantity, "base_unit"
                ),
                metric("rolling_eligible_days", report.rolling_eligible_days, "count"),
            ],
        )
    report = product_performance(db, shop_id, entity_id, first, last, now_us)
    return (
        "/api/v1/reports/product-performance",
        params,
        None,
        report.base_unit,
        [
            metric("net_revenue_paisa", report.net_revenue_paisa),
            metric("cost_of_goods_paisa", report.cost_of_goods_paisa),
            metric("gross_profit_paisa", report.gross_profit_paisa),
        ],
    )


def report_answer(db, shop_id, intent, entity_id, first, last, now_us):
    if intent in DAY_METRICS:
        summary = daily_report(db, shop_id, first, now_us)
        values = {
            "daily_sales": summary.recorded_sales_paisa,
            "new_due": summary.recorded_new_due_paisa,
            "collections": summary.totals_by_kind_paisa["collection"],
            "expenses": summary.totals_by_kind_paisa["expense"],
        }
        return (
            "/api/v1/reports/daily",
            {"date": first.isoformat()},
            summary.coverage.version,
            None,
            [metric(DAY_METRICS[intent], values[intent])],
        )
    if intent == "outstanding":
        _, balance, _ = outstanding_snapshot(db, shop_id)
        return (
            "/api/v1/reports/outstanding",
            {},
            None,
            None,
            [metric("total_outstanding_paisa", balance)],
        )
    if intent == "customer_balance":
        summary = customer_summary(db, get_customer(db, shop_id, entity_id))
        return (
            f"/api/v1/customers/{entity_id}/ledger",
            {},
            summary.version,
            None,
            [metric("balance_paisa", summary.balance_paisa)],
        )
    if intent == "supplier_balance":
        _, balance = supplier_ledger(db, shop_id, entity_id)
        return (
            f"/api/v1/suppliers/{entity_id}/ledger",
            {},
            None,
            None,
            [metric("payable_paisa", balance)],
        )
    if intent == "migration_status":
        snapshot = session_view(db, get_session(db, shop_id, entity_id))
        return (
            f"/api/v1/migration/sessions/{entity_id}",
            {},
            snapshot.version,
            None,
            [
                metric("status", snapshot.status, "status"),
                metric("file_count", snapshot.file_count, "count"),
            ],
        )
    return product_answer(db, shop_id, entity_id, intent, first, last, now_us)


def query_assistant(db, shop_id, body, now_us):
    text = normalized_text(body.question)
    intents = matching_intents(text)
    if len(intents) != 1:
        return AssistantClarify(
            reason="ambiguous_intent" if intents else "unsupported_intent",
            message_bn="বিক্রি, বকেয়া, খরচ বা মজুদের মতো একটি রিপোর্টের প্রশ্ন করুন।",
        )
    (intent,) = intents
    kind = ENTITY_BY_INTENT.get(intent)
    if any(
        getattr(body, f"{entity}_id") is not None
        for entity in ("customer", "supplier", "product", "session")
        if entity != kind
    ):
        return AssistantClarify(
            reason="entity_mismatch",
            entity=kind,
            message_bn="প্রশ্নের রিপোর্টের সঙ্গে মেলে এমন রেকর্ড বেছে নিন।",
        )
    bounds = choose_period(body, text, intent, business_date_at(now_us))
    if bounds is None:
        return AssistantClarify(
            reason="period_required", message_bn="এই রিপোর্টের জন্য সঠিক তারিখ বা সময়সীমা দিন।"
        )
    entity_id = None
    if kind is not None:
        entity_id, choices = choose_entity(db, shop_id, kind, text, getattr(body, f"{kind}_id"))
        if entity_id is None:
            return AssistantClarify(
                reason="entity_required",
                entity=kind,
                choices=choices,
                message_bn="একটি নির্দিষ্ট রেকর্ড বেছে নিন।",
            )
    path, params, version, unit, metrics = report_answer(
        db, shop_id, intent, entity_id, *bounds, now_us
    )
    return AssistantAnswer(
        intent=intent,
        source=AssistantSource(path=path, params=params),
        metrics=metrics,
        version=version,
        base_unit=unit,
        as_of=datetime_at(now_us),
    )
