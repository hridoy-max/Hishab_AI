"""Private evidence metadata, deduplication and owner-scoped file storage."""

import hashlib
import os
from pathlib import Path
from uuid import UUID, uuid4

from evidence_formats import MAX_FILE_BYTES, MAX_SESSION_BYTES, MAX_SESSION_FILES
from extraction_queue import session_jobs, session_status
from ledger import LedgerError, conflict, datetime_at, not_found
from schemas import EvidenceFileView, EvidencePeriod, MigrationSessionRequest, MigrationSessionView
from sqlalchemy import select
from sqlalchemy.orm import Session
from table import MigrationSession, SourceFile


def storage_unavailable() -> LedgerError:
    return LedgerError(503, "EVIDENCE_UNAVAILABLE", "প্রমাণের ফাইলটি এখন পাওয়া যাচ্ছে না।")


class EvidenceIntegrityError(LedgerError):
    def __init__(self):
        super().__init__(503, "EVIDENCE_UNAVAILABLE", "প্রমাণের ফাইলটি এখন পাওয়া যাচ্ছে না।")


def get_session(db: Session, shop_id: UUID, session_id: UUID) -> MigrationSession:
    session = db.get(MigrationSession, (shop_id, session_id))
    if session is None:
        raise not_found()
    return session


def listed_files(db: Session, shop_id: UUID, session_id: UUID) -> list[SourceFile]:
    return list(
        db.scalars(
            select(SourceFile)
            .where(SourceFile.shop_id == shop_id, SourceFile.session_id == session_id)
            .order_by(SourceFile.created_at_us, SourceFile.id)
        )
    )


def file_view(row: SourceFile, *, duplicate: bool = False) -> EvidenceFileView:
    return EvidenceFileView(
        id=row.id,
        filename=row.filename,
        label=row.label,
        format=row.format,
        size_bytes=row.size_bytes,
        sha256=row.sha256,
        created_at=datetime_at(row.created_at_us),
        duplicate=duplicate,
    )


def session_view(db: Session, session: MigrationSession) -> MigrationSessionView:
    files = listed_files(db, session.shop_id, session.id)
    return MigrationSessionView(
        id=session.id,
        purpose=session.purpose,
        source_period=EvidencePeriod(date_from=session.source_start, date_to=session.source_end),
        created_at=datetime_at(session.created_at_us),
        file_count=len(files),
        total_bytes=sum(row.size_bytes for row in files),
        files=[file_view(row) for row in files],
        status=session_status(db, session),
        version=session.version,
        jobs=session_jobs(db, session),
        canceled_at=datetime_at(session.canceled_at_us)
        if session.canceled_at_us is not None
        else None,
        cancellation_reason=session.cancellation_reason,
    )


def create_session(db: Session, shop_id: UUID, now_us: int, body: MigrationSessionRequest):
    session = MigrationSession(
        shop_id=shop_id,
        purpose=body.purpose,
        source_start=body.source_period.date_from,
        source_end=body.source_period.date_to,
        created_at_us=now_us,
    )
    db.add(session)
    db.flush()
    return session_view(db, session)


def private_path(root: Path, shop_id: UUID, session_id: UUID, file_id: UUID) -> Path:
    location = root / shop_id.hex / session_id.hex / file_id.hex
    if location.resolve() != location:
        raise storage_unavailable()
    return location


def write_original(path: Path, data: bytes) -> None:
    created = False
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with path.open("xb") as stream:
            created = True
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        if created:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        raise storage_unavailable() from None


def attach_original(
    db: Session,
    root: Path,
    shop_id: UUID,
    session_id: UUID,
    now_us: int,
    *,
    filename: str,
    label: str | None,
    file_format: str,
    data: bytes,
) -> tuple[EvidenceFileView, Path | None]:
    session = get_session(db, shop_id, session_id)
    if session.canceled_at_us is not None:
        raise conflict("IMPORT_CANCELED", "এই আমদানি সেশন বাতিল হয়েছে।")
    digest = hashlib.sha256(data).hexdigest()
    files = listed_files(db, shop_id, session_id)
    duplicate = next((row for row in files if row.sha256 == digest), None)
    if duplicate is not None:
        read_original(db, root, shop_id, session_id, duplicate.id)
        return file_view(duplicate, duplicate=True), None
    if (
        len(files) >= MAX_SESSION_FILES
        or sum(row.size_bytes for row in files) + len(data) > MAX_SESSION_BYTES
    ):
        raise LedgerError(413, "EVIDENCE_SESSION_LIMIT", "এই সেশনের ফাইল সীমা পূর্ণ হয়েছে।")
    row = SourceFile(
        id=uuid4(),
        shop_id=shop_id,
        session_id=session_id,
        filename=filename,
        label=label,
        format=file_format,
        size_bytes=len(data),
        sha256=digest,
        created_at_us=now_us,
    )
    db.add(row)
    session.version += 1
    db.flush()
    result = file_view(row)
    path = private_path(root, shop_id, session_id, row.id)
    write_original(path, data)
    return result, path


def read_original(
    db: Session, root: Path, shop_id: UUID, session_id: UUID, file_id: UUID
) -> tuple[SourceFile, bytes]:
    row = db.get(SourceFile, (shop_id, file_id))
    if row is None or row.session_id != session_id:
        raise not_found()
    try:
        with private_path(root, shop_id, session_id, file_id).open("rb") as stream:
            data = stream.read(MAX_FILE_BYTES + 1)
    except OSError:
        raise storage_unavailable() from None
    if len(data) != row.size_bytes or hashlib.sha256(data).hexdigest() != row.sha256:
        raise EvidenceIntegrityError()
    return row, data
