from datetime import timedelta
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from evidence import private_path
from extraction_queue import LEASE_US, claim, finish, renew
from extraction_worker import run_once
from ledger import business_date_at
from local_extract import extract_local
from opening_execution import post_next_opening
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import event, select
from sqlalchemy.orm import Session, sessionmaker
from table import (
    EvidenceReviewRevision,
    ExtractedEvidence,
    LedgerEntry,
    OpeningImportPlan,
    OpeningPlanApproval,
)

from tests.test_corrections import revise
from tests.test_evidence import SESSIONS, create, upload, workbook
from tests.test_ledger import call, customer, posting

pytest_plugins = ["tests.test_ledger"]


def queue(app, token, session, ids):
    return call(app, token, f"{SESSIONS}/{session}/analyze", "POST", json={"file_ids": ids})


def status(app, token, session):
    return call(app, token, f"{SESSIONS}/{session}").json()


@pytest.mark.integration
def test_approved_openings_resume_after_rollback_and_cancel_remaining(ledger_app, migrated_engine):
    app, (token, foreign), clock = ledger_app
    targets = [customer(app, token, name=f"Synthetic opening {index}") for index in range(4)]
    session = create(app, token)
    base = f"{SESSIONS}/{session}"
    report_path = f"{base}/report"
    empty = call(app, token, report_path)
    assert empty.status_code == 200 and empty.json()["posted_total_paisa"] == 0
    assert empty.json()["items"] == []
    file_id = upload(app, token, session, b"one,100\ntwo,100\nthree,100\nfour,100\narchive").json()[
        "id"
    ]
    assert queue(app, token, session, [file_id]).status_code == 202
    factory = sessionmaker(bind=migrated_engine)
    root = app.state.evidence_storage_path
    assert run_once(factory, root, lambda: clock[0])
    records = call(app, token, f"{base}/records").json()["items"]
    choices = []
    for record, target in zip(records[:4], targets, strict=True):
        record_id = record["record_id"]
        correction = {
            "expected_version": 1,
            "corrected_fields": {
                "customer_id": target["id"],
                "mapping_version": target["version"],
                "business_date": "2024-01-31",
                "kind": "opening",
                "amount_paisa": 100,
            },
            "reason": "Original verified",
        }
        assert (
            call(app, token, f"{base}/records/{record_id}", "PATCH", json=correction).status_code
            == 200
        )
        choices.append({"record_id": record_id, "expected_version": 2})
    archive = {
        "records": [{"record_id": records[4]["record_id"], "expected_version": 1}],
        "decision": "archive",
        "reason": "Source not needed",
    }
    assert call(app, token, f"{base}/decisions", "POST", json=archive).status_code == 200
    assert (
        call(
            app,
            token,
            f"{base}/decisions",
            "POST",
            json={"records": choices, "decision": "eligible", "reason": "Original verified"},
        ).status_code
        == 200
    )
    choices = [{**choice, "expected_version": 3} for choice in choices]
    today = business_date_at(clock[0])
    payload = {
        "expected_session_version": status(app, token, session)["version"],
        "cutover_mode": "opening_only",
        "cutover_business_date": today.isoformat(),
        "source_coverage_confirmed": True,
        "decisions": [{"records": [choice]} for choice in choices],
    }
    plan_response = call(app, token, f"{base}/plans", "POST", json=payload)
    assert plan_response.status_code == 201, plan_response.text
    plan = plan_response.json()
    commit = {"plan_id": plan["plan_id"], "approved_hash": plan["hash"]}
    commit_path = f"{base}/commit"
    assert call(app, token, commit_path, "POST", json=commit).status_code == 409
    assert (
        call(
            app,
            token,
            f"/migration/plans/{plan['plan_id']}/approve",
            "POST",
            json={"expected_hash": plan["hash"], "confirmed": True},
        ).status_code
        == 200
    )
    assert call(app, foreign, commit_path, "POST", json=commit).status_code == 404
    assert call(app, None, commit_path, "POST", json=commit).status_code == 401
    past_response = call(
        app,
        token,
        f"{base}/plans",
        "POST",
        json={**payload, "cutover_business_date": (today - timedelta(days=1)).isoformat()},
    )
    assert past_response.status_code == 201, past_response.text
    past = past_response.json()
    assert (
        call(
            app,
            token,
            f"/migration/plans/{past['plan_id']}/approve",
            "POST",
            json={"expected_hash": past["hash"], "confirmed": True},
        ).status_code
        == 200
    )
    assert (
        call(
            app,
            token,
            commit_path,
            "POST",
            json={"plan_id": past["plan_id"], "approved_hash": past["hash"]},
        ).status_code
        == 409
    )

    def interrupt_batch(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE opening_import_batches"):
            raise RuntimeError("Synthetic interruption before receipt")

    accepted = call(app, token, commit_path, "POST", json=commit)
    assert accepted.status_code == 202, accepted.text
    assert [batch["status"] for batch in accepted.json()["batches"]] == ["queued"] * 4
    assert call(app, token, commit_path, "POST", json=commit).json() == accepted.json()
    pending = call(app, token, report_path, params={"plan_id": plan["plan_id"]}).json()
    assert pending["items"][0]["approved_minus_posted_paisa"] == 400
    assert {row["status"] for row in pending["items"][0]["openings"]} == {"queued"}
    event.listen(migrated_engine, "before_cursor_execute", interrupt_batch)
    try:
        with pytest.raises(RuntimeError, match="Synthetic interruption"):
            post_next_opening(factory, root, lambda: clock[0])
    finally:
        event.remove(migrated_engine, "before_cursor_execute", interrupt_batch)
    with Session(migrated_engine) as db:
        assert db.scalar(select(LedgerEntry.id)) is None
    assert post_next_opening(factory, root, lambda: clock[0])
    assert post_next_opening(factory, root, lambda: clock[0])
    assert post_next_opening(factory, root, lambda: clock[0] + 86_400_000_000)
    canceled = call(
        app,
        token,
        f"{base}/cancel",
        "POST",
        json={
            "expected_version": status(app, token, session)["version"],
            "reason": "Stop remaining",
        },
    )
    assert canceled.status_code == 200
    assert not post_next_opening(factory, root, lambda: clock[0])
    result = call(app, token, commit_path, "POST", json=commit).json()
    assert sorted(batch["status"] for batch in result["batches"]) == [
        "canceled",
        "failed",
        "posted",
        "posted",
    ]
    assert {batch["error_code"] for batch in result["batches"] if batch["status"] == "failed"} == {
        "IMPORT_CUTOVER_DAY_MISMATCH"
    }
    with Session(migrated_engine) as db:
        entries = list(db.scalars(select(LedgerEntry)))
        assert len(entries) == 2
        assert {str(entry.id) for entry in entries} == {
            batch["entry_id"] for batch in result["batches"] if batch["status"] == "posted"
        }
        assert all(entry.business_date == today and entry.amount_paisa == 100 for entry in entries)
    adjusted = revise(app, token, str(entries[0].id), amount=75)
    assert adjusted.status_code == 201, adjusted.text
    assert call(app, foreign, report_path).status_code == 404
    assert call(app, None, report_path).status_code == 401
    report = call(app, token, report_path, params={"plan_id": plan["plan_id"]})
    assert report.status_code == 200, report.text
    summary = report.json()
    assert summary["canceled"] and summary["posted_batch_count"] == 2
    assert summary["archived_record_count"] == 1 and summary["eligible_record_count"] == 4
    assert summary["posted_total_paisa"] == 200 and summary["effective_total_paisa"] == 175
    [reconciled] = summary["items"]
    assert (
        reconciled["approved_total_paisa"] == 400
        and reconciled["approved_minus_posted_paisa"] == 200
    )
    assert reconciled["posted_total_paisa"] == 200 and reconciled["effective_total_paisa"] == 175
    assert {row["status"] for row in reconciled["openings"]} == {"posted", "failed", "canceled"}
    assert {ref["file_id"] for row in reconciled["openings"] for ref in row["evidence"]} == {
        file_id
    }
    first = call(app, token, report_path, params={"limit": 1}).json()
    second = call(
        app, token, report_path, params={"limit": 1, "cursor": first["next_cursor"]}
    ).json()
    assert {page["items"][0]["plan_id"] for page in (first, second)} == {
        plan["plan_id"],
        past["plan_id"],
    }
    assert second["next_cursor"] is None and second["posted_total_paisa"] == 200
    assert (
        call(
            app,
            token,
            report_path,
            params={"plan_id": plan["plan_id"], "cursor": first["next_cursor"]},
        ).status_code
        == 400
    )


@pytest.mark.integration
def test_opening_import_plan_groups_evidence_and_blocks_ledger_overlap(ledger_app, migrated_engine):
    app, (token, foreign), clock = ledger_app
    target = customer(app, token)
    session = create(app, token)
    base = f"{SESSIONS}/{session}"
    file_id = upload(app, token, session, b"opening,100\ncopy,100\nsale,25").json()["id"]
    assert queue(app, token, session, [file_id]).status_code == 202
    assert run_once(
        sessionmaker(bind=migrated_engine), app.state.evidence_storage_path, lambda: clock[0]
    )
    records = call(app, token, f"{base}/records").json()["items"]
    choices = []
    for index, record in enumerate(records):
        candidate = {
            "customer_id": target["id"],
            "mapping_version": target["version"],
            "kind": "opening" if index < 2 else "credit_sale",
            "business_date": "2024-01-31",
            "amount_paisa": 100 if index < 2 else 25,
        }
        corrected = call(
            app,
            token,
            f"{base}/records/{record['record_id']}",
            "PATCH",
            json={"expected_version": 1, "corrected_fields": candidate, "reason": "Source checked"},
        )
        assert corrected.status_code == 200, corrected.text
        choices.append({"record_id": record["record_id"], "expected_version": 2})
    assert (
        call(
            app,
            token,
            f"{base}/decisions",
            "POST",
            json={"records": choices, "decision": "eligible", "reason": "Source checked"},
        ).status_code
        == 200
    )
    choices = [{**choice, "expected_version": 3} for choice in choices]
    payload = {
        "expected_session_version": status(app, token, session)["version"],
        "cutover_mode": "opening_only",
        "cutover_business_date": "2024-02-01",
        "source_coverage_confirmed": True,
        "decisions": [{"records": choices[:2]}],
    }
    path = f"{base}/plans"
    assert call(app, foreign, path, "POST", json=payload).status_code == 404
    assert call(app, None, path, "POST", json=payload).status_code == 401
    assert (
        call(
            app, token, path, "POST", json={**payload, "cutover_business_date": "2024-01-31"}
        ).status_code
        == 409
    )
    assert (
        call(
            app, token, path, "POST", json={**payload, "source_coverage_confirmed": False}
        ).status_code
        == 422
    )
    stale = {**payload, "decisions": [{"records": [{**choices[0], "expected_version": 2}]}]}
    assert call(app, token, path, "POST", json=stale).status_code == 409
    key = uuid4()
    response = call(app, token, path, "POST", key, json=payload)
    assert response.status_code == 201, response.text
    plan = response.json()
    assert plan["status"] == "ready" and plan["total_opening_paisa"] == 100
    assert len(plan["effects"]) == 1 and len(plan["effects"][0]["record_ids"]) == 2
    reordered = {**payload, "decisions": [{"records": choices[:2][::-1]}]}
    assert call(app, token, path, "POST", key, json=reordered).json() == plan
    assert call(app, token, path, "POST", json=reordered).json()["hash"] == plan["hash"]
    separate = {**payload, "decisions": [{"records": [choice]} for choice in choices[:2]]}
    blocked = call(app, token, path, "POST", json=separate).json()
    assert blocked["status"] == "blocked" and blocked["effects"] == []
    assert {issue["code"] for issue in blocked["exceptions"]} == {"DUPLICATE_CUSTOMER_OPENING"}
    replay = {**payload, "decisions": [{"records": [choices[2]]}]}
    assert "REPLAY_REQUIRED" in {
        item["code"] for item in call(app, token, path, "POST", json=replay).json()["exceptions"]
    }
    approval_path = f"/migration/plans/{plan['plan_id']}/approve"
    confirmation = {"expected_hash": plan["hash"], "confirmed": True}
    assert call(app, foreign, approval_path, "POST", json=confirmation).status_code == 404
    assert call(app, None, approval_path, "POST", json=confirmation).status_code == 401
    assert (
        call(
            app, token, approval_path, "POST", json={**confirmation, "expected_hash": "0" * 64}
        ).status_code
        == 409
    )
    assert (
        call(
            app, token, approval_path, "POST", json={**confirmation, "confirmed": False}
        ).status_code
        == 422
    )
    assert (
        call(
            app,
            token,
            f"/migration/plans/{blocked['plan_id']}/approve",
            "POST",
            json={"expected_hash": blocked["hash"], "confirmed": True},
        ).status_code
        == 409
    )
    with Session(migrated_engine) as db:
        snapshot = db.scalar(
            select(OpeningImportPlan.snapshot).where(OpeningImportPlan.plan_hash == plan["hash"])
        )
        assert snapshot["groups"][0][0]["file_id"] == file_id
        assert snapshot["groups"][0][0]["version"] == 3
    original = private_path(
        app.state.evidence_storage_path, UUID(snapshot["shop_id"]), UUID(session), UUID(file_id)
    )
    original_bytes = original.read_bytes()
    original.write_bytes(b"changed")
    assert call(app, token, approval_path, "POST", json=confirmation).status_code == 503
    original.write_bytes(original_bytes)
    approval = call(app, token, approval_path, "POST", json=confirmation)
    assert approval.status_code == 200, approval.text
    assert approval.json()["status"] == "approved"
    clock[0] += 1_000_000
    assert call(app, token, approval_path, "POST", json=confirmation).json() == approval.json()
    with Session(migrated_engine) as db:
        [saved] = db.scalars(select(OpeningPlanApproval)).all()
        assert str(saved.plan_id) == plan["plan_id"] and saved.plan_hash == plan["hash"]
        assert db.scalar(select(LedgerEntry.id)) is None
    assert posting(app, token, "credit_sale", 50, customer_id=target["id"]).status_code == 201
    stale_approval = call(app, token, approval_path, "POST", json=confirmation)
    assert (
        stale_approval.status_code == 409
        and stale_approval.json()["error"]["code"] == "IMPORT_PLAN_STALE"
    )
    overlap = call(app, token, path, "POST", json=payload).json()
    assert overlap["status"] == "blocked" and overlap["effects"] == []
    assert overlap["exceptions"][0]["code"] == "CUSTOMER_HAS_LEDGER_HISTORY"
    assert overlap["hash"] != plan["hash"]
    archived = call(
        app,
        token,
        f"{base}/decisions",
        "POST",
        json={"records": [choices[0]], "decision": "archive", "reason": "Source rechecked"},
    )
    assert archived.status_code == 200
    stale_approval = call(app, token, approval_path, "POST", json=confirmation)
    assert (
        stale_approval.status_code == 409
        and stale_approval.json()["error"]["code"] == "VERSION_CONFLICT"
    )


@pytest.mark.integration
def test_customer_review_versions_preserve_raw_and_decisions_are_atomic(
    ledger_app, migrated_engine
):
    app, (token, foreign), clock = ledger_app
    target = customer(app, token)
    session = create(app, token)
    file_id = upload(app, token, session, b"row,100\nother,200").json()["id"]
    assert queue(app, token, session, [file_id]).status_code == 202
    factory = sessionmaker(bind=migrated_engine)
    assert run_once(factory, app.state.evidence_storage_path, lambda: clock[0])
    base = f"{SESSIONS}/{session}"
    first, second = call(app, token, f"{base}/records").json()["items"]
    record = first["record_id"]
    path = f"{base}/records/{record}"
    candidate = {
        "customer_id": target["id"],
        "mapping_version": target["version"],
        "kind": "credit_sale",
        "business_date": "2024-01-02",
        "amount_paisa": 100,
    }
    patch = {"expected_version": 1, "corrected_fields": candidate, "reason": "Checked original"}
    assert call(app, None, path, "PATCH", json=patch).status_code == 401
    assert call(app, foreign, path, "PATCH", json=patch).status_code == 404
    wrong_session = create(app, token)
    assert (
        call(
            app, token, f"{SESSIONS}/{wrong_session}/records/{record}", "PATCH", json=patch
        ).status_code
        == 404
    )
    invalid = {**patch, "corrected_fields": {**candidate, "amount_paisa": "100"}}
    assert call(app, token, path, "PATCH", json=invalid).status_code == 422
    result = call(app, token, path, "PATCH", json=patch)
    assert result.status_code == 200, result.text
    assert result.json()["version"] == 2
    assert call(app, token, path, "PATCH", json=patch).status_code == 409
    decision = {
        "records": [{"record_id": record, "expected_version": 2}],
        "decision": "eligible",
        "reason": "Compared against source",
    }
    missing_candidate = {
        **decision,
        "records": [
            *decision["records"],
            {"record_id": second["record_id"], "expected_version": 1},
        ],
    }
    assert call(app, token, f"{base}/decisions", "POST", json=missing_candidate).status_code == 409
    result = call(app, token, f"{base}/decisions", "POST", json=decision)
    assert result.status_code == 200, result.text
    assert result.json()[0]["status"] == "eligible"
    patch["expected_version"] = 3
    candidate["amount_paisa"] = 150
    assert call(app, token, path, "PATCH", json=patch).json()["status"] == "unreviewed"
    revised = call(app, token, f"{base}/records").json()["items"][0]
    assert revised["raw"] == first["raw"] and revised["locator"] == first["locator"]
    assert revised["version"] == 4 and revised["candidate"]["amount_paisa"] == 150
    updated = call(
        app,
        token,
        f"/customers/{target['id']}",
        "PATCH",
        json={"expected_version": target["version"], "label": "Updated mapping"},
    )
    assert updated.status_code == 200, updated.text
    decision["records"][0]["expected_version"] = 4
    assert call(app, token, f"{base}/decisions", "POST", json=decision).status_code == 409
    archived = call(
        app,
        token,
        f"{base}/decisions",
        "POST",
        json={
            **decision,
            "records": [
                {"record_id": second["record_id"], "expected_version": 1},
            ],
            "decision": "archive",
        },
    )
    assert archived.status_code == 200 and archived.json()[0]["status"] == "archived"
    canceled = call(
        app,
        token,
        f"{base}/cancel",
        "POST",
        json={
            "expected_version": status(app, token, session)["version"],
            "reason": "Review closed",
        },
    )
    assert canceled.status_code == 200
    assert call(app, token, path, "PATCH", json=patch).status_code == 409
    assert call(app, token, f"{base}/records").status_code == 200
    with Session(migrated_engine) as db:
        revisions = list(
            db.scalars(
                select(EvidenceReviewRevision)
                .where(EvidenceReviewRevision.ordinal == first["ordinal"])
                .order_by(EvidenceReviewRevision.version)
            )
        )
        assert [row.status for row in revisions] == ["unreviewed", "eligible", "unreviewed"]
        assert revisions[0].candidate["amount_paisa"] == 100
        assert db.scalar(select(LedgerEntry.id)) is None


@pytest.mark.integration
def test_worker_extracts_local_csv_and_preserves_private_raw_provenance(
    ledger_app, migrated_engine
):
    app, (token, foreign), clock = ledger_app
    factory = sessionmaker(bind=migrated_engine)
    session = create(app, token)
    file_id = upload(app, token, session, 'নাম,মূল্য\n"দোকান\nএক",=1+2\n'.encode()).json()["id"]
    result = queue(app, token, session, [file_id])
    assert result.status_code == 202, result.text
    job = result.json()
    assert job["status"] == "queued" and job["files"][0]["attempts"] == 0
    assert queue(app, token, session, [file_id]).json()["id"] == job["id"]
    assert queue(app, token, session, [file_id, file_id]).status_code == 422
    assert queue(app, token, session, [str(uuid4())]).status_code == 404
    assert queue(app, foreign, session, [file_id]).status_code == 404
    assert run_once(factory, app.state.evidence_storage_path, lambda: clock[0])
    assert not run_once(factory, app.state.evidence_storage_path, lambda: clock[0])
    snapshot = status(app, token, session)
    assert snapshot["status"] == "review_ready"
    assert snapshot["jobs"][0]["files"][0]["record_count"] == 2
    path = f"{SESSIONS}/{session}/records"
    first = call(app, token, path, params={"limit": 1, "job_id": job["id"]}).json()
    second = call(
        app, token, path, params={"limit": 1, "job_id": job["id"], "cursor": first["next_cursor"]}
    ).json()
    assert second["items"][0]["locator"] == {"row": 2, "line_from": 2, "line_to": 3}
    assert second["items"][0]["raw"] == {"cells": ["দোকান\nএক", "=1+2"]}
    assert second["items"][0]["parser_version"] == "local-v1"
    assert second["items"][0]["status"] == "unreviewed"
    assert call(app, foreign, path).status_code == 404
    with Session(migrated_engine) as db:
        assert db.scalar(select(LedgerEntry.id)) is None


@pytest.mark.integration
def test_lease_renewal_expiry_and_fencing_after_three_attempts(ledger_app, migrated_engine):
    app, (token, _), clock = ledger_app
    factory = sessionmaker(bind=migrated_engine)
    now = lambda: clock[0]
    session = create(app, token)
    file_id = upload(app, token, session, b"row,1").json()["id"]
    assert queue(app, token, session, [file_id]).status_code == 202
    first = claim(factory, now)
    clock[0] += 30_000_000
    assert renew(factory, now, first)
    clock[0] += 90_000_000
    assert claim(factory, now) is None
    clock[0] += 30_000_000
    second = claim(factory, now)
    assert second.task_id == first.task_id and second.token != first.token
    assert not finish(
        factory, now, first, records=[({"row": 1}, {"cells": ["stale"]})], ocr_pages=[]
    )
    clock[0] += LEASE_US
    third = claim(factory, now)
    assert third.task_id == first.task_id
    clock[0] += LEASE_US
    assert claim(factory, now) is None
    task = status(app, token, session)["jobs"][0]["files"][0]
    assert (task["status"], task["attempts"], task["error_code"]) == ("failed", 3, "LEASE_EXPIRED")


@pytest.mark.integration
def test_cancellation_keeps_completed_records_and_prevents_inflight_publish(
    ledger_app, migrated_engine
):
    app, (token, _), clock = ledger_app
    factory = sessionmaker(bind=migrated_engine)
    now = lambda: clock[0]
    session = create(app, token)
    files = [upload(app, token, session, f"row,{i}".encode()).json()["id"] for i in range(3)]
    assert queue(app, token, session, files).status_code == 202
    first = claim(factory, now)
    assert finish(
        factory, now, first, records=[({"row": 1}, {"cells": ["finished"]})], ocr_pages=[]
    )
    inflight = claim(factory, now)
    version = status(app, token, session)["version"]
    path = f"{SESSIONS}/{session}/cancel"
    assert (
        call(
            app,
            token,
            path,
            "POST",
            json={"expected_version": version - 1, "reason": "Synthetic cancellation"},
        ).status_code
        == 409
    )
    canceled = call(
        app,
        token,
        path,
        "POST",
        json={"expected_version": version, "reason": "Synthetic cancellation"},
    )
    assert canceled.status_code == 200 and canceled.json()["status"] == "canceled"
    assert not finish(
        factory, now, inflight, records=[({"row": 1}, {"cells": ["discarded"]})], ocr_pages=[]
    )
    assert not renew(factory, now, inflight)
    assert claim(factory, now) is None
    assert queue(app, token, session, files[:1]).status_code == 409
    assert upload(app, token, session, b"new,row").status_code == 409
    assert len(call(app, token, f"{SESSIONS}/{session}/records").json()["items"]) == 1


@pytest.mark.integration
def test_publication_rollback_and_transient_retry(ledger_app, migrated_engine):
    app, (token, _), clock = ledger_app
    factory = sessionmaker(bind=migrated_engine)
    now = lambda: clock[0]
    session = create(app, token)
    file_id = upload(app, token, session, b"retry,row").json()["id"]
    assert queue(app, token, session, [file_id]).status_code == 202
    lease = claim(factory, now)

    def fail_commit(db):
        if db.scalar(select(ExtractedEvidence.ordinal)) is not None:
            raise RuntimeError("synthetic completion failure")

    event.listen(Session, "before_commit", fail_commit)
    try:
        with pytest.raises(RuntimeError, match="synthetic completion failure"):
            finish(factory, now, lease, records=[({"row": 1}, {"cells": ["test"]})], ocr_pages=[])
    finally:
        event.remove(Session, "before_commit", fail_commit)
    assert status(app, token, session)["jobs"][0]["files"][0]["status"] == "running"
    assert call(app, token, f"{SESSIONS}/{session}/records").json()["items"] == []
    assert finish(factory, now, lease, error_code="PARSER_TIMEOUT", retryable=True)
    assert claim(factory, now) is None
    clock[0] += 5_000_000
    second = claim(factory, now)
    assert finish(factory, now, second, error_code="INVALID_EVIDENCE")
    task = status(app, token, session)["jobs"][0]["files"][0]
    assert (task["attempts"], task["status"], task["error_code"]) == (
        2,
        "failed",
        "INVALID_EVIDENCE",
    )


@pytest.mark.unit
def test_pdf_mixed_pages_workbook_formulas_and_image_ocr():
    output = BytesIO()
    writer = PdfWriter()
    text_page = writer.add_blank_page(width=100, height=100)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    text_page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)}),
        }
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 5 5 Td (Synthetic text) Tj ET")
    text_page[NameObject("/Contents")] = writer._add_object(stream)
    writer.add_blank_page(width=100, height=100)
    writer.write(output)
    records, pages = extract_local("pdf", output.getvalue())
    assert records == [({"page": 1}, {"text": "Synthetic text"})] and pages == [2]
    assert extract_local("png", b"already checked at intake") == ([], [1])
    records, pages = extract_local("xlsx", workbook())
    assert records == [
        ({"sheet": "Synthetic", "row": 1}, {"cells": [{"ref": "A1", "value": "=1+2"}]})
    ]
    assert not pages
