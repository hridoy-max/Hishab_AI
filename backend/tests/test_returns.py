from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from inventory import stock_position
from ledger import business_date_at
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session
from table import LedgerWriteReceipt, SaleChange, SaleReturnLine, Shop

from tests.test_auth import NOW, issued
from tests.test_catalog import create_product
from tests.test_corrections import revise
from tests.test_ledger import call, customer, posting
from tests.test_purchasing import ledger_report, order, pay, receive, received, supplier
from tests.test_sales import CUTOVER, CUTOVER_US, activate, checkout, item, move_to_cutover, supply

pytest_plugins = ["tests.test_ledger"]


def money(amount, method="cash"):
    return {"amount_paisa": amount, "method": method, "confirmed": True}


def return_sale(
    app,
    token,
    sale_id,
    line_id,
    *,
    version=1,
    quantity="1",
    condition="sellable",
    refund=None,
    key=None,
    day=CUTOVER,
):
    return call(
        app,
        token,
        f"/sales/{sale_id}/returns",
        "POST",
        key,
        json={
            "expected_version": version,
            "expected_business_date": day.isoformat(),
            "reason": "Synthetic returned item",
            "refund": refund,
            "lines": [{"original_line_id": line_id, "quantity": quantity, "condition": condition}],
        },
    )


def reprice(
    app, token, sale_id, line_id, *, price, version=1, refund=None, payment=None, day=CUTOVER
):
    return call(
        app,
        token,
        f"/sales/{sale_id}/adjustments",
        "POST",
        json={
            "expected_version": version,
            "expected_business_date": day.isoformat(),
            "reason": "Synthetic agreed price correction",
            "refund": refund,
            "payment": payment,
            "changes": {"prices": [{"original_line_id": line_id, "base_unit_price_paisa": price}]},
        },
    )


@pytest.mark.integration
def test_product_performance_uses_posting_days_and_previous_line_prices(
    ledger_app, migrated_engine, owners
):
    app, (token, _), clock = ledger_app
    product = create_product(app, token, name="Synthetic A", selling_price_paisa=100).json()["id"]
    other_product = create_product(
        app, token, name="Synthetic B", sku="SYN-B", barcode="000124", selling_price_paisa=100
    ).json()["id"]
    supply(app, token, product, quantities_and_costs=[(2, 80)])
    supply(app, token, other_product, quantities_and_costs=[(1, 20)])
    buyer = customer(app, token)["id"]
    assert activate(app, token).status_code == 200
    token = move_to_cutover(clock, migrated_engine, owners[0])
    sale = checkout(
        app,
        token,
        [item(product, quantity="2"), item(other_product)],
        customer_id=buyer,
    ).json()
    line = sale["items"][0]["id"]
    increased = reprice(app, token, sale["id"], line, price=150)
    assert increased.status_code == 201, increased.text
    day_us = 86_400_000_000
    clock[0] += day_us
    token = issued(migrated_engine, owners[0], now=clock[0]).token
    next_day = CUTOVER + timedelta(days=1)
    decreased = reprice(app, token, sale["id"], line, price=120, version=2, day=next_day)
    assert decreased.status_code == 201, decreased.text
    returned = return_sale(
        app, token, sale["id"], line, version=3, condition="damaged", day=next_day
    )
    assert returned.status_code == 201, returned.text

    path = "/reports/product-performance"
    params = {
        "product_id": product,
        "date_from": CUTOVER.isoformat(),
        "date_to": next_day.isoformat(),
    }
    observed = call(app, token, path, params=params)
    assert observed.status_code == 200, observed.text
    assert (
        observed.json()["net_revenue_paisa"] == 120
        and observed.json()["gross_profit_paisa"] is None
    )
    clock[0] += day_us
    token = issued(migrated_engine, owners[0], now=clock[0]).token
    foreign = issued(migrated_engine, owners[1], now=clock[0]).token
    assert call(app, foreign, path, params=params).status_code == 404
    assert call(app, None, path, params=params).status_code == 401
    assert call(app, token, path, params={**params, "date_to": "2100-01-01"}).status_code == 422
    for day in (CUTOVER, next_day):
        saved = call(
            app,
            token,
            f"/shop/day-coverage/{day}",
            "PUT",
            json={"open_status": "open", "recording_status": "complete", "expected_version": 0},
        )
        assert saved.status_code == 200, saved.text
    first = call(app, token, path, params={**params, "date_to": CUTOVER.isoformat()}).json()
    assert first["net_revenue_paisa"] == 300 and first["cost_of_goods_paisa"] == 80
    second = call(app, token, path, params={**params, "date_from": next_day.isoformat()}).json()
    assert second["price_adjustments_paisa"] == -60 and second["returns_paisa"] == 120
    assert second["net_revenue_paisa"] == -180 and second["cost_of_goods_paisa"] == -40
    assert second["gross_margin_basis_points"] is None
    report = call(app, token, path, params=params).json()
    assert report["gross_profit_paisa"] == 80 and report["gross_margin_basis_points"] == 6667
    assert report["damaged_return_loss_paisa"] == 40
    assert report["sold_base_quantity"] == "2" and report["returned_base_quantity"] == "1"
    assert report["recording_coverage"]["complete_open_days"] == 2
    other = call(app, token, path, params={**params, "product_id": other_product}).json()
    assert other["net_revenue_paisa"] == 100 and other["gross_profit_paisa"] == 80


