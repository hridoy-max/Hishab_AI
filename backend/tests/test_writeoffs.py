from uuid import uuid4

import pytest
from ledger import business_date_at
from sqlalchemy import event, select
from sqlalchemy.orm import Session
from table import CustomerWriteoff, LedgerWriteReceipt

from tests.test_auth import issued
from tests.test_ledger import call, customer, posting

pytest_plugins = ["tests.test_ledger"]


@pytest.mark.integration
def test_confirmed_writeoff_is_atomic_and_does_not_increase_collections(
    ledger_app, migrated_engine, owners
):
    app, (token, foreign), clock = ledger_app
    person = customer(app, token, 600)
    customer_id = person["id"]
    sale = posting(app, token, "credit_sale", 400, customer_id=customer_id).json()["entry"]
    collection = posting(app, token, "collection", 900, customer_id=customer_id)
    assert collection.status_code == 201 and collection.json()["balance_paisa"] == 100
    day = business_date_at(clock[0]).isoformat()
    path = f"/customers/{customer_id}/writeoffs"
    key = uuid4()
    body = {
        "amount_paisa": 100,
        "reason": "Synthetic approved debt forgiveness",
        "expected_version": person["version"],
        "expected_business_date": day,
        "confirmed": True,
    }
    assert call(app, None, path, "POST", key, json=body).status_code == 401
    assert call(app, foreign, path, "POST", key, json=body).status_code == 404
    for invalid in ({"confirmed": False}, {"confirmed": 1}, {"amount_paisa": "100"}):
        assert call(app, token, path, "POST", key, json={**body, **invalid}).status_code == 422
    assert (
        call(
            app, token, path, "POST", key, json={**body, "expected_version": person["version"] + 1}
        ).json()["error"]["code"]
        == "VERSION_CONFLICT"
    )
    assert (
        call(app, token, path, "POST", key, json={**body, "amount_paisa": 101}).json()["error"][
            "code"
        ]
        == "AMOUNT_EXCEEDS_DUE"
    )

    def fail_receipt(*_):
        raise RuntimeError("Synthetic receipt failure")

    event.listen(LedgerWriteReceipt, "before_insert", fail_receipt)
    try:
        assert call(app, token, path, "POST", key, json=body).status_code == 500
    finally:
        event.remove(LedgerWriteReceipt, "before_insert", fail_receipt)
    assert call(app, token, f"/customers/{customer_id}/ledger").json()["balance_paisa"] == 100
    with Session(migrated_engine) as db:
        assert db.scalars(select(CustomerWriteoff)).first() is None
    created = call(app, token, path, "POST", key, json=body)
    assert created.status_code == 201, created.text
    result = created.json()
    entry_id = result["entry"]["id"]
    assert result["group_id"] == entry_id and result["balance_paisa"] == 0
    assert result["entry"]["kind"] == "credit_adjustment"
    assert result["allocations"] == [{"obligation_id": sale["id"], "amount_paisa": 100}]
    detail = call(app, token, f"/entries/{entry_id}").json()
    assert detail["source"] == "writeoff" and detail["source_id"] == entry_id
    report = call(app, token, "/reports/daily").json()
    assert report["totals_by_kind_paisa"]["collection"] == 900
    assert report["recorded_writeoffs_paisa"] == 100
    exported = call(app, token, "/exports/entries.csv", params={"date_from": day, "date_to": day})
    assert f",writeoff,{entry_id}" in exported.text
    clock[0] += 86_400_000_000
    later = issued(migrated_engine, owners[0], now=clock[0]).token
    replay = call(app, later, path, "POST", key, json=body)
    assert replay.json() == result and replay.headers["Idempotent-Replay"] == "true"
    revised = call(
        app,
        later,
        f"/entries/{entry_id}/revisions",
        "POST",
        json={
            "action": "amend",
            "amount_paisa": 80,
            "expected_version": 1,
            "reason": "Approved correction",
        },
    )
    assert revised.status_code == 201, revised.text
    report = call(app, later, "/reports/daily", params={"date": day}).json()
    assert report["totals_by_kind_paisa"]["collection"] == 900
    assert report["recorded_writeoffs_paisa"] == 80
    assert call(app, later, f"/customers/{customer_id}/ledger").json()["balance_paisa"] == 20
