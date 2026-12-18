import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from io import StringIO
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from inventory import stock_position
from ledger import DHAKA, business_date_at
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from stock_alerts import alert_targets, refresh_product_alerts
from table import LedgerEntry, LedgerWriteReceipt, SaleInvoice, SaleLine, SaleTender, Shop

from tests.test_auth import NOW, issued
from tests.test_catalog import create_product, edit_product
from tests.test_corrections import amend, preview, revise
from tests.test_ledger import call, customer, posting
from tests.test_purchasing import order, receive, received, supplier

pytest_plugins = ["tests.test_ledger"]
CUTOVER = business_date_at(NOW) + timedelta(days=1)
CUTOVER_US = int(datetime.combine(CUTOVER, time.min, tzinfo=DHAKA).timestamp()) * 1_000_000


def activate(app, token, key=None, *, day=CUTOVER, confirmed=True):
    return call(
        app,
        token,
        "/shop/sales-mode/activate",
        "POST",
        key,
        json={
            "effective_business_date": day.isoformat(),
            "expected_version": 1,
            "confirmed": confirmed,
        },
    )


@pytest.mark.integration
def test_itemized_day_without_invoices_is_zero_only_after_complete_coverage(
    ledger_app, migrated_engine, owners
):
    app, (token, _), clock = ledger_app
    assert activate(app, token).status_code == 200
    clock[0] = CUTOVER_US + 86_400_000_000
    token = issued(migrated_engine, owners[0], now=clock[0]).token
    day = CUTOVER.isoformat()
    report = call(app, token, "/reports/daily", params={"date": day}).json()
    assert report["mode"] == "itemized" and report["recorded_sales_paisa"] is None
    assert report["cost_of_goods_paisa"] is None
    confirmed = call(
        app,
        token,
        f"/shop/day-coverage/{day}",
        "PUT",
        json={"open_status": "open", "recording_status": "complete", "expected_version": 0},
    )
    assert confirmed.status_code == 200, confirmed.text
    report = call(app, token, "/reports/daily", params={"date": day}).json()
    assert report["recorded_sales_paisa"] == 0
    assert report["cost_of_goods_paisa"] == 0 and report["cost_of_goods_complete"] is True


def item(product_id, *, version=1, unit="piece", quantity="1"):
    return {
        "product_id": product_id,
        "expected_product_version": version,
        "unit": unit,
        "quantity": quantity,
    }


def checkout(
    app, token, items, *, key=None, payments=(), day=CUTOVER, discount=0, customer_id=None
):
    return call(
        app,
        token,
        "/sales",
        "POST",
        key,
        json={
            "items": items,
            "customer_id": customer_id,
            "discount_paisa": discount,
            "expected_business_date": day.isoformat(),
            "payment_split": [
                {"method": method, "amount_paisa": amount} for method, amount in payments
            ],
        },
    )


def supply(app, token, product_id, *, quantities_and_costs, unit="piece"):
    total = sum(quantity for quantity, _ in quantities_and_costs)
    purchase = order(app, token, supplier(app, token), product_id, quantity=str(total), unit=unit)
    result = receive(
        app,
        token,
        purchase,
        [
            received(purchase, line=str(index), quantity=str(quantity), cost=cost)
            for index, (quantity, cost) in enumerate(quantities_and_costs, start=1)
        ],
    )
    assert result.status_code == 201 and result.json()["order"]["status"] == "received", result.text


def move_to_cutover(clock, engine, owner):
    clock[0] = CUTOVER_US
    return issued(engine, owner, now=CUTOVER_US).token


