import hashlib
import json
from io import BytesIO
from uuid import UUID, uuid4
from zipfile import ZipFile

import export_archive
import pytest
from account_exports import (
    LEASE_US,
    RETENTION_US,
    claim_export,
    clean_exports,
    complete_export,
    export_path,
)
from evidence import private_path
from export_archive import run_export
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from table import AccountExportDownload, Customer, SourceFile

from tests.test_auth import issued
from tests.test_evidence import create, upload
from tests.test_ledger import call, customer

pytest_plugins = ["tests.test_ledger"]
EXPORTS = "/account/export"
CONFIRM = {"scope": "own_shop", "confirmed": True}


@pytest.mark.integration
def test_export_recovers_dead_worker_and_only_owner_can_download_until_expiry(
    ledger_app, migrated_engine, owners, monkeypatch
):
    app, (token, foreign), clock = ledger_app
    factory = sessionmaker(bind=migrated_engine)
    root = app.state.account_export_path
    evidence_root = app.state.evidence_storage_path
    yours = customer(app, token, name="Synthetic archive customer")
    customer(app, foreign, name="Synthetic foreign customer")
    session = create(app, token)
    ascii_source = b"test,amount\nsynthetic,42\n"
    evidence = upload(app, token, session, ascii_source).json()
    assert call(app, None, EXPORTS, "POST", json=CONFIRM).status_code == 401
    assert (
        call(app, token, EXPORTS, "POST", json={**CONFIRM, "confirmed": False}).status_code == 422
    )
    key = uuid4()
    accepted = call(app, token, EXPORTS, "POST", key, json=CONFIRM)
    assert accepted.status_code == 202, accepted.text
    job_id = accepted.json()["id"]
    replay = call(app, token, EXPORTS, "POST", key, json=CONFIRM)
    assert replay.json()["id"] == job_id and replay.headers["Idempotent-Replay"] == "true"
    assert call(app, token, EXPORTS, "POST", json=CONFIRM).status_code == 409
    path = f"{EXPORTS}/{job_id}"
    assert call(app, foreign, path).status_code == 404
    assert call(app, foreign, path, params={"download": True}).status_code == 404
    assert call(app, token, path, params={"download": True}).status_code == 409

    orphan = claim_export(factory, lambda: clock[0])
    partial = export_path(root, orphan, ".exportpart")
    partial.parent.mkdir(parents=True)
    partial.write_bytes(b"abandoned")
    assert not run_export(factory, evidence_root, root, lambda: clock[0])
    clock[0] += LEASE_US + 1

    def interrupted_after_commit(*args, **kwargs):
        assert complete_export(*args, **kwargs)
        raise RuntimeError("Synthetic interruption after commit")

    with monkeypatch.context() as patch:
        patch.setattr(export_archive, "complete_export", interrupted_after_commit)
        with pytest.raises(RuntimeError, match="Synthetic interruption"):
            run_export(factory, evidence_root, root, lambda: clock[0])
    assert not complete_export(factory, orphan, lambda: clock[0], artifact=(10, "0" * 64))
    clean_exports(factory, root, lambda: clock[0])
    assert not partial.exists()

    ready = call(app, token, path).json()
    assert ready["status"] == "ready"
    result = call(app, token, path, params={"download": True})
    assert result.status_code == 200, result.text
    assert result.headers["Cache-Control"] == "no-store"
    assert len(result.content) == ready["size_bytes"]
    assert hashlib.sha256(result.content).hexdigest() == ready["sha256"]
    with ZipFile(BytesIO(result.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert {entry["path"] for entry in manifest["members"]} == set(archive.namelist()) - {
            "manifest.json"
        }
        for entry in manifest["members"]:
            member = archive.read(entry["path"])
            assert len(member) == entry["size_bytes"]
            assert hashlib.sha256(member).hexdigest() == entry["sha256"]
        rows = [json.loads(line) for line in archive.read("records/customers.jsonl").splitlines()]
        assert [row["id"] for row in rows] == [yours["id"]]
        assert "records/users.jsonl" not in archive.namelist()
        assert "records/auth_sessions.jsonl" not in archive.namelist()
        assert archive.read(f"evidence/{evidence['id']}") == ascii_source

    [artifact] = root.glob("*/*/*.zip")
    artifact.write_bytes(b"corrupt archive")
    assert call(app, token, path, params={"download": True}).status_code == 503
    assert call(app, token, "/auth/logout", "POST").status_code == 204
    assert call(app, token, path, params={"download": True}).status_code == 401
    clock[0] += RETENTION_US
    fresh = issued(migrated_engine, owners[0], now=clock[0]).token
    assert call(app, fresh, path).json()["status"] == "expired"
    assert call(app, fresh, path, params={"download": True}).status_code == 409
    clean_exports(factory, root, lambda: clock[0])
    assert not artifact.exists()
    with Session(migrated_engine) as db:
        assert len(db.scalars(select(AccountExportDownload)).all()) == 1
        assert db.get(Customer, (orphan.shop_id, UUID(yours["id"]))) is not None
    assert (
        private_path(
            evidence_root, orphan.shop_id, UUID(session), UUID(evidence["id"])
        ).read_bytes()
        == ascii_source
    )


@pytest.mark.integration
def test_bad_original_fails_export_without_publication(ledger_app, migrated_engine):
    app, (token, _), clock = ledger_app
    session = create(app, token)
    evidence = upload(app, token, session, b"original,123\n").json()
    with Session(migrated_engine) as db:
        source = db.scalar(select(SourceFile).where(SourceFile.id == UUID(evidence["id"])))
        private_path(
            app.state.evidence_storage_path, source.shop_id, source.session_id, source.id
        ).write_bytes(b"changed")
    accepted = call(app, token, EXPORTS, "POST", json=CONFIRM)
    assert accepted.status_code == 202, accepted.text
    assert run_export(
        sessionmaker(bind=migrated_engine),
        app.state.evidence_storage_path,
        app.state.account_export_path,
        lambda: clock[0],
    )
    job = call(app, token, f"{EXPORTS}/{accepted.json()['id']}").json()
    assert job["status"] == "failed" and job["error_code"] == "EXPORT_EVIDENCE_INTEGRITY"
    assert list(app.state.account_export_path.glob("*/*/*")) == []
