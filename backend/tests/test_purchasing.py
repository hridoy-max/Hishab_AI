from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from ledger import business_date_at
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from table import (
    InventoryMovement,
    LedgerEntry,
    LedgerWriteReceipt,
    PurchaseInvoice,
    PurchaseReceipt,
    ReceivingReview,
)

from tests.test_auth import NOW
from tests.test_catalog import create_product, edit_product
from tests.test_ledger import call

pytest_plugins = ["tests.test_ledger"]
TODAY = business_date_at(NOW).isoformat()


def supplier(app, token, name="Synthetic wholesaler"):
    result = call(app, token, "/suppliers", "POST", json={"name": name})
    assert result.status_code == 201
    return result.json()["id"]


def order(app, token, supplier_id, product_id, *, quantity="4", unit="box"):
    result = call(
        app,
        token,
        "/purchases",
        "POST",
        json={
            "supplier_id": supplier_id,
            "items": [
                {
                    "product_id": product_id,
                    "unit_version": 1,
                    "unit": unit,
                    "quantity": quantity,
                    "estimated_cost_paisa": 8000,
                }
            ],
        },
    )
    assert result.status_code == 201, result.text
    return result.json()


def receive(
    app,
    token,
    purchase,
    items,
    *,
    invoice="INV-001",
    version=1,
    key=None,
    reconciled=True,
    date=TODAY,
):
    return call(
        app,
        token,
        f"/purchases/{purchase['id']}/receive",
        "POST",
        key,
        json={
            "invoice_ref": invoice,
            "expected_version": version,
            "expected_business_date": date,
            "charges_reconciled": reconciled,
            "items": items,
        },
    )


def received(purchase, *, line="1", quantity="1", cost=1800, **kwargs):
    return {
        "order_line_id": purchase["items"][0]["id"],
        "invoice_line": line,
        "quantity": quantity,
        "cost_paisa": cost,
        "confirmed": True,
        "invoice_line_complete": True,
        **kwargs,
    }


def pay(app, token, supplier_id, allocations, *, amount=None, key=None, method="bkash"):
    return call(
        app,
        token,
        "/supplier-payments",
        "POST",
        key,
        json={
            "supplier_id": supplier_id,
            "method": method,
            "expected_business_date": TODAY,
            "amount_paisa": sum(value for _, value in allocations) if amount is None else amount,
            "allocations": [
                {"receipt_id": tenant_receipt, "amount_paisa": value}
                for tenant_receipt, value in allocations
            ],
        },
    )


def ledger_report(app, token, supplier_id, **params):
    return call(app, token, f"/suppliers/{supplier_id}/ledger", params=params)


@pytest.mark.contract
def test_purchase_reads_paginate_and_isolate_shop(ledger_app):
    app, (token, other), _ = ledger_app
    supplier_id = supplier(app, token)
    product_id = create_product(app, token).json()["id"]
    purchases = [order(app, token, supplier_id, product_id) for _ in range(2)]
    first = call(app, token, "/purchases", params={"limit": 1}).json()
    second = call(
        app, token, "/purchases", params={"limit": 1, "cursor": first["next_cursor"]}
    ).json()
    assert {first["items"][0]["id"], second["items"][0]["id"]} == {item["id"] for item in purchases}
    assert first["items"][0]["supplier_name"] == "Synthetic wholesaler"
    assert second["next_cursor"] is None
    assert call(app, other, "/purchases").json()["items"] == []
    assert (
        call(app, other, "/purchases", params={"cursor": first["next_cursor"]}).status_code == 400
    )
    assert call(app, other, f"/purchases/{purchases[0]['id']}").status_code == 404
    assert call(app, "invalid", "/purchases").status_code == 401