@pytest.mark.integration
def test_demand_distinguishes_stockout_closed_and_zero_and_backtests_without_lookahead(
    ledger_app, migrated_engine, owners
):
    app, (token, _), clock = ledger_app
    product = create_product(app, token, selling_price_paisa=100).json()["id"]
    unknown_product = create_product(
        app, token, sku="DEMAND-OTHER", barcode="000141", selling_price_paisa=100
    ).json()["id"]
    supply(app, token, product, quantities_and_costs=[(3, 120)])
    assert activate(app, token).status_code == 200
    token = move_to_cutover(clock, migrated_engine, owners[0])
    assert checkout(app, token, [item(product)], payments=[("cash", 100)]).status_code == 201
    day_us = 86_400_000_000
    stockout_day = CUTOVER + timedelta(days=15)
    clock[0] += day_us * 15
    token = issued(migrated_engine, owners[0], now=clock[0]).token
    assert (
        checkout(
            app,
            token,
            [item(product, quantity="2")],
            payments=[("cash", 200)],
            day=stockout_day,
        ).status_code
        == 201
    )
    clock[0] += day_us * 4
    token = issued(migrated_engine, owners[0], now=clock[0]).token
    foreign = issued(migrated_engine, owners[1], now=clock[0]).token
    for offset in range(18):
        day = CUTOVER + timedelta(days=offset)
        opening, recording = {16: ("closed", "not_applicable"), 17: ("open", "incomplete")}.get(
            offset, ("open", "complete")
        )
        coverage = call(
            app,
            token,
            f"/shop/day-coverage/{day.isoformat()}",
            "PUT",
            json={"open_status": opening, "recording_status": recording, "expected_version": 0},
        )
        assert coverage.status_code == 200, coverage.text

    path = "/reports/demand"
    params = {
        "product_id": product,
        "date_from": CUTOVER.isoformat(),
        "date_to": (CUTOVER + timedelta(days=18)).isoformat(),
    }
    assert call(app, None, path, params=params).status_code == 401
    assert call(app, foreign, path, params=params).status_code == 404
    report = call(app, token, path, params=params)
    assert report.status_code == 200, report.text
    days = report.json()["days"]
    assert days[0]["eligible_demand_quantity"] == "1"
    assert days[1]["eligible_demand_quantity"] == "0"
    assert [day["status"] for day in days[15:]] == ["stockout", "closed", "incomplete", "unknown"]
    assert (
        days[15]["observed_sold_quantity"] == "2" and days[15]["eligible_demand_quantity"] is None
    )
    assert days[15]["closing_stock"] == "0"
    assert days[17]["stock_exposure"] == "stockout"
    assert report.json()["rolling_eligible_days"] == 15
    assert report.json()["rolling_mean_daily_quantity"] == "0.067"
    assert report.json()["baseline_evaluated_days"] == 1
    assert report.json()["baseline_mae_quantity"] == "0.071"
    subset = call(app, token, path, params={**params, "date_from": stockout_day.isoformat()}).json()
    assert subset["rolling_mean_daily_quantity"] == "0.067"
    assert subset["baseline_evaluated_days"] == 0
    unknown = call(app, token, path, params={**params, "product_id": unknown_product}).json()
    assert unknown["days"][0]["status"] == "unknown_stock"
    assert unknown["rolling_mean_daily_quantity"] is None

    today = business_date_at(clock[0])
    reorder_path = "/reports/reorder"
    reorder_params = {"product_id": product}
    missing = call(app, token, reorder_path, params=reorder_params).json()
    assert missing["items"][0]["status"] == "settings_required"

    def configure(product_id):
        return call(
            app,
            token,
            f"/products/{product_id}/reorder-settings",
            "PATCH",
            json={
                "expected_version": 0,
                "expected_unit_version": 1,
                "lead_time_days": 1,
                "review_interval_days": 1,
                "target_cover_days": 2,
                "safety_stock": "1",
                "minimum_order_quantity": "3",
                "pack_quantity": "2",
            },
        )

    assert configure(product).status_code == 200
    assert configure(unknown_product).status_code == 200
    inbound_supplier = supplier(app, token)

    def make_order(delivery):
        response = call(
            app,
            token,
            "/purchases",
            "POST",
            json={
                "supplier_id": inbound_supplier,
                "expected_receipt_date": delivery.isoformat() if delivery else None,
                "items": [
                    {"product_id": product, "unit_version": 1, "unit": "piece", "quantity": "2"}
                ],
            },
        )
        assert response.status_code == 201, response.text
        return response.json()

    late = today + timedelta(days=3)
    make_order(late)
    make_order(None)
    make_order(today - timedelta(days=1))
    make_order(today + timedelta(days=5))
    assert call(app, foreign, reorder_path, params=reorder_params).status_code == 404
    assert (
        call(
            app, token, reorder_path, params={**reorder_params, "as_of": CUTOVER.isoformat()}
        ).status_code
        == 422
    )
    response = call(app, token, reorder_path, params=reorder_params)
    assert response.status_code == 200, response.text
    [suggestion] = response.json()["items"]
    assert suggestion["status"] == "ready"
    assert suggestion["inbound"] == [{"date": late.isoformat(), "quantity": "2"}]
    assert suggestion["undated_inbound_quantity"] == "2"
    assert suggestion["overdue_inbound_quantity"] == "2"
    assert suggestion["beyond_horizon_quantity"] == "2"
    assert suggestion["first_projected_shortage_date"] == today.isoformat()
    assert suggestion["shortage_before_new_receipt_quantity"] == "0.067"
    assert suggestion["projected_horizon_stock_quantity"] == "1.733"
    assert (
        suggestion["shortfall_quantity"] == "1.2"
        and suggestion["recommended_order_quantity"] == "4"
    )
    assert suggestion["demand_eligible_days"] == 15
    factory = sessionmaker(bind=migrated_engine)
    target = next(target for target in alert_targets(factory) if target.id == UUID(product))
    refresh_product_alerts(factory, *target, clock=lambda: clock[0])
    active = call(app, token, "/notifications").json()["items"]
    assert {item["kind"] for item in active} == {"stockout", "projected_shortage"}
    clock[0] += 301_000_000
    assert {item["kind"] for item in call(app, token, "/notifications").json()["items"]} == {
        "stockout"
    }
    current = call(app, token, "/notifications", params={"status": "all"}).json()["items"]
    assert any(
        item["condition_status"] == "uncertain"
        for item in current
        if item["kind"] == "projected_shortage"
    )
    dates = (CUTOVER, CUTOVER + timedelta(days=1))
    for state, version in (("incomplete", 1), ("complete", 2)):
        for day in dates:
            result = call(
                app,
                token,
                f"/shop/day-coverage/{day}",
                "PUT",
                json={
                    "open_status": "open",
                    "recording_status": state,
                    "expected_version": version,
                },
            )
            assert result.status_code == 200, result.text
        refresh_product_alerts(factory, *target, clock=lambda: clock[0])
        notifications = call(app, token, "/notifications", params={"status": "all"}).json()["items"]
        projected = next(row for row in notifications if row["kind"] == "projected_shortage")
        assert projected["id"] == next(
            row["id"] for row in active if row["kind"] == "projected_shortage"
        )
        assert projected["condition_status"] == ("uncertain" if state == "incomplete" else "active")

    partial = make_order(today)
    receipt = receive(
        app,
        token,
        partial,
        [received(partial, quantity="1", cost=40)],
        invoice="SYNTHETIC-PARTIAL",
        date=today.isoformat(),
    )
    assert receipt.status_code == 201, receipt.text
    [suggestion] = call(app, token, reorder_path, params=reorder_params).json()["items"]
    assert suggestion["sellable_quantity"] == "1"
    assert suggestion["inbound"][0] == {"date": today.isoformat(), "quantity": "1"}
    assert suggestion["recommended_order_quantity"] == "0"
    refresh_product_alerts(factory, *target, clock=lambda: clock[0])
    resolved = call(app, token, "/notifications", params={"status": "resolved"}).json()["items"]
    assert {item["id"] for item in active} == {item["id"] for item in resolved}
    insufficient = call(app, token, reorder_path, params={"product_id": unknown_product}).json()[
        "items"
    ][0]
    assert insufficient["status"] == "insufficient_demand_coverage"
    assert insufficient["recommended_order_quantity"] is None


