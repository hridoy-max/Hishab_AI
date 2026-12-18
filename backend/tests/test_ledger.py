from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from auth.auth import utc_now_us
from ledger import business_date_at
from routers.ledger import live_clock
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from table import Customer, CustomerAllocation, LedgerEntry, LedgerWriteReceipt

from tests.test_auth import NOW, issued
from tests.test_shops import create as bootstrap
from tests.test_signup_http import request

pytest_plugins = ["tests.test_auth"]


@pytest.fixture
def ledger_app(auth_app, migrated_engine, owners):
    clock = [NOW]
    auth_app.dependency_overrides[utc_now_us] = lambda: clock[0]
    auth_app.dependency_overrides[live_clock] = lambda: lambda: clock[0]
    tokens = [issued(migrated_engine, owner).token for owner in owners]
    for token in tokens:
        assert bootstrap(auth_app, token, uuid4()).status_code == 201
    return auth_app, tokens, clock


def call(app, token, path, method="GET", key=None, **kwargs):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    if method == "POST":
        headers["Idempotency-Key"] = str(key or uuid4())
    return request(app, "/api/v1" + path, method=method, headers=headers, **kwargs)


def customer(app, token, opening=0, **kwargs):
    body = {
        "name": "Synthetic customer",
        "opening_due_paisa": opening,
        "expected_business_date": business_date_at(NOW).isoformat(),
        **kwargs,
    }
    result = call(app, token, "/customers", "POST", json=body)
    assert result.status_code == 201, result.text
    return result.json()


def posting(app, token, kind, amount, *, customer_id=None, key=None, day=None, **kwargs):
    payload = {
        "kind": kind,
        "amount_paisa": amount,
        "expected_business_date": day or business_date_at(NOW).isoformat(),
        **kwargs,
    }
    if customer_id is not None:
        payload["customer_id"] = customer_id
    return call(app, token, "/entries", "POST", key, json=payload)


@pytest.mark.contract
def test_opening_fifo_credit_adjustments_and_full_balance(ledger_app):
    app, (token, _), _clock = ledger_app
    first = customer(app, token, 300, phone="+8801712345678")
    zero = customer(app, token, 0)
    own_id = first["id"]
    assert first["balance_paisa"] == 300 and first["phone_last4"] == "5678"
    assert "phone" not in first
    assert call(app, token, f"/customers/{own_id}").json()["phone"] == "+8801712345678"
    empty = call(app, token, f"/customers/{zero['id']}/ledger").json()
    assert empty["items"] == [] and empty["balance_paisa"] == 0
    forbidden = posting(app, token, "opening", 100, customer_id=zero["id"])
    assert forbidden.status_code == 422
    opening = call(app, token, f"/customers/{own_id}/ledger").json()["items"][0]
    sale = posting(app, token, "credit_sale", 700, customer_id=own_id)
    assert sale.status_code == 201, sale.text
    sale_entry = sale.json()["entry"]
    debit = posting(
        app, token, "debit_adjustment", 100, customer_id=own_id, note="Verified correction"
    )
    assert debit.status_code == 201
    collect = posting(app, token, "collection", 500, customer_id=own_id).json()
    assert collect["allocations"] == [
        {"obligation_id": opening["id"], "amount_paisa": 300},
        {"obligation_id": sale_entry["id"], "amount_paisa": 200},
    ]
    assert collect["entry"]["occurred_at"] > sale_entry["occurred_at"]
    assert collect["entry"]["posted_at"] == sale_entry["posted_at"]
    credit = posting(
        app, token, "credit_adjustment", 550, customer_id=own_id, note="Approved credit"
    ).json()
    assert credit["allocations"] == [
        {"obligation_id": sale_entry["id"], "amount_paisa": 500},
        {"obligation_id": debit.json()["entry"]["id"], "amount_paisa": 50},
    ]
    assert credit["balance_paisa"] == 50
    recent = call(app, token, f"/customers/{own_id}/ledger", params={"limit": 1}).json()
    assert recent["balance_paisa"] == 50 and len(recent["items"]) == 1
    next_page = call(
        app,
        token,
        f"/customers/{own_id}/ledger",
        params={"cursor": recent["next_cursor"], "limit": 1},
    ).json()
    assert next_page["balance_paisa"] == 50 and next_page["items"] != recent["items"]
    traced = call(app, token, f"/entries/{collect['entry']['id']}").json()
    assert traced["allocations"] == collect["allocations"]
    assert posting(app, token, "collection", 51, customer_id=own_id).status_code == 409