@pytest.mark.integration
def test_customer_returns_allocate_only_invoice_due_and_prorate_value_and_cost(
    ledger_app, migrated_engine, owners
):
    app, (token, _), clock = ledger_app
    product_id = create_product(app, token, selling_price_paisa=101).json()["id"]
    supply(app, token, product_id, quantities_and_costs=[(3, 101)])
    customer_id = customer(app, token, 30)["id"]
    assert activate(app, token).status_code == 200
    token = move_to_cutover(clock, migrated_engine, owners[0])
    sale = checkout(
        app,
        token,
        [item(product_id, quantity="3")],
        customer_id=customer_id,
        discount=1,
        payments=[("cash", 102)],
    ).json()
    line = sale["items"][0]["id"]
    first = return_sale(app, token, sale["id"], line)
    assert first.status_code == 201, first.text
    assert first.json()["due_delta_paisa"] == -101
    assert first.json()["sale"]["remaining_due_paisa"] == 99
    assert first.json()["lines"][0]["cost_paisa"] == 34
    assert call(app, token, f"/customers/{customer_id}").json()["balance_paisa"] == 129
    assert (
        return_sale(app, token, sale["id"], line, version=2, condition="damaged").json()["error"][
            "code"
        ]
        == "MONEY_CONFIRMATION_REQUIRED"
    )
    second = return_sale(
        app, token, sale["id"], line, version=2, condition="damaged", refund=money(1)
    )
    assert second.status_code == 201
    assert second.json()["due_delta_paisa"] == -99 and second.json()["damaged_loss_paisa"] == 33
    key = uuid4()
    third = return_sale(app, token, sale["id"], line, version=3, refund=money(101), key=key)
    assert third.status_code == 201 and third.json()["sale"]["effective_total_paisa"] == 0
    assert third.json()["sale"]["items"][0]["remaining_returnable_quantity"] == "0"
    audited = call(app, token, f"/sales/{sale['id']}").json()["changes"]
    assert [event["version"] for event in audited] == [2, 3, 4]
    assert audited[-1]["method"] == "cash" and audited[-1]["tender_delta_paisa"] == -101
    assert (
        return_sale(app, token, sale["id"], line, version=3, refund=money(101), key=key).content
        == third.content
    )
    assert (
        return_sale(app, token, sale["id"], line, version=4).json()["error"]["code"]
        == "RETURN_EXCEEDS_SOURCE"
    )
    assert (
        reprice(app, token, sale["id"], line, version=4, price=80).json()["error"]["code"]
        == "SALE_HAS_RETURNS"
    )
    assert call(app, token, f"/customers/{customer_id}").json()["balance_paisa"] == 30
    report = call(app, token, "/reports/daily").json()
    assert report["recorded_sales_paisa"] == report["cost_of_goods_paisa"] == 0
    assert report["sales_refunded_paisa"] == 102 and report["damaged_return_loss_paisa"] == 33
    with Session(migrated_engine) as db:
        shop_id = db.scalar(select(Shop.id).where(Shop.owner_id == owners[0]))
        assert stock_position(db, shop_id, UUID(product_id)) == (2000, 68)