@pytest.mark.contract
def test_cutover_preserves_legacy_day_and_blocks_old_clients_at_dhaka_midnight(
    ledger_app, migrated_engine, owners
):
    app, (token, _), clock = ledger_app
    legacy_day = business_date_at(NOW)
    assert activate(app, token, confirmed=False).status_code == 422
    assert activate(app, token, day=legacy_day).status_code == 422
    key = uuid4()
    scheduled = activate(app, token, key)
    assert scheduled.status_code == 200 and scheduled.json()["version"] == 2
    replay = activate(app, token, key)
    assert replay.content == scheduled.content and replay.headers["idempotent-replay"] == "true"
    assert activate(app, token).json()["error"]["code"] == "SALES_MODE_ALREADY_SCHEDULED"

    # The final second of the previous Dhaka day still accepts aggregate sales.
    clock[0] = CUTOVER_US - 1_000_000
    token = issued(migrated_engine, owners[0], now=clock[0]).token
    assert (
        checkout(app, token, [item(str(uuid4()))], day=legacy_day).json()["error"]["code"]
        == "ITEMIZED_SALES_INACTIVE"
    )
    customer_id = customer(app, token)["id"]
    manual_cash = posting(app, token, "cash_sales", 300).json()["entry"]["id"]
    assert posting(app, token, "credit_sale", 40, customer_id=customer_id).status_code == 201
    assert call(app, token, "/reports/daily").json()["recorded_sales_paisa"] == 340
    clock[0] = CUTOVER_US
    for kind in ("cash_sales", "credit_sale"):
        blocked = posting(
            app,
            token,
            kind,
            100,
            day=CUTOVER.isoformat(),
            customer_id=customer_id if kind == "credit_sale" else None,
        )
        assert (
            blocked.status_code == 409
            and blocked.json()["error"]["code"] == "ITEMIZED_SALES_REQUIRED"
        )
    assert (
        posting(app, token, "expense", 12, category="rent", day=CUTOVER.isoformat()).status_code
        == 201
    )
    assert revise(app, token, manual_cash, amount=320).status_code == 201
    prior = call(app, token, "/reports/daily", params={"date": legacy_day.isoformat()}).json()
    assert prior["recorded_sales_paisa"] == 360 and prior["later_revision_count"] == 1
    today = call(app, token, "/reports/daily").json()
    assert (
        today["mode"] == "itemized"
        and today["recorded_sales_paisa"] is None
        and today["itemized_sale_count"] == 0
    )


