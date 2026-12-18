from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from config import BACKEND_DIR
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from table import CorrectionGroup, EntryRevision, LedgerWriteReceipt

from tests.test_ledger import call, customer, posting

pytest_plugins = ["tests.test_ledger"]


def amend(entry_id, amount):
    return {"entry_id": entry_id, "action": "amend", "amount_paisa": amount}


def preview(app, token, actions, versions=None, key=None):
    return call(
        app,
        token,
        "/correction-plans",
        "POST",
        key,
        json={
            "affected_ids": [action["entry_id"] for action in actions],
            "actions": actions,
            "expected_versions": versions or {action["entry_id"]: 1 for action in actions},
            "reason": "Synthetic correction approved by owner",
        },
    )


def commit(app, token, plan, versions, key=None, **fields):
    return call(
        app,
        token,
        f"/correction-plans/{plan['plan_id']}/commit",
        "POST",
        key,
        json={
            "expected_hash": plan["hash"],
            "expected_versions": versions,
            **fields,
        },
    )


def revise(app, token, entry_id, *, action="amend", amount=None, version=1, key=None):
    return call(
        app,
        token,
        f"/entries/{entry_id}/revisions",
        "POST",
        key,
        json={
            "action": action,
            "amount_paisa": amount,
            "expected_version": version,
            "reason": "Synthetic correction approved by owner",
        },
    )


def setup_customer(app, token, opening=600, collection=500, sale=300):
    customer_id = customer(app, token, opening)["id"]
    opening_id = call(app, token, f"/customers/{customer_id}/ledger").json()["items"][0]["id"]
    collection_id = posting(app, token, "collection", collection, customer_id=customer_id).json()[
        "entry"
    ]["id"]
    sale_id = posting(app, token, "credit_sale", sale, customer_id=customer_id).json()["entry"][
        "id"
    ]
    return customer_id, opening_id, collection_id, sale_id


@pytest.mark.contract
def test_historical_failure_combined_plan_and_effective_read(ledger_app):
    app, (token, other), _ = ledger_app
    customer_id, opening, collection, sale = setup_customer(app, token)
    invalid = revise(app, token, opening, amount=400)
    assert invalid.status_code == 409
    assert invalid.json()["error"]["code"] == "HISTORICAL_BALANCE_CONFLICT"
    assert invalid.json()["error"]["entry_ids"] == [collection]
    assert preview(app, token, [amend(opening, 400)]).status_code == 409
    assert preview(app, other, [amend(opening, 400)]).status_code == 404
    actions = [amend(opening, 400), amend(collection, 400)]
    preview_key = uuid4()
    result = preview(app, token, actions, key=preview_key)
    assert result.status_code == 201, result.text
    plan = result.json()
    assert preview(app, token, actions[::-1], key=preview_key).content == result.content
    assert plan["impact"]["balances"] == [
        {
            "customer_id": customer_id,
            "before_paisa": 400,
            "after_paisa": 300,
        }
    ]
    assert call(app, token, f"/customers/{customer_id}").json()["balance_paisa"] == 400
    versions = {opening: 1, collection: 1}
    assert commit(app, other, plan, versions).status_code == 404
    assert (
        commit(app, token, plan, versions, expected_hash="0" * 64).json()["error"]["code"]
        == "PLAN_MISMATCH"
    )
    key = uuid4()
    committed = commit(app, token, plan, versions, key)
    assert committed.status_code == 200, committed.text
    retry = commit(app, token, plan, versions, key)
    assert retry.content == committed.content and retry.headers["idempotent-replay"] == "true"
    assert commit(app, token, plan, versions).json()["error"]["code"] == "PLAN_COMMITTED"
    traces = call(app, token, f"/entries/{collection}").json()
    assert traces["entry"]["version"] == 2 and traces["entry"]["original_amount_paisa"] == 500
    assert traces["entry"]["amount_paisa"] == 400
    assert traces["original_allocations"] == [{"obligation_id": opening, "amount_paisa": 500}]
    assert traces["allocations"] == [{"obligation_id": opening, "amount_paisa": 400}]
    assert traces["revisions"][0]["group_id"] == committed.json()["group_id"]
    assert traces["revisions"][0]["before"]["amount_paisa"] == 500
    assert {
        entry["id"]
        for entry in call(app, token, "/entries", params={"revised_later": True}).json()["items"]
    } == {
        opening,
        collection,
    }
    new_payment = posting(app, token, "collection", 300, customer_id=customer_id)
    assert new_payment.status_code == 201
    assert new_payment.json()["allocations"] == [{"obligation_id": sale, "amount_paisa": 300}]
    assert call(app, token, f"/customers/{customer_id}/ledger").json()["balance_paisa"] == 0