@pytest.mark.contract
def test_invoice_price_corrections_use_linked_due_and_preserve_original_sale(
    ledger_app, migrated_engine, owners
):
    app, (token, _), clock = ledger_app
    product_id = create_product(app, token, selling_price_paisa=100).json()["id"]
    supply(app, token, product_id, quantities_and_costs=[(1, 40)])
    customer_id = customer(app, token)["id"]
    assert activate(app, token).status_code == 200
    token = move_to_cutover(clock, migrated_engine, owners[0])
    sale = checkout(
        app, token, [item(product_id)], customer_id=customer_id, payments=[("cash", 80)]
    ).json()
    line = sale["items"][0]["id"]
    up = reprice(app, token, sale["id"], line, price=150, payment=money(10))
    assert up.status_code == 201, up.text
    assert up.json()["due_delta_paisa"] == 40 and up.json()["sale"]["remaining_due_paisa"] == 60
    down = reprice(app, token, sale["id"], line, version=2, price=70, refund=money(20))
    assert down.status_code == 201, down.text
    new = down.json()["sale"]
    assert new["effective_total_paisa"] == 70 and new["total_paisa"] == 100
    assert new["items"][0]["net_paisa"] == 100 and new["items"][0]["effective_net_paisa"] == 70
    assert new["remaining_due_paisa"] == 0
    assert return_sale(app, token, sale["id"], line, version=3, refund=money(70)).status_code == 201
    report = call(app, token, "/reports/daily").json()
    assert report["recorded_sales_paisa"] == 0 and report["sales_refunded_paisa"] == 90


@pytest.mark.contract
def test_paid_invoice_refund_protects_the_later_collection_and_tenant_scope(
    ledger_app, migrated_engine, owners
):
    app, (token, _), clock = ledger_app
    product_id = create_product(app, token, selling_price_paisa=100).json()["id"]
    supply(app, token, product_id, quantities_and_costs=[(1, 40)])
    customer_id = customer(app, token)["id"]
    assert activate(app, token).status_code == 200
    token = move_to_cutover(clock, migrated_engine, owners[0])
    sale = checkout(app, token, [item(product_id)], customer_id=customer_id).json()
    collection = posting(
        app, token, "collection", 100, customer_id=customer_id, day=CUTOVER.isoformat()
    ).json()
    line = sale["items"][0]["id"]
    foreign = issued(migrated_engine, owners[1], now=CUTOVER_US).token
    assert return_sale(app, foreign, sale["id"], line, refund=money(100)).status_code == 404
    wrong = return_sale(app, token, sale["id"], line, refund=money(99))
    assert wrong.json()["error"]["code"] == "MONEY_CONFIRMATION_REQUIRED"
    assert return_sale(app, token, sale["id"], line, refund=money(100)).status_code == 201
    failed = revise(app, token, collection["entry"]["id"], action="void")
    assert failed.json()["error"]["code"] == "REFUNDED_SALE_DEPENDENCY"