@pytest.mark.integration
def test_sales_discount_mixed_tender_cost_and_fifo_have_one_revenue(
    ledger_app, migrated_engine, owners
):
    app, (token, _), clock = ledger_app
    product_id = create_product(app, token, selling_price_paisa=101).json()["id"]
    supply(app, token, product_id, quantities_and_costs=[(1, 100), (1, 101)])
    customer_id = customer(app, token, 30)["id"]
    assert activate(app, token).status_code == 200
    token = move_to_cutover(clock, migrated_engine, owners[0])

    key = uuid4()
    payload = [item(product_id), item(product_id)]
    sale = checkout(
        app,
        token,
        payload,
        discount=1,
        customer_id=customer_id,
        payments=[("cash", 60), ("bkash", 41)],
        key=key,
    )
    assert sale.status_code == 201, sale.text
    data = sale.json()
    assert (data["gross_paisa"], data["total_paisa"], data["paid_paisa"], data["due_paisa"]) == (
        202,
        201,
        101,
        100,
    )
    assert [line["discount_paisa"] for line in data["items"]] == [1, 0]
    assert [line["cost_paisa"] for line in data["items"]] == [101, 100]
    assert data["cost_of_goods_paisa"] == 201
    assert data["remaining_due_paisa"] == 100
    same_sale = checkout(
        app,
        token,
        payload,
        discount=1,
        customer_id=customer_id,
        payments=[("bkash", 41), ("cash", 60)],
        key=key,
    )
    assert same_sale.content == sale.content and same_sale.headers["idempotent-replay"] == "true"
    assert call(app, token, f"/customers/{customer_id}").json()["balance_paisa"] == 130
    source = call(app, token, f"/entries/{data['due_entry_id']}").json()
    assert source["source"] == "sale" and source["source_id"] == data["id"]
    exported = call(
        app,
        token,
        "/exports/entries.csv",
        params={
            "date_from": CUTOVER.isoformat(),
            "date_to": CUTOVER.isoformat(),
        },
    )
    csv_rows = list(csv.DictReader(StringIO(exported.content.decode("utf-8-sig"))))
    assert [(row["entry_id"], row["source"], row["source_id"]) for row in csv_rows] == [
        (data["due_entry_id"], "sale", data["id"])
    ]
    assert (
        revise(app, token, data["due_entry_id"], amount=80).json()["error"]["code"]
        == "SOURCE_SALE_REQUIRED"
    )
    assert (
        preview(app, token, [amend(data["due_entry_id"], 80)]).json()["error"]["code"]
        == "SOURCE_SALE_REQUIRED"
    )
    collected = posting(
        app, token, "collection", 80, customer_id=customer_id, day=CUTOVER.isoformat()
    ).json()
    assert [allocation["amount_paisa"] for allocation in collected["allocations"]] == [30, 50]
    assert collected["allocations"][1]["obligation_id"] == data["due_entry_id"]
    assert call(app, token, f"/sales/{data['id']}").json()["remaining_due_paisa"] == 50
    report = call(app, token, "/reports/daily").json()
    assert report["recorded_sales_paisa"] == report["cost_of_goods_paisa"] == 201
    assert report["recorded_new_due_paisa"] == data["due_paisa"] == 100
    assert report["itemized_tender_paisa"] == 101 and report["itemized_sale_count"] == 1
    assert report["totals_by_kind_paisa"]["collection"] == 80
    assert report["totals_by_kind_paisa"]["credit_sale"] == 0
    with Session(migrated_engine) as db:
        shop_id = db.scalar(select(Shop.id).where(Shop.owner_id == owners[0]))
        assert stock_position(db, shop_id, UUID(product_id)) == (0, 0)
    foreign_token = issued(migrated_engine, owners[1], now=CUTOVER_US).token
    assert call(app, foreign_token, f"/sales/{data['id']}").status_code == 404