@pytest.mark.contract
def test_daily_cash_zero_duplicate_replay_and_day_change(ledger_app, migrated_engine, owners):
    app, (token, other), clock = ledger_app
    key = uuid4()
    today = business_date_at(NOW)
    initial = posting(app, token, "cash_sales", 0, key=key)
    assert initial.status_code == 201 and initial.json()["entry"]["amount_paisa"] == 0
    assert posting(app, token, "cash_sales", 50).json()["error"]["code"] == "CASH_TOTAL_EXISTS"
    assert posting(app, other, "cash_sales", 80, key=key).status_code == 201
    assert posting(app, token, "cash_sales", 5, key=key).json()["error"]["code"] == "KEY_REUSED"
    clock[0] += 24 * 60 * 60 * 1_000_000
    token = issued(migrated_engine, owners[0], now=clock[0]).token
    stale = posting(app, token, "cash_sales", 0)
    assert stale.json()["error"]["code"] == "BUSINESS_DATE_CHANGED"
    replay = posting(app, token, "cash_sales", 0, key=key)
    assert replay.status_code == 201 and replay.headers["idempotent-replay"] == "true"
    assert replay.content == initial.content
    tomorrow = business_date_at(clock[0])
    assert posting(app, token, "cash_sales", 90, day=tomorrow.isoformat()).status_code == 201
    filtered = call(
        app,
        token,
        "/entries",
        params={"date_from": today.isoformat(), "date_to": today.isoformat()},
    ).json()
    assert (
        len(filtered["items"]) == 1 and filtered["items"][0]["id"] == initial.json()["entry"]["id"]
    )


@pytest.mark.contract
def test_scope_cursor_archive_and_strict_input(ledger_app):
    app, (token, other), _clock = ledger_app
    first = customer(app, token, 100)
    second = customer(app, token)
    first_id, second_id = first["id"], second["id"]
    assert first_id != second_id
    assert call(app, None, "/customers").status_code == 401
    assert call(app, other, f"/customers/{first_id}/ledger").status_code == 404
    assert posting(app, other, "collection", 1, customer_id=first_id).status_code == 404
    assert call(app, other, "/entries", params={"customer_id": first_id}).status_code == 404
    for invalid in (True, 1.0, "1", -1, 100_000_001):
        assert posting(app, token, "collection", invalid, customer_id=first_id).status_code == 422
    assert (
        posting(
            app, token, "collection", 10, customer_id=first_id, day="2030-01-01T00:00:00Z"
        ).status_code
        == 422
    )
    assert posting(app, token, "expense", 100, category="rent").status_code == 201
    assert posting(app, token, "expense", 100, category="inventory").status_code == 422
    result = call(app, token, "/customers", params={"q": "synthetic", "limit": 1}).json()
    cursor = result["next_cursor"]
    assert (
        call(app, token, "/customers", params={"q": "different", "cursor": cursor}).status_code
        == 400
    )
    assert (
        call(app, other, "/customers", params={"q": "synthetic", "cursor": cursor}).status_code
        == 400
    )
    assert (
        call(
            app, token, "/customers", params={"q": "synthetic", "cursor": cursor + "0"}
        ).status_code
        == 400
    )
    assert (
        call(
            app,
            token,
            f"/customers/{first_id}",
            "PATCH",
            json={"expected_version": 1, "archived": True},
        ).status_code
        == 409
    )
    assert call(
        app,
        token,
        f"/customers/{second_id}",
        "PATCH",
        json={"expected_version": 1, "archived": True},
    ).json()["archived"]
    assert (
        call(
            app,
            token,
            f"/customers/{second_id}",
            "PATCH",
            json={"expected_version": 1, "name": "Stale"},
        ).status_code
        == 409
    )
    assert (
        posting(app, token, "credit_sale", 5, customer_id=second_id).json()["error"]["code"]
        == "CUSTOMER_ARCHIVED"
    )