@pytest.mark.integration
def test_purchase_detail_restores_remaining_receipts_and_open_review_leaves(ledger_app):
    app, (token, _), _ = ledger_app
    supplier_id = supplier(app, token)
    product = create_product(app, token).json()
    purchase = order(app, token, supplier_id, product["id"])
    path = f"/purchases/{purchase['id']}"
    first = receive(
        app,
        token,
        purchase,
        [
            received(purchase),
            received(purchase, line="2", cost=None),
            received(purchase, line="3", cost=None),
        ],
    ).json()
    reviews = first["pending_lines"]
    updated = receive(
        app,
        token,
        purchase,
        [received(purchase, line="2", cost=0, review_id=reviews[0]["review_id"])],
        version=first["order"]["version"],
    ).json()
    second = receive(
        app,
        token,
        purchase,
        [
            received(purchase, line="3", cost=None, review_id=reviews[1]["review_id"]),
            received(purchase, line="4", cost=None),
        ],
        version=updated["order"]["version"],
    ).json()
    detail = call(app, token, path, params={"review_limit": 1}).json()
    next_page = call(
        app, token, path, params={"review_cursor": detail["next_review_cursor"]}
    ).json()
    assert detail["version"] == second["order"]["version"]
    assert detail["status"] == "partially_received"
    assert detail["items"][0]["remaining_base_quantity"] == "24"
    assert detail["product_names"] == {product["id"]: product["name"]}
    assert detail["latest_receipt"]["receipt_id"] == second["receipt_id"]
    assert detail["latest_receipt"]["posted_line_count"] == 0
    pending = detail["pending_reviews"] + next_page["pending_reviews"]
    assert {item["review_id"] for item in pending} == {
        item["review_id"] for item in second["pending_lines"]
    }
    assert all(item["invoice_ref"] == "INV-001" for item in pending)
    other_order = order(app, token, supplier_id, product["id"])
    assert (
        call(
            app,
            token,
            f"/purchases/{other_order['id']}",
            params={"review_cursor": detail["next_review_cursor"]},
        ).status_code
        == 400
    )


@pytest.mark.integration
def test_mixed_receiving_keeps_pending_stock_out_and_preserves_historical_conversion(
    ledger_app, migrated_engine
):
    app, (token, _), _clock = ledger_app
    supplier_id = supplier(app, token)
    product_id = create_product(app, token).json()["id"]
    purchase = order(app, token, supplier_id, product_id)
    assert purchase["status"] == "open" and purchase["items"][0]["base_quantity"] == "48"
    assert ledger_report(app, token, supplier_id).json()["payable_paisa"] == 0
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(InventoryMovement)) == 0

    update = edit_product(
        app,
        token,
        product_id,
        1,
        units=[
            {"name": "box", "base_quantity": "20", "confirmed": True},
        ],
    )
    assert update.status_code == 200 and update.json()["unit_version"] == 2
    stale_order = call(
        app,
        token,
        "/purchases",
        "POST",
        json={
            "supplier_id": supplier_id,
            "items": [
                {"product_id": product_id, "unit_version": 1, "unit": "box", "quantity": "4"}
            ],
        },
    )
    assert stale_order.json()["error"]["code"] == "PRODUCT_UNIT_VERSION_CONFLICT"
    assert (
        edit_product(app, token, product_id, 2, base_unit="kg", units=[]).json()["error"]["code"]
        == "PRODUCT_UNIT_IN_USE"
    )

    key = uuid4()
    items = [received(purchase), received(purchase, line="2", quantity="3", cost=None)]
    partial = receive(app, token, purchase, items, key=key)
    assert partial.status_code == 201, partial.text
    data = partial.json()
    assert data["posted_lines"][0]["base_quantity"] == "12"
    assert data["pending_lines"][0]["reason"] == "QUANTITY_OR_COST_REQUIRED"
    assert data["order"]["status"] == "partially_received"
    assert data["order"]["items"][0]["remaining_base_quantity"] == "36"
    assert data["receipt_payable_paisa"] == data["supplier_payable_paisa"] == 1800
    replay = receive(app, token, purchase, items, key=key)
    assert replay.content == partial.content and replay.headers["idempotent-replay"] == "true"
    assert (
        receive(app, token, purchase, [received(purchase)], version=2).json()["error"]["code"]
        == "INVOICE_LINE_POSTED"
    )

    review_id = data["pending_lines"][0]["review_id"]
    second_item = received(purchase, line="2", quantity="3", cost=6600, review_id=review_id)
    final = receive(app, token, purchase, [second_item], invoice="inv-001", version=2)
    assert final.status_code == 201, final.text
    assert final.json()["order"]["status"] == "received"
    assert (
        final.json()["receipt_payable_paisa"] == 6600
        and final.json()["supplier_payable_paisa"] == 8400
    )
    assert final.json()["posted_lines"][0]["base_quantity"] == "36"
    assert (
        receive(app, token, purchase, [second_item], version=3).json()["error"]["code"]
        == "REVIEW_RESOLVED"
    )
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.sum(InventoryMovement.quantity_milli))) == 48_000
        assert db.scalar(select(func.sum(InventoryMovement.cost_paisa))) == 8400
        assert db.scalar(select(func.count()).select_from(PurchaseInvoice)) == 1
        assert db.scalar(select(func.count()).select_from(ReceivingReview)) == 3


