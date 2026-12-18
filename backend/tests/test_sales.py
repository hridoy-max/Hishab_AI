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
from sqlalchemy.orm import Session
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