@pytest.mark.integration
def test_supplier_return_credits_original_receipt_and_records_cost_variance(
    ledger_app, migrated_engine, owners
):
    app, (token, _), _clock = ledger_app
    product_id = create_product(app, token).json()["id"]
    supplier_id = supplier(app, token)
    purchase = order(app, token, supplier_id, product_id, quantity="2", unit="piece")
    first = receive(app, token, purchase, [received(purchase, cost=100)]).json()
    second = receive(
        app, token, purchase, [received(purchase, line="2", cost=300)], version=2
    ).json()
    receipt_id = first["receipt_id"]
    assert pay(app, token, supplier_id, [(receipt_id, 60)]).status_code == 201
    body = {
        "expected_version": 1,
        "expected_business_date": business_date_at(NOW).isoformat(),
        "reason": "Synthetic supplier return",
        "refund": money(60),
        "lines": [{"original_line_id": first["posted_lines"][0]["movement_id"], "quantity": "1"}],
    }
    path = f"/purchase-receipts/{receipt_id}/returns"
    key = uuid4()
    returned = call(app, token, path, "POST", key, json=body)
    assert returned.status_code == 201, returned.text
    assert returned.json()["valuation_variance_paisa"] == -100
    assert returned.json()["payable_credit_paisa"] == 40 and returned.json()["refund_paisa"] == 60
    assert returned.json()["payable_paisa"] == 300
    assert call(app, token, path, "POST", key, json=body).content == returned.content
    assert (
        pay(app, token, supplier_id, [(receipt_id, 1)]).json()["error"]["code"]
        == "AMOUNT_EXCEEDS_PAYABLE"
    )
    latest = ledger_report(app, token, supplier_id).json()
    assert latest["payable_paisa"] == 300 and latest["items"][0]["kind"] == "return"
    assert latest["items"][0]["source_receipt_id"] == receipt_id
    assert any(
        row["id"] == second["receipt_id"] and row["remaining_paisa"] == 300
        for row in latest["items"]
    )
    with Session(migrated_engine) as db:
        shop_id = db.scalar(select(Shop.id).where(Shop.owner_id == owners[0]))
        assert stock_position(db, shop_id, UUID(product_id)) == (1000, 200)
    assert pay(app, token, supplier_id, [(second["receipt_id"], 300)]).status_code == 201
    paid_receipt_return = call(
        app,
        token,
        f"/purchase-receipts/{second['receipt_id']}/returns",
        "POST",
        json={
            **body,
            "refund": money(300),
            "lines": [
                {"original_line_id": second["posted_lines"][0]["movement_id"], "quantity": "1"}
            ],
        },
    )
    assert paid_receipt_return.status_code == 201
    assert (
        paid_receipt_return.json()["payable_credit_paisa"]
        == paid_receipt_return.json()["payable_paisa"]
        == 0
    )
    assert paid_receipt_return.json()["refund_paisa"] == 300


@pytest.mark.integration
def test_return_atomic_rollback_and_concurrent_excess_protection(
    ledger_app, migrated_engine, owners
):
    app, (token, _), clock = ledger_app
    product_id = create_product(app, token, selling_price_paisa=100).json()["id"]
    supply(app, token, product_id, quantities_and_costs=[(1, 50)])
    assert activate(app, token).status_code == 200
    token = move_to_cutover(clock, migrated_engine, owners[0])
    sale = checkout(app, token, [item(product_id)], payments=[("cash", 100)]).json()
    line = sale["items"][0]["id"]
    key = uuid4()

    def fail_receipt(_mapper, _connection, receipt):
        if receipt.key == key:
            raise RuntimeError("synthetic receipt persistence failure")

    event.listen(LedgerWriteReceipt, "before_insert", fail_receipt)
    try:
        assert (
            return_sale(app, token, sale["id"], line, refund=money(100), key=key).status_code == 500
        )
    finally:
        event.remove(LedgerWriteReceipt, "before_insert", fail_receipt)
    with Session(migrated_engine) as db:
        for model in (SaleChange, SaleReturnLine):
            assert db.scalar(select(func.count()).select_from(model)) == 0
    ready = Barrier(2)

    def submit():
        ready.wait(timeout=5)
        return return_sale(app, token, sale["id"], line, refund=money(100))

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(submit) for _ in range(2)]
        assert sorted(attempt.result(timeout=15).status_code for attempt in attempts) == [201, 409]