@pytest.mark.contract
def test_review_reasons_version_and_supplier_invoice_scope(ledger_app):
    app, (token, other), _clock = ledger_app
    supplier_id = supplier(app, token)
    product_id = create_product(app, token).json()["id"]
    purchase = order(app, token, supplier_id, product_id)
    only_pending = receive(app, token, purchase, [received(purchase, invoice_line_complete=False)])
    assert only_pending.status_code == 201
    assert only_pending.json()["posted_lines"] == []
    assert only_pending.json()["pending_lines"][0]["reason"] == "INVOICE_LINE_INCOMPLETE"
    assert only_pending.json()["supplier_payable_paisa"] == 0
    assert (
        receive(app, token, purchase, [received(purchase)], version=1).json()["error"]["code"]
        == "VERSION_CONFLICT"
    )
    assert receive(app, other, purchase, [received(purchase)]).status_code == 404
    assert ledger_report(app, other, supplier_id).status_code == 404
    for invalid_quantity in ("1e1", "1-1", "0", 1, 0.125, "0.0001"):
        invalid = receive(
            app, token, purchase, [received(purchase, quantity=invalid_quantity)], version=2
        )
        assert invalid.status_code == 422, invalid.text

    pending = receive(
        app,
        token,
        purchase,
        [
            received(purchase, line="2", quantity="5"),
            received(purchase, line="3", quantity="0.001"),
            received(purchase, line="4", order_line_id=str(uuid4())),
        ],
        version=2,
    ).json()
    assert [item["reason"] for item in pending["pending_lines"]] == [
        "QUANTITY_EXCEEDS_ORDER",
        "QUANTITY_NOT_REPRESENTABLE",
        "UNMATCHED_ORDER_LINE",
    ]
    assert pending["receipt_payable_paisa"] == 0
    unbalanced = receive(app, token, purchase, [received(purchase)], version=3, reconciled=False)
    assert unbalanced.json()["pending_lines"][0]["reason"] == "CHARGES_UNRECONCILED"
    assert (
        receive(app, token, purchase, [received(purchase)], version=4, date="2000-01-01").json()[
            "error"
        ]["code"]
        == "BUSINESS_DATE_CHANGED"
    )
    assert receive(app, token, purchase, [received(purchase)], version=4).status_code == 201
    second = order(app, token, supplier_id, product_id)
    assert (
        receive(app, token, second, [received(second, line="2")]).json()["error"]["code"]
        == "INVOICE_ORDER_CONFLICT"
    )