@pytest.mark.contract
def test_changed_allocation_requires_plan_and_new_post_stales_preview(ledger_app):
    app, (token, _), _ = ledger_app
    customer_id = customer(app, token, 600)["id"]
    opening = call(app, token, f"/customers/{customer_id}/ledger").json()["items"][0]["id"]
    sale = posting(app, token, "credit_sale", 300, customer_id=customer_id).json()["entry"]["id"]
    collection = posting(app, token, "collection", 500, customer_id=customer_id).json()["entry"][
        "id"
    ]
    direct = revise(app, token, opening, amount=400)
    assert direct.json()["error"]["code"] == "CORRECTION_PLAN_REQUIRED"
    assert direct.json()["error"]["entry_ids"] == [collection]
    plan = preview(app, token, [amend(opening, 400)]).json()
    assert plan["impact"]["allocations"][0]["after"] == [
        {"obligation_id": opening, "amount_paisa": 400},
        {"obligation_id": sale, "amount_paisa": 100},
    ]
    assert posting(app, token, "credit_sale", 10, customer_id=customer_id).status_code == 201
    assert commit(app, token, plan, {opening: 1}).json()["error"]["code"] == "PLAN_STALE"
    fresh = preview(app, token, [amend(opening, 400)]).json()
    assert fresh["hash"] != plan["hash"]
    assert commit(app, token, fresh, {opening: 1}).status_code == 200
    assert call(app, token, f"/entries/{collection}").json()["entry"]["version"] == 1
    assert (
        call(app, token, f"/entries/{collection}").json()["allocations"]
        == fresh["impact"]["allocations"][0]["after"]
    )


@pytest.mark.contract
def test_opening_zero_archived_and_cash_void_replacement(ledger_app):
    app, (token, _), _ = ledger_app
    customer_id = customer(app, token, 600)["id"]
    opening = call(app, token, f"/customers/{customer_id}/ledger").json()["items"][0]["id"]
    assert (
        revise(app, token, opening, action="void").json()["error"]["code"]
        == "OPENING_VOID_FORBIDDEN"
    )
    zero = revise(app, token, opening, amount=0).json()
    assert zero["balance_paisa"] == 0 and not zero["entry"]["voided"]
    assert revise(app, token, opening, amount=100).json()["error"]["code"] == "VERSION_CONFLICT"
    assert (
        call(
            app,
            token,
            f"/customers/{customer_id}",
            "PATCH",
            json={
                "archived": True,
                "expected_version": 1,
            },
        ).status_code
        == 200
    )
    assert (
        revise(app, token, opening, amount=100, version=2).json()["error"]["code"]
        == "CUSTOMER_ARCHIVED"
    )

    cash = posting(app, token, "cash_sales", 10).json()["entry"]["id"]
    assert revise(app, token, cash, amount=0).status_code == 201
    assert posting(app, token, "cash_sales", 30).json()["error"]["code"] == "CASH_TOTAL_EXISTS"
    key = uuid4()
    void = revise(app, token, cash, action="void", version=2, key=key)
    assert void.status_code == 201 and void.json()["entry"]["voided"]
    assert revise(app, token, cash, action="void", version=2, key=key).content == void.content
    replacement = posting(app, token, "cash_sales", 0)
    assert replacement.status_code == 201 and not replacement.json()["entry"]["voided"]
    assert revise(app, token, cash, amount=20, version=3).json()["error"]["code"] == "ENTRY_VOIDED"


@pytest.mark.integration
def test_commit_rolls_back_all_revisions_and_retries_under_concurrency(ledger_app, migrated_engine):
    app, (token, _), _ = ledger_app
    _, opening, collection, _ = setup_customer(app, token)
    plan = preview(app, token, [amend(opening, 400), amend(collection, 400)]).json()
    versions = {opening: 1, collection: 1}
    key = uuid4()

    def fail_commit_receipt(_mapper, _connection, receipt):
        if receipt.status_code == 200:
            raise RuntimeError("synthetic commit receipt failure")

    event.listen(LedgerWriteReceipt, "before_insert", fail_commit_receipt)
    try:
        assert commit(app, token, plan, versions, key).status_code == 500
    finally:
        event.remove(LedgerWriteReceipt, "before_insert", fail_commit_receipt)
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(EntryRevision)) == 0
        assert db.scalar(select(func.count()).select_from(CorrectionGroup)) == 0
    ready = Barrier(2)

    def submit():
        ready.wait(timeout=5)
        return commit(app, token, plan, versions, key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(submit) for _ in range(2)]
        responses = [attempt.result(timeout=15) for attempt in attempts]
    assert [response.status_code for response in responses] == [200, 200]
    assert sum("idempotent-replay" in response.headers for response in responses) == 1
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(EntryRevision)) == 2
        assert db.scalar(select(func.count()).select_from(CorrectionGroup)) == 1
    for statement in (
        "UPDATE entry_revisions SET amount_paisa = 1",
        "DELETE FROM correction_groups",
    ):
        with (
            pytest.raises(IntegrityError, match="append-only ledger"),
            migrated_engine.begin() as connection,
        ):
            connection.execute(text(statement))


@pytest.mark.integration
def test_migration_preserves_original_cash_total_and_saved_receipt(ledger_app, migrated_engine):
    app, (token, _), _ = ledger_app
    key = uuid4()
    before = posting(app, token, "cash_sales", 120, key=key)
    assert before.status_code == 201
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    with migrated_engine.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "0005_customer_ledger")
        assert connection.scalar(text("SELECT amount_paisa FROM entries")) == 120
        assert connection.scalar(text("SELECT status_code FROM ledger_write_receipts")) == 201
        command.upgrade(config, "head")
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
        assert connection.scalar(text("PRAGMA integrity_check")) == "ok"
    replay = posting(app, token, "cash_sales", 120, key=key)
    assert replay.content == before.content and replay.headers["idempotent-replay"] == "true"
    assert posting(app, token, "cash_sales", 121).json()["error"]["code"] == "CASH_TOTAL_EXISTS"
    with (
        pytest.raises(IntegrityError, match="append-only ledger"),
        migrated_engine.begin() as connection,
    ):
        connection.execute(text("DELETE FROM ledger_write_receipts"))
