from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from table import PrivacyRequest, Shop

from tests.test_evidence import SESSIONS, create, upload
from tests.test_ledger import call, customer

pytest_plugins = ["tests.test_ledger"]
PATH = "/account/privacy-requests"


@pytest.mark.integration
def test_privacy_intake_is_owner_scoped_idempotent_and_preserves_records(
    ledger_app, migrated_engine
):
    app, (token, other), _ = ledger_app
    existing = customer(app, token, opening=120)
    session_id = create(app, token)
    original = b"synthetic,amount\nitem,25"
    attached = upload(app, token, session_id, original)
    assert attached.status_code == 201, attached.text

    request = {"request_type": "erasure", "details": "Synthetic review only"}
    key = uuid4()
    assert call(app, None, PATH, "POST", key, json=request).status_code == 401
    created = call(app, token, PATH, "POST", key, json=request)
    assert created.status_code == 201, created.text
    ref = created.json()
    assert ref["status"] == "pending_review" and "details" not in ref
    replay = call(app, token, PATH, "POST", key, json=request)
    assert replay.json() == ref and replay.headers["Idempotent-Replay"] == "true"
    assert call(app, token, PATH, "POST", key, json={"request_type": "access"}).status_code == 409
    foreign = call(app, other, PATH, "POST", key, json={"request_type": "access"})
    assert foreign.status_code == 201 and foreign.json()["case_id"] != ref["case_id"]

    for invalid in (
        {"request_type": "delete_now"},
        {"request_type": "correction", "details": "x" * 501},
        {"request_type": "access", "details": " "},
        {"request_type": "access", "shop_id": str(uuid4())},
    ):
        assert call(app, token, PATH, "POST", json=invalid).status_code == 422
    correction = call(app, token, PATH, "POST", json={"request_type": "correction"})
    assert correction.status_code == 201

    ledger = call(app, token, f"/customers/{existing['id']}/ledger").json()
    assert ledger["balance_paisa"] == 120
    downloaded = call(app, token, f"{SESSIONS}/{session_id}/files/{attached.json()['id']}")
    assert downloaded.status_code == 200 and downloaded.content == original
    assert call(app, token, "/me").status_code == 200
    assert call(app, token, "/auth/logout", "POST").status_code == 204
    assert call(app, token, PATH, "POST", key, json=request).status_code == 401

    with Session(migrated_engine) as db:
        rows = {row.id: row for row in db.scalars(select(PrivacyRequest))}
        assert len(rows) == 3
        recorded = rows[UUID(ref["case_id"])]
        assert recorded.details == request["details"]
        assert recorded.requested_by == db.get(Shop, recorded.shop_id).owner_id
        assert recorded.shop_id != rows[UUID(foreign.json()["case_id"])].shop_id
    with (
        pytest.raises(IntegrityError, match="immutable privacy request"),
        migrated_engine.begin() as connection,
    ):
        connection.execute(text("DELETE FROM privacy_requests"))