@pytest.mark.contract
def test_stale_prices_fractional_rounding_and_tender_validation(
    ledger_app, migrated_engine, owners
):
    app, (token, _), clock = ledger_app
    product_id = create_product(
        app,
        token,
        base_unit="kg",
        precision=3,
        selling_price_paisa=100,
        units=[{"name": "bag", "base_quantity": "1.5", "confirmed": True}],
    ).json()["id"]
    supply(app, token, product_id, quantities_and_costs=[(2, 200)], unit="bag")
    assert edit_product(app, token, product_id, 1, selling_price_paisa=101).status_code == 200
    assert activate(app, token).status_code == 200
    token = move_to_cutover(clock, migrated_engine, owners[0])
    assert (
        checkout(app, token, [item(product_id, unit="bag")]).json()["error"]["code"]
        == "PRODUCT_VERSION_CONFLICT"
    )
    items = [item(product_id, version=2, unit="bag")]
    assert (
        checkout(app, token, items, payments=[("cash", 153)]).json()["error"]["code"]
        == "PAYMENT_EXCEEDS_SALE"
    )
    assert checkout(app, token, items, payments=[("cash", 70), ("cash", 82)]).status_code == 422
    assert checkout(app, token, items, discount=152).json()["error"]["code"] == "INVALID_SALE_TOTAL"
    assert checkout(app, token, items).json()["error"]["code"] == "CUSTOMER_REQUIRED"
    sale = checkout(app, token, items, payments=[("cash", 152)])
    assert sale.status_code == 201 and sale.json()["total_paisa"] == 152
    assert sale.json()["items"][0]["base_quantity"] == "1.5"
    assert sale.json()["cost_of_goods_paisa"] == 100
    assert (
        checkout(app, token, items * 2, payments=[("cash", 304)]).json()["error"]["code"]
        == "INSUFFICIENT_STOCK"
    )


@pytest.mark.integration
def test_last_unit_concurrency_and_atomic_checkout_rollback(ledger_app, migrated_engine, owners):
    app, (token, _), clock = ledger_app
    product_id = create_product(app, token, selling_price_paisa=100).json()["id"]
    supply(app, token, product_id, quantities_and_costs=[(1, 40)])
    customer_id = customer(app, token)["id"]
    assert activate(app, token).status_code == 200
    token = move_to_cutover(clock, migrated_engine, owners[0])
    items = [item(product_id)]
    key = uuid4()

    def fail_receipt(_mapper, _connection, receipt):
        if receipt.key == key:
            raise RuntimeError("synthetic checkout persistence failure")

    event.listen(LedgerWriteReceipt, "before_insert", fail_receipt)
    try:
        assert (
            checkout(
                app, token, items, customer_id=customer_id, payments=[("cash", 30)], key=key
            ).status_code
            == 500
        )
    finally:
        event.remove(LedgerWriteReceipt, "before_insert", fail_receipt)
    with Session(migrated_engine) as db:
        for model in (SaleInvoice, SaleLine, SaleTender, LedgerEntry):
            assert db.scalar(select(func.count()).select_from(model)) == 0
    ready = Barrier(2)

    def submit(attempt_key):
        ready.wait(timeout=5)
        return checkout(
            app, token, items, customer_id=customer_id, payments=[("cash", 30)], key=attempt_key
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(submit, attempt_key) for attempt_key in (key, uuid4())]
        winner, loser = sorted(
            (attempt.result(timeout=15) for attempt in attempts),
            key=lambda result: result.status_code,
        )
    assert winner.status_code == 201
    assert loser.status_code == 409 and loser.json()["error"]["code"] == "INSUFFICIENT_STOCK"
    assert call(app, token, f"/customers/{customer_id}").json()["balance_paisa"] == 70
    with (
        pytest.raises(IntegrityError, match="append-only sales"),
        migrated_engine.begin() as connection,
    ):
        connection.execute(text("DELETE FROM sale_lines"))
