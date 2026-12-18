import hashlib
from io import BytesIO
from uuid import UUID, uuid4
from zipfile import ZipFile

import pytest
from evidence_formats import validate_evidence
from ledger import LedgerError
from PIL import Image
from pypdf import PdfWriter
from sqlalchemy import event, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from table import LedgerEntry, SourceFile

from tests.test_ledger import call
from tests.test_signup_http import request

pytest_plugins = ["tests.test_ledger"]
SESSIONS = "/migration/sessions"
PAYLOAD = {
    "purpose": "Synthetic historical ledger",
    "currency": "BDT",
    "source_period": {"date_from": "2024-01-01", "date_to": "2024-01-31"},
}


def create(app, token, key=None):
    result = call(app, token, SESSIONS, "POST", key, json=PAYLOAD)
    assert result.status_code == 201, result.text
    return result.json()["id"]


def upload(app, token, session_id, data, filename="ledger.csv"):
    return request(
        app,
        f"/api/v1{SESSIONS}/{session_id}/files",
        headers={"Authorization": f"Bearer {token}"} if token else {},
        files={"file": (filename, data, "application/octet-stream")},
        data={"label": "Synthetic evidence"},
    )


@pytest.mark.contract
def test_private_upload_dedup_and_download_authorization(ledger_app, migrated_engine):
    app, (token, foreign), _ = ledger_app
    key = uuid4()
    session = create(app, token, key)
    assert create(app, token, key) == session
    other_session = create(app, token)
    foreign_session = create(app, foreign)
    data = "নাম,পরিমাণ\nপরীক্ষা,30\n".encode()
    initial = upload(app, token, session, data)
    assert initial.status_code == 201, initial.text
    attached = initial.json()
    assert attached["sha256"] == hashlib.sha256(data).hexdigest()
    assert not attached["duplicate"]
    duplicate = upload(app, token, session, data, "another.csv").json()
    assert duplicate["duplicate"] and duplicate["id"] == attached["id"]
    assert upload(app, token, other_session, data).json()["id"] != attached["id"]
    assert upload(app, foreign, foreign_session, data).json()["id"] != attached["id"]
    status = call(app, token, f"{SESSIONS}/{session}").json()
    assert status["file_count"] == 1 and status["total_bytes"] == len(data)
    assert status["status"] == "staging" and status["files"] == [attached]
    assert upload(app, foreign, session, data).status_code == 404
    assert upload(app, None, session, data).status_code == 401
    assert call(app, foreign, f"{SESSIONS}/{session}").status_code == 404
    path = f"{SESSIONS}/{session}/files/{attached['id']}"
    assert call(app, foreign, path).status_code == 404
    assert call(app, token, path.replace(session, other_session)).status_code == 404
    download = call(app, token, path)
    assert download.content == data and download.headers["cache-control"] == "no-store"
    assert download.headers["content-disposition"].startswith("attachment;")
    assert download.headers["content-type"] == "application/octet-stream"
    assert call(app, token, "/auth/logout", "POST").status_code == 204
    assert call(app, token, path).status_code == 401
    with Session(migrated_engine) as db:
        assert db.scalar(select(LedgerEntry.id)) is None
    with (
        pytest.raises(IntegrityError, match="immutable original evidence"),
        migrated_engine.begin() as connection,
    ):
        connection.execute(text("DELETE FROM source_files"))


@pytest.mark.integration
def test_invalid_uploads_limits_and_storage_error(ledger_app, monkeypatch):
    app, (token, _), _ = ledger_app
    session = create(app, token)
    for filename, data in (
        ("fake.pdf", b"id,amount\n1,2"),
        ("../name.csv", b"id\n1"),
        ("bad.csv", b"\xff"),
    ):
        assert upload(app, token, session, data, filename).status_code == 415
    assert upload(app, token, session, b"x" * (10 * 1024 * 1024 + 1)).status_code == 413
    monkeypatch.setattr("evidence.MAX_SESSION_FILES", 1)
    good = upload(app, token, session, b"id,amount\n1,2").json()
    assert (
        upload(app, token, session, b"id,amount\n1,3").json()["error"]["code"]
        == "EVIDENCE_SESSION_LIMIT"
    )
    root = app.state.evidence_storage_path
    found = list(root.rglob(UUID(good["id"]).hex))
    assert len(found) == 1
    found[0].write_bytes(b"tampered")
    downloaded = call(app, token, f"{SESSIONS}/{session}/files/{good['id']}")
    assert downloaded.status_code == 503


@pytest.mark.integration
def test_failed_upload_commit_removes_unpublished_file(ledger_app, migrated_engine):
    app, (token, _), _ = ledger_app
    session = create(app, token)

    def fail_attached(database_session):
        if database_session.scalar(select(SourceFile.id)) is not None:
            raise RuntimeError("synthetic upload commit failure")

    event.listen(Session, "before_commit", fail_attached)
    try:
        assert upload(app, token, session, b"label,1").status_code == 500
    finally:
        event.remove(Session, "before_commit", fail_attached)
    assert not any(path.is_file() for path in app.state.evidence_storage_path.rglob("*"))
    with Session(migrated_engine) as db:
        assert db.scalar(select(SourceFile.id)) is None
    assert upload(app, token, session, b"label,1").status_code == 201


def workbook(*, external=False):
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            (
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Override PartName="/xl/workbook.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                "</Types>"
            ),
        )
        archive.writestr(
            "xl/workbook.xml",
            (
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Synthetic" sheetId="1" r:id="rId1"/></sheets></workbook>'
            ),
        )
        relationship = ' TargetMode="External"' if external else ""
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            (
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet1.xml"{relationship}/></Relationships>'
            ),
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            (
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheetData><row r="1"><c r="A1"><f>1+2</f><v>3</v></c></row></sheetData></worksheet>'
            ),
        )
    return output.getvalue()


@pytest.mark.unit
def test_pdf_images_and_workbook_structure_and_limits(monkeypatch):
    pdf = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=30, height=30)
    writer.write(pdf)
    assert validate_evidence("one.pdf", pdf.getvalue()) == "pdf"
    writer.encrypt("synthetic-password")
    encrypted = BytesIO()
    writer.write(encrypted)
    with pytest.raises(LedgerError) as rejection:
        validate_evidence("encrypted.pdf", encrypted.getvalue())
    assert rejection.value.status == 415
    for fmt in ("png", "jpeg"):
        stream = BytesIO()
        Image.new("RGB", (5, 5)).save(stream, format=fmt.upper())
        assert validate_evidence(f"one.{fmt}", stream.getvalue()) == fmt
    assert validate_evidence("ledger.xlsx", workbook()) == "xlsx"
    with pytest.raises(LedgerError) as rejection:
        validate_evidence("external.xlsx", workbook(external=True))
    assert rejection.value.status == 415
    monkeypatch.setattr("evidence_formats.MAX_IMAGE_PIXELS", 24)
    with pytest.raises(LedgerError) as rejection:
        validate_evidence("large.jpeg", stream.getvalue())
    assert rejection.value.status == 413
