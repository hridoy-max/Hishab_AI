from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import event, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from table import LedgerWriteReceipt, Product, ProductReorderRevision, ProductUnit

from tests.test_ledger import call

pytest_plugins = ["tests.test_ledger"]

PRODUCT = {
    "name": "Synthetic bag",
    "base_unit": "piece",
    "precision": 0,
    "units": [{"name": "box", "base_quantity": "12.000", "confirmed": True}],
    "sku": "BAG-1",
    "barcode": "000123",
    "selling_price_paisa": 1000,
}


def create_product(app, token, key=None, **fields):
    return call(app, token, "/products", "POST", key, json={**PRODUCT, **fields})


def edit_product(app, token, product_id, expected_version, **changes):
    return call(
        app,
        token,
        f"/products/{product_id}",
        "PATCH",
        json={"expected_version": expected_version, "changed_fields": changes},
    )


@pytest.mark.integration
def test_reorder_settings_version_quantity_validation_and_unit_reconfirmation(
    ledger_app, migrated_engine
):
    app, (token, other), _ = ledger_app
    product = create_product(app, token).json()
    detail = f"/products/{product['id']}"
    path = f"{detail}/reorder-settings"
    settings = {
        "expected_version": 0,
        "expected_unit_version": product["unit_version"],
        "lead_time_days": 4,
        "target_cover_days": 7,
        "review_interval_days": 2,
        "safety_stock": "0.000",
        "minimum_order_quantity": "3",
        "pack_quantity": "2",
    }
    assert call(app, token, detail).json()["reorder_settings"] is None
    assert call(app, None, path, "PATCH", json=settings).status_code == 401
    assert call(app, other, path, "PATCH", json=settings).status_code == 404
    for invalid in (
        {"pack_quantity": "0"},
        {"pack_quantity": "1.5"},
        {"minimum_order_quantity": 3},
        {"lead_time_days": True},
        {"target_cover_days": 367},
    ):
        assert call(app, token, path, "PATCH", json={**settings, **invalid}).status_code == 422
    saved = call(app, token, path, "PATCH", json=settings)
    assert saved.status_code == 200, saved.text
    first = saved.json()
    assert first["version"] == 1 and first["safety_stock"] == "0"
    assert call(app, token, path, "PATCH", json=settings).status_code == 409
    settings["expected_version"] = 1
    assert call(app, token, path, "PATCH", json=settings).json() == first
    assert call(app, token, detail).json()["reorder_settings"] == first
    changed = edit_product(
        app, token, product["id"], product["version"], base_unit="kg", precision=3, units=[]
    )
    assert changed.status_code == 200, changed.text
    prior = call(app, token, detail).json()["reorder_settings"]
    assert prior["needs_reconfirmation"] and prior["base_unit"] == "piece"
    assert call(app, token, path, "PATCH", json=settings).status_code == 409
    settings.update(expected_unit_version=changed.json()["unit_version"], safety_stock="0.125")
    saved = call(app, token, path, "PATCH", json=settings)
    assert saved.status_code == 200, saved.text
    second = saved.json()
    assert second["version"] == 2 and second["safety_stock"] == "0.125"
    assert not second["needs_reconfirmation"] and second["base_unit"] == "kg"
    archived = edit_product(app, token, product["id"], changed.json()["version"], archived=True)
    assert archived.status_code == 200
    assert (
        call(app, token, path, "PATCH", json={**settings, "expected_version": 2}).status_code == 409
    )
    with Session(migrated_engine) as db:
        revisions = db.scalars(
            select(ProductReorderRevision).order_by(ProductReorderRevision.version)
        ).all()
        assert [row.safety_stock_milli for row in revisions] == [0, 125]


