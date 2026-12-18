from io import BytesIO
from uuid import uuid4

import pytest
from extraction_queue import LEASE_US, claim, finish, renew
from extraction_worker import run_once
from local_extract import extract_local
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import event, select
from sqlalchemy.orm import Session, sessionmaker
from table import ExtractedEvidence, LedgerEntry

from tests.test_evidence import SESSIONS, create, upload, workbook
from tests.test_ledger import call

pytest_plugins = ["tests.test_ledger"]


def queue(app, token, session, ids):
    return call(app, token, f"{SESSIONS}/{session}/analyze", "POST", json={"file_ids": ids})


def status(app, token, session):
    return call(app, token, f"{SESSIONS}/{session}").json()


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