@pytest.mark.integration
def test_concurrent_collections_serialize_and_failed_key_can_retry(ledger_app, migrated_engine):
    app, (token, _), _clock = ledger_app
    customer_id = customer(app, token, 100)["id"]
    gate = Barrier(2)

    def collect(key):
        gate.wait(timeout=5)
        return key, posting(app, token, "collection", 70, customer_id=customer_id, key=key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [pool.submit(collect, uuid4()) for _ in range(2)]
        winner, loser = sorted(
            [item.result(timeout=15) for item in tasks], key=lambda pair: pair[1].status_code
        )
    assert winner[1].status_code == 201 and loser[1].status_code == 409
    retry = posting(app, token, "collection", 30, customer_id=customer_id, key=loser[0])
    assert retry.status_code == 201 and retry.json()["balance_paisa"] == 0
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.sum(CustomerAllocation.amount_paisa))) == 100


@pytest.mark.integration
def test_opening_and_receipt_roll_back_together(ledger_app, migrated_engine):
    app, (token, _), _clock = ledger_app

    def fail_receipt(*_):
        raise RuntimeError("synthetic posting failure")

    day = business_date_at(NOW).isoformat()
    key = uuid4()
    body = {"name": "Synthetic customer", "opening_due_paisa": 500, "expected_business_date": day}
    event.listen(LedgerWriteReceipt, "before_insert", fail_receipt)
    try:
        assert call(app, token, "/customers", "POST", key, json=body).status_code == 500
    finally:
        event.remove(LedgerWriteReceipt, "before_insert", fail_receipt)
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(Customer)) == 0
        assert db.scalar(select(func.count()).select_from(LedgerEntry)) == 0
    assert call(app, token, "/customers", "POST", key, json=body).status_code == 201


@pytest.mark.integration
def test_duplicate_post_replays_and_originals_are_append_only(ledger_app, migrated_engine):
    app, (token, _), _clock = ledger_app
    customer_id = customer(app, token, 100)["id"]
    key = uuid4()
    gate = Barrier(2)

    def submit():
        gate.wait(timeout=5)
        return posting(app, token, "collection", 70, customer_id=customer_id, key=key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(submit) for _ in range(2)]
        first, second = [item.result(timeout=15) for item in attempts]
    assert first.status_code == second.status_code == 201
    assert first.content == second.content
    assert sum("idempotent-replay" in response.headers for response in (first, second)) == 1
    assert call(app, token, "/customers", "POST", key, json={"name": "Another"}).status_code == 409
    assert call(app, token, f"/customers/{customer_id}").json()["balance_paisa"] == 30
    for statement in (
        "UPDATE entries SET amount_paisa = 10",
        "DELETE FROM customer_allocations",
        "DELETE FROM ledger_write_receipts",
    ):
        with (
            pytest.raises(IntegrityError, match="append-only ledger"),
            migrated_engine.begin() as connection,
        ):
            connection.execute(text(statement))


@pytest.mark.contract
def test_opening_requires_date_and_openapi_uses_typed_kinds(ledger_app):
    app, (token, _), _clock = ledger_app
    result = call(
        app, token, "/customers", "POST", json={"name": "Synthetic", "opening_due_paisa": 1}
    )
    assert result.status_code == 422
    broken_name = call(app, token, "/customers", "POST", json={"name": "Synthetic\x00"})
    assert broken_name.status_code == 422
    assert call(app, token, "/customers", "POST", json={"name": "Synthetic"}).status_code == 201
    paths = app.openapi()["paths"]
    contract = paths["/api/v1/entries"]["post"]
    assert contract["security"] == [{"HTTPBearer": []}]
    schema = contract["requestBody"]["content"]["application/json"]["schema"]
    assert schema["discriminator"]["propertyName"] == "kind"
    assert len(schema["oneOf"]) == 4