@pytest.mark.contract
def test_codes_replay_and_tenant_isolation(ledger_app):
    app, (token, other), _ = ledger_app
    key = uuid4()
    created = create_product(app, token, key)
    assert created.status_code == 201, created.text
    product = created.json()
    assert product["barcode"] == "000123" and product["unit_version"] == 1
    assert product["units"] == [{"name": "box", "base_quantity": "12", "confirmed": True}]
    replay = create_product(
        app, token, key, units=[{"name": "box", "base_quantity": "12", "confirmed": True}]
    )
    assert replay.content == created.content and replay.headers["idempotent-replay"] == "true"
    assert create_product(app, token, key, name="Different").json()["error"]["code"] == "KEY_REUSED"
    assert (
        create_product(app, token, sku="bag-1", barcode=None).json()["error"]["code"]
        == "SKU_EXISTS"
    )
    assert create_product(app, token, sku=None).json()["error"]["code"] == "BARCODE_EXISTS"
    assert call(app, other, f"/products/{product['id']}").status_code == 404
    assert edit_product(app, other, product["id"], 1, name="Foreign").status_code == 404
    assert call(app, other, "/products", params={"q": "000123"}).json()["items"] == []
    assert create_product(app, other, key).status_code == 201
    assert call(app, token, "/products", params={"q": "bag-1"}).json()["items"] == [product]
    assert call(app, token, "/products", params={"q": "%"}).json()["items"] == []
    assert call(app, None, "/products").status_code == 401


@pytest.mark.contract
def test_exact_quantities_validation_and_catalog_limits(ledger_app, migrated_engine):
    app, (token, _), _ = ledger_app
    unit = {"name": "pack", "base_quantity": "0.125", "confirmed": True}
    assert (
        create_product(app, token, units=[unit]).json()["error"]["code"] == "INVALID_UNIT_PRECISION"
    )
    assert (
        create_product(app, token, precision=1).json()["error"]["code"] == "INVALID_UNIT_PRECISION"
    )
    for value in (0, 0.125, "0", "-1", "1e-3", "0.1234", "9223372036854775.808"):
        assert (
            create_product(
                app, token, base_unit="kg", precision=3, units=[{**unit, "base_quantity": value}]
            ).status_code
            == 422
        )
    assert create_product(app, token, units=[{**unit, "confirmed": False}]).status_code == 422
    assert create_product(app, token, precision=True).status_code == 422
    assert create_product(app, token, selling_price_paisa=1.0).status_code == 422
    assert create_product(app, token, barcode=123).status_code == 422
    assert (
        create_product(
            app, token, units=[{"name": "Piece", "base_quantity": "1", "confirmed": True}]
        ).json()["error"]["code"]
        == "DUPLICATE_UNIT"
    )
    result = create_product(app, token, base_unit="kg", precision=3, units=[unit])
    assert result.status_code == 201
    assert result.json()["units"][0]["base_quantity"] == "0.125"
    with Session(migrated_engine) as db:
        assert db.scalar(select(ProductUnit.base_quantity_milli)) == 125
    maximum = create_product(
        app,
        token,
        sku=None,
        barcode=None,
        base_unit="kg",
        precision=3,
        units=[{**unit, "base_quantity": "9223372036854775.807"}],
    )
    assert maximum.status_code == 201
    assert maximum.json()["units"][0]["base_quantity"] == "9223372036854775.807"


@pytest.mark.integration
def test_product_edits_advance_only_changed_unit_versions_and_keep_history(
    ledger_app, migrated_engine
):
    app, (token, _), _ = ledger_app
    product_id = create_product(app, token).json()["id"]
    named = edit_product(app, token, product_id, 1, name="Renamed product")
    assert (named.json()["version"], named.json()["unit_version"]) == (2, 1)
    stale = edit_product(app, token, product_id, 1, name="Stale")
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "VERSION_CONFLICT"
    assert (
        edit_product(app, token, product_id, 2, base_unit="kg").json()["error"]["code"]
        == "UNITS_CONFIRMATION_REQUIRED"
    )
    revised = edit_product(
        app,
        token,
        product_id,
        2,
        base_unit="kg",
        precision=3,
        units=[
            {"name": "pack", "base_quantity": "0.625", "confirmed": True},
        ],
    )
    assert revised.status_code == 200
    assert (revised.json()["version"], revised.json()["unit_version"]) == (3, 2)
    assert revised.json()["units"][0]["base_quantity"] == "0.625"
    with Session(migrated_engine) as db:
        rows = db.execute(
            select(ProductUnit.unit_version, ProductUnit.base_quantity_milli).order_by(
                ProductUnit.unit_version
            )
        )
        assert rows.all() == [(1, 12000), (2, 625)]
    add_to_historical_version = (
        "INSERT INTO product_units SELECT shop_id, product_id, unit_version, 'extra', 'extra', 1000 "
        "FROM product_units WHERE unit_version = 1"
    )
    for statement in (
        "UPDATE product_units SET base_quantity_milli = 2000",
        "DELETE FROM product_unit_versions",
        add_to_historical_version,
    ):
        with pytest.raises(IntegrityError), migrated_engine.begin() as connection:
            connection.execute(text(statement))
    assert edit_product(app, token, product_id, 3, archived=True).json()["archived"]
    assert call(app, token, "/products").json()["items"] == []
    assert (
        call(app, token, "/products", params={"archived": True}).json()["items"][0]["id"]
        == product_id
    )
    assert create_product(app, token, barcode=None).json()["error"]["code"] == "SKU_EXISTS"