@pytest.mark.integration
def test_payments_are_allocated_by_receipt_and_do_not_add_an_expense(ledger_app, migrated_engine):
    app, (token, other), _clock = ledger_app
    supplier_id = supplier(app, token)
    product_id = create_product(app, token).json()["id"]
    purchase = order(app, token, supplier_id, product_id)
    first = receive(app, token, purchase, [received(purchase, cost=900)]).json()["receipt_id"]
    second = receive(
        app, token, purchase, [received(purchase, line="2", cost=500)], version=2
    ).json()["receipt_id"]
    assert (
        pay(app, token, supplier_id, [(first, 901)]).json()["error"]["code"]
        == "AMOUNT_EXCEEDS_PAYABLE"
    )
    assert pay(app, token, supplier_id, [(first, 90)], amount=80).status_code == 422
    assert pay(app, token, supplier_id, [(first, 90)], method="other").status_code == 422
    assert pay(app, other, supplier_id, [(first, 90)]).status_code == 404
    foreign_supplier = supplier(app, token, "Another wholesaler")
    assert pay(app, token, foreign_supplier, [(first, 90)]).status_code == 404
    key = uuid4()
    settlement = pay(app, token, supplier_id, [(first, 700), (second, 200)], key=key)
    assert settlement.status_code == 201 and settlement.json()["payable_paisa"] == 500
    replay = pay(app, token, supplier_id, [(second, 200), (first, 700)], key=key)
    assert replay.content == settlement.content and replay.headers["idempotent-replay"] == "true"
    latest = ledger_report(app, token, supplier_id, limit=1).json()
    assert latest["payable_paisa"] == 500 and latest["items"][0]["kind"] == "payment"
    rest = ledger_report(app, token, supplier_id, cursor=latest["next_cursor"]).json()
    assert {item["id"]: item["remaining_paisa"] for item in rest["items"]} == {
        first: 200,
        second: 300,
    }
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(LedgerEntry)) == 0
    assert pay(app, token, supplier_id, [(first, 200), (second, 300)]).json()["payable_paisa"] == 0


@pytest.mark.integration
def test_atomic_receiving_rollback_and_racing_payment(ledger_app, migrated_engine):
    app, (token, _), _clock = ledger_app
    supplier_id = supplier(app, token)
    purchase = order(app, token, supplier_id, create_product(app, token).json()["id"])
    key = uuid4()

    def fail_receipt(_mapper, _connection, row):
        if row.key == key:
            raise RuntimeError("synthetic receiving receipt failure")

    event.listen(LedgerWriteReceipt, "before_insert", fail_receipt)
    try:
        assert (
            receive(app, token, purchase, [received(purchase, cost=1000)], key=key).status_code
            == 500
        )
    finally:
        event.remove(LedgerWriteReceipt, "before_insert", fail_receipt)
    with Session(migrated_engine) as db:
        for model in (PurchaseInvoice, PurchaseReceipt, InventoryMovement, ReceivingReview):
            assert db.scalar(select(func.count()).select_from(model)) == 0

    ready = Barrier(2)

    def receive_once():
        ready.wait(timeout=5)
        return receive(app, token, purchase, [received(purchase, cost=1000)], key=key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(receive_once) for _ in range(2)]
        results = [attempt.result(timeout=15) for attempt in attempts]
    assert results[0].content == results[1].content and results[0].status_code == 201
    assert sum("idempotent-replay" in result.headers for result in results) == 1
    receipt_id = results[0].json()["receipt_id"]
    ready = Barrier(2)

    def settle():
        ready.wait(timeout=5)
        return pay(app, token, supplier_id, [(receipt_id, 700)])

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(settle) for _ in range(2)]
        assert sorted(attempt.result(timeout=15).status_code for attempt in attempts) == [201, 409]
    assert ledger_report(app, token, supplier_id).json()["payable_paisa"] == 300
    with (
        pytest.raises(IntegrityError, match="append-only purchasing"),
        migrated_engine.begin() as connection,
    ):
        connection.execute(text("UPDATE inventory_movements SET cost_paisa = 1"))
