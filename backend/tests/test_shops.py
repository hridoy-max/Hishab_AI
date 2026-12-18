from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.orm import Session
from table import AuthSession, Shop, ShopBootstrapReceipt

from tests.test_auth import NOW, issued, send
from tests.test_signup_http import request

pytest_plugins = ["tests.test_auth"]
SHOP_PATH = "/api/v1/shops"


def create(application, token, key, name="Synthetic shop", **fields):
    headers = {"Authorization": "Bearer " + token} if token else {}
    if key is not None:
        headers["Idempotency-Key"] = str(key)
    return request(application, SHOP_PATH, headers=headers, json={"name": name, **fields})


@pytest.mark.contract
def test_owner_scope_and_replay(auth_app, migrated_engine, owners):
    first, second = [issued(migrated_engine, owner).token for owner in owners]
    key = uuid4()
    assert send(auth_app, token=first).json()["shop"] is None
    created = create(auth_app, first, key, "  Cafe\u0301  ")
    assert created.status_code == 201
    assert "Idempotent-Replay" not in created.headers
    assert created.json()["name"] == "Café"
    assert created.json()["currency"] == "BDT"
    assert created.json()["timezone"] == "Asia/Dhaka"
    replay = create(auth_app, first, key, "Café")
    assert replay.status_code == 201 and replay.headers["Idempotent-Replay"] == "true"
    assert replay.content == created.content
    conflict = create(auth_app, first, key)
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "KEY_REUSED"
    conflict = create(auth_app, first, uuid4(), "Café")
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "SHOP_EXISTS"
    assert send(auth_app, token=second).json()["shop"] is None
    other = create(auth_app, second, key, "Café")
    assert other.status_code == 201 and other.json()["id"] != created.json()["id"]
    assert send(auth_app, token=first).json()["shop"] == created.json()
    assert send(auth_app, token=second).json()["shop"] == other.json()
    assert auth_app.openapi()["paths"][SHOP_PATH]["post"]["security"] == [{"HTTPBearer": []}]


@pytest.mark.contract
def test_validation_and_revocation(auth_app, migrated_engine, owners):
    token = issued(migrated_engine, owners[0]).token
    key = uuid4()
    assert create(auth_app, None, key).status_code == 401
    for invalid_key in (None, "not-a-uuid"):
        assert create(auth_app, token, invalid_key).status_code == 422
    for invalid_name in (" ", "a" * 101, 7, "Shop\x00"):
        assert create(auth_app, token, key, invalid_name).status_code == 422
    assert create(auth_app, token, key, owner_id=str(owners[1])).status_code == 422
    assert create(auth_app, token, key, "a" * 9000).status_code == 413
    assert send(auth_app, "/api/v1/auth/logout", token, method="POST").status_code == 204
    assert create(auth_app, token, key).status_code == 401
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(Shop)) == 0


@pytest.mark.integration
@pytest.mark.parametrize("same_key", [True, False])
def test_concurrent_bootstrap_creates_exactly_one_shop_and_receipt(
    auth_app, migrated_engine, owners, same_key
):
    first, second = [issued(migrated_engine, owners[0]).token for _ in range(2)]
    key = uuid4()
    ready = Barrier(2)

    def race(token, attempt_key):
        ready.wait(timeout=5)
        return create(auth_app, token, attempt_key)

    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = (
            pool.submit(race, first, key),
            pool.submit(race, second, key if same_key else uuid4()),
        )
        responses = [attempt.result(timeout=15) for attempt in attempts]
    assert sorted(response.status_code for response in responses) == [201, 201 if same_key else 409]
    if same_key:
        assert responses[0].content == responses[1].content
        assert sum("Idempotent-Replay" in response.headers for response in responses) == 1
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(Shop)) == 1
        assert db.scalar(select(func.count()).select_from(ShopBootstrapReceipt)) == 1


@pytest.mark.integration
def test_bootstrap_rolls_back_shop_when_receipt_fails(auth_app, migrated_engine, owners):
    token = issued(migrated_engine, owners[0]).token
    key = uuid4()

    def fail_receipt(*_):
        raise RuntimeError("synthetic receipt failure")

    event.listen(ShopBootstrapReceipt, "before_insert", fail_receipt)
    try:
        assert create(auth_app, token, key).status_code == 500
    finally:
        event.remove(ShopBootstrapReceipt, "before_insert", fail_receipt)
    assert send(auth_app, token=token).json()["shop"] is None
    assert create(auth_app, token, key).status_code == 201


@pytest.mark.integration
def test_bootstrap_rechecks_revocation_after_reserving_writer(auth_app, migrated_engine, owners):
    token = issued(migrated_engine, owners[0]).token

    def revoke_before_reservation(_conn, _cursor, statement, *_args):
        if statement == "BEGIN IMMEDIATE":
            with migrated_engine.begin() as connection:
                connection.execute(
                    update(AuthSession)
                    .where(AuthSession.user_id == owners[0])
                    .values(revoked_at_us=NOW)
                )

    event.listen(migrated_engine, "before_cursor_execute", revoke_before_reservation)
    try:
        assert create(auth_app, token, uuid4()).status_code == 401
    finally:
        event.remove(migrated_engine, "before_cursor_execute", revoke_before_reservation)
    with Session(migrated_engine) as db:
        assert db.scalar(select(func.count()).select_from(Shop)) == 0
