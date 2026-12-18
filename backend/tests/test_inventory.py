from uuid import UUID, uuid4

import pytest
from ledger import business_date_at, datetime_at
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from stock_alerts import alert_targets, refresh_product_alerts

from tests.test_auth import NOW
from tests.test_catalog import create_product
from tests.test_ledger import call
from tests.test_purchasing import order, receive, received, supplier
from tests.test_returns import money, return_sale
from tests.test_sales import CUTOVER, activate, checkout, item, move_to_cutover

pytest_plugins = ["tests.test_ledger"]
TODAY = business_date_at(NOW).isoformat()


def adjust(app, token, product, kind, qty, *, version=0, key=None, **fields):
    return call(
        app,
        token,
        "/inventory/adjustments",
        "POST",
        key,
        json={
            "product_id": product,
            "kind": kind,
            "quantity": qty,
            "unit": "piece",
            "unit_version": 1,
            "expected_version": version,
            "expected_business_date": TODAY,
            "reason": "Synthetic verified stock observation",
            **fields,
        },
    )


def summary(app, token, product):
    response = call(app, token, "/inventory/summary", params={"product_id": product})
    assert response.status_code == 200, response.text
    return response.json()["items"][0]


@pytest.mark.integration
def test_stockout_notifications_keep_interaction_separate_and_open_again_on_depletion(
    ledger_app, migrated_engine
):
    app, (token, other), clock = ledger_app
    product = create_product(app, token).json()["id"]
    factory = sessionmaker(bind=migrated_engine)
    [target] = alert_targets(factory)
    assert target.id == UUID(product)

    def evaluate():
        refresh_product_alerts(factory, *target, clock=lambda: clock[0])

    path = "/notifications"
    assert call(app, None, path).status_code == 401
    evaluate()
    assert call(app, token, path).json()["items"] == []
    assert adjust(app, token, product, "count", "0").status_code == 201
    evaluate()
    evaluate()
    [episode] = call(app, token, path).json()["items"]
    assert episode["kind"] == "stockout" and episode["condition_status"] == "active"
    assert episode["version"] == 1
    notification = f"{path}/{episode['id']}"
    assert call(app, other, path).json()["items"] == []
    assert (
        call(
            app, other, notification, "PATCH", json={"action": "read", "expected_version": 1}
        ).status_code
        == 404
    )
    read = call(app, token, notification, "PATCH", json={"action": "read", "expected_version": 1})
    assert read.status_code == 200 and read.json()["read_at"]
    assert call(app, token, path, params={"status": "unread"}).json()["items"] == []
    pending = {
        "action": "snooze",
        "expected_version": 2,
        "until": datetime_at(clock[0] + 5_000_000).isoformat(),
    }
    assert (
        call(app, token, notification, "PATCH", json={**pending, "expected_version": 1}).status_code
        == 409
    )
    assert (
        call(
            app,
            token,
            notification,
            "PATCH",
            json={**pending, "until": datetime_at(clock[0]).isoformat()},
        ).status_code
        == 409
    )
    assert call(app, token, notification, "PATCH", json=pending).json()["snoozed_until"]
    assert call(app, token, path).json()["items"] == []
    assert (
        call(app, token, path, params={"status": "snoozed"}).json()["items"][0]["id"]
        == episode["id"]
    )
    clock[0] += 5_000_000
    assert call(app, token, path).json()["items"][0]["id"] == episode["id"]
    dismissed = call(
        app, token, notification, "PATCH", json={"action": "dismiss", "expected_version": 3}
    ).json()
    assert dismissed["dismissed_at"] and dismissed["condition_status"] == "active"
    evaluate()
    assert call(app, token, path).json()["items"] == []
    assert len(call(app, token, path, params={"status": "all"}).json()["items"]) == 1

    assert (
        adjust(
            app, token, product, "count", "5", version=summary(app, token, product)["stock_version"]
        ).status_code
        == 201
    )
    evaluate()
    assert (
        call(app, token, path, params={"status": "resolved"}).json()["items"][0]["id"]
        == episode["id"]
    )
    assert (
        adjust(
            app, token, product, "count", "0", version=summary(app, token, product)["stock_version"]
        ).status_code
        == 201
    )
    evaluate()
    [reopened] = call(app, token, path).json()["items"]
    assert reopened["id"] != episode["id"] and reopened["read_at"] is None
    first = call(app, token, path, params={"status": "all", "limit": 1}).json()
    second = call(
        app, token, path, params={"status": "all", "limit": 1, "cursor": first["next_cursor"]}
    ).json()
    assert {first["items"][0]["id"], second["items"][0]["id"]} == {episode["id"], reopened["id"]}
    assert call(app, token, path, params={"cursor": first["next_cursor"]}).status_code == 400