@pytest.mark.contract
def test_supplier_duplicates_search_cursor_and_validation(ledger_app):
    app, (token, other), _ = ledger_app
    supplier = {
        "name": "Synthetic supplier",
        "phone": "+8801712345678",
        "label": "Dry goods",
        "terms": "Payment on delivery",
        "lead_time_days": 3,
    }
    key = uuid4()
    initial = call(app, token, "/suppliers", "POST", key, json=supplier)
    second = call(app, token, "/suppliers", "POST", json=supplier)
    assert initial.status_code == second.status_code == 201
    assert initial.json()["id"] != second.json()["id"]
    replay = call(app, token, "/suppliers", "POST", key, json=supplier)
    assert replay.content == initial.content and replay.headers["idempotent-replay"] == "true"
    for change in (
        {"phone": 123},
        {"phone": "wrong"},
        {"lead_time_days": -1},
        {"lead_time_days": True},
    ):
        assert (
            call(app, token, "/suppliers", "POST", json={**supplier, **change}).status_code == 422
        )
    first_page = call(app, token, "/suppliers", params={"q": "SYNTHETIC", "limit": 1}).json()
    cursor = first_page["next_cursor"]
    assert (
        call(app, other, "/suppliers", params={"cursor": cursor, "q": "synthetic"}).status_code
        == 400
    )
    assert call(app, other, "/suppliers").json()["items"] == []
    next_page = call(app, token, "/suppliers", params={"cursor": cursor, "q": "synthetic"}).json()
    assert {page["items"][0]["id"] for page in (first_page, next_page)} == {
        initial.json()["id"],
        second.json()["id"],
    }
    assert next_page["items"][0]["phone"] == supplier["phone"] and next_page["next_cursor"] is None
    assert call(app, token, "/auth/logout", "POST").status_code == 204
    assert call(app, token, "/suppliers").status_code == 401


@pytest.mark.integration
def test_duplicate_code_writes_serialize_and_receipt_failure_rolls_back(
    ledger_app, migrated_engine
):
    app, (token, _), _ = ledger_app
    key = uuid4()

    def fail_receipt(*_):
        raise RuntimeError("synthetic catalog receipt failure")

    event.listen(LedgerWriteReceipt, "before_insert", fail_receipt)
    try:
        assert create_product(app, token, key).status_code == 500
    finally:
        event.remove(LedgerWriteReceipt, "before_insert", fail_receipt)
    with Session(migrated_engine) as db:
        assert list(db.scalars(select(Product))) == []
        assert list(db.scalars(select(ProductUnit))) == []

    ready = Barrier(2)

    def submit(attempt_key):
        ready.wait(timeout=5)
        return create_product(app, token, attempt_key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(submit, attempt_key) for attempt_key in (key, uuid4())]
        winner, loser = sorted(
            (attempt.result(timeout=15) for attempt in attempts),
            key=lambda result: result.status_code,
        )
    assert winner.status_code == 201
    assert loser.status_code == 409 and loser.json()["error"]["code"] == "SKU_EXISTS"
    assert len(call(app, token, "/products").json()["items"]) == 1