@pytest.mark.integration
def test_opening_count_damage_and_history_are_rebuildable(ledger_app, migrated_engine):
    app, (token, other), _ = ledger_app
    product = create_product(app, token).json()["id"]
    key = uuid4()
    opening = adjust(app, token, product, "opening", "3", key=key)
    assert opening.status_code == 201, opening.text
    data = opening.json()["inventory"]
    assert data["unknown_cost_quantity"] == "3" and data["carrying_value_paisa"] is None
    assert adjust(app, token, product, "opening", "3", key=key).content == opening.content
    assert (
        adjust(app, token, product, "opening", "1", version=data["stock_version"]).json()["error"][
            "code"
        ]
        == "OPENING_STOCK_EXISTS"
    )
    assert adjust(app, token, product, "count", "5").json()["error"]["code"] == "VERSION_CONFLICT"
    surplus = adjust(
        app, token, product, "count", "5", version=data["stock_version"], value_paisa=50
    ).json()
    assert surplus["inventory"]["known_carrying_value_paisa"] == 50
    damaged = adjust(
        app, token, product, "damage", "4", version=surplus["inventory"]["stock_version"]
    ).json()
    assert damaged["inventory"]["sellable_quantity"] == "1"
    assert damaged["movement"]["unknown_loss_quantity"] == "3"
    assert damaged["movement"]["known_loss_paisa"] == 25
    matched = adjust(
        app, token, product, "count", "1", version=damaged["inventory"]["stock_version"]
    ).json()
    assert matched["movement"]["quantity_delta"] == "0"
    assert matched["inventory"]["stock_version"] != damaged["inventory"]["stock_version"]
    zeroed = adjust(
        app, token, product, "count", "0", version=matched["inventory"]["stock_version"]
    ).json()
    assert (
        zeroed["inventory"]["sellable_quantity"] == "0"
        and zeroed["inventory"]["carrying_value_paisa"] == 0
    )
    path = f"/inventory/products/{product}/movements"
    page = call(app, token, path, params={"limit": 2}).json()
    next_page = call(app, token, path, params={"cursor": page["next_cursor"]}).json()
    assert [row["kind"] for row in page["items"] + next_page["items"]] == [
        "count",
        "count",
        "damage",
        "count",
        "opening",
    ]
    assert call(app, other, path).status_code == 404
    assert call(app, None, "/inventory/summary").status_code == 401
    with (
        pytest.raises(IntegrityError, match="append-only inventory"),
        migrated_engine.begin() as connection,
    ):
        connection.execute(text("DELETE FROM inventory_adjustments"))


@pytest.mark.integration
def test_mixed_stock_sale_return_and_known_only_supplier_return(
    ledger_app, migrated_engine, owners
):
    app, (token, _), clock = ledger_app
    product = create_product(app, token, selling_price_paisa=100).json()["id"]
    assert adjust(app, token, product, "opening", "2").status_code == 201
    purchase = order(app, token, supplier(app, token), product, quantity="3", unit="piece")
    receipt = receive(app, token, purchase, [received(purchase, quantity="2", cost=90)]).json()
    before = summary(app, token, product)
    assert before["open_order_quantity"] == "1" and before["sellable_quantity"] == "4"
    assert activate(app, token).status_code == 200
    token = move_to_cutover(clock, migrated_engine, owners[0])
    sale = checkout(app, token, [item(product, quantity="3")], payments=[("cash", 300)]).json()
    assert sale["cost_of_goods_paisa"] is None and sale["known_cost_of_goods_paisa"] == 45
    assert sale["items"][0]["unknown_cost_quantity"] == "2"
    performance = call(
        app,
        token,
        "/reports/product-performance",
        params={
            "product_id": product,
            "date_from": CUTOVER.isoformat(),
            "date_to": CUTOVER.isoformat(),
        },
    )
    assert performance.status_code == 200, performance.text
    report = performance.json()
    assert report["known_cost_of_goods_paisa"] == 45 and report["unknown_sale_cost_quantity"] == "2"
    assert report["cost_of_goods_paisa"] is None and report["gross_profit_paisa"] is None
    line = sale["items"][0]["id"]
    partial = return_sale(app, token, sale["id"], line, quantity="1", refund=money(100)).json()
    assert partial["lines"][0]["unknown_cost_quantity"] == "1"
    path = f"/purchase-receipts/{receipt['receipt_id']}/returns"
    supplier_return = call(
        app,
        token,
        path,
        "POST",
        json={
            "expected_version": 1,
            "expected_business_date": CUTOVER.isoformat(),
            "reason": "Synthetic supplier stock check",
            "lines": [
                {"original_line_id": receipt["posted_lines"][0]["movement_id"], "quantity": "2"}
            ],
        },
    )
    assert supplier_return.json()["error"]["code"] == "INSUFFICIENT_KNOWN_COST_STOCK"
    final = return_sale(
        app, token, sale["id"], line, version=2, quantity="2", refund=money(200)
    ).json()
    assert final["lines"][0]["unknown_cost_quantity"] == "1"
    assert final["lines"][0]["cost_paisa"] == 45
    after = summary(app, token, product)
    assert after["sellable_quantity"] == "4" and after["unknown_cost_quantity"] == "2"
    report = call(app, token, "/reports/daily").json()
    assert report["cost_of_goods_paisa"] is None and report["cost_of_goods_complete"] is False


@pytest.mark.contract
def test_explicit_zero_cost_and_invalid_observations(ledger_app):
    app, (token, _), _ = ledger_app
    product = create_product(app, token).json()["id"]
    zero_value = adjust(app, token, product, "opening", "1", value_paisa=0).json()["inventory"]
    assert zero_value["unknown_cost_quantity"] == "0" and zero_value["carrying_value_paisa"] == 0
    version = zero_value["stock_version"]
    assert (
        adjust(app, token, product, "damage", "2", version=version).json()["error"]["code"]
        == "INSUFFICIENT_STOCK"
    )
    assert (
        adjust(app, token, product, "damage", "1", version=version, value_paisa=1).status_code
        == 422
    )
    assert adjust(app, token, product, "count", 0, version=version).status_code == 422
    assert (
        adjust(app, token, product, "count", "1", version=version, unit_version=2).status_code
        == 409
    )
