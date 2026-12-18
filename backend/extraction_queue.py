"""Transactional extraction queue, fenced leases and per-file publication."""

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID, uuid4

from auth.auth import user_can_authenticate
from ledger import conflict, datetime_at, not_found
from schemas import AnalyzeEvidenceRequest, ExtractionJobView, ExtractionTaskView
from shop import post_fingerprint
from sqlalchemy import and_, insert, or_, select, text, update
from sqlalchemy.orm import Session
from table import (
    ExtractedEvidence,
    ExtractionJob,
    ExtractionTask,
    MigrationSession,
    Shop,
    SourceFile,
    User,
)

LEASE_US = 120_000_000
MAX_ATTEMPTS = 3


def get_tasks(db: Session, job: ExtractionJob) -> list[ExtractionTask]:
    return list(
        db.scalars(
            select(ExtractionTask)
            .where(
                ExtractionTask.shop_id == job.shop_id,
                ExtractionTask.job_id == job.id,
            )
            .order_by(ExtractionTask.file_id)
        )
    )


def job_status(tasks: list[ExtractionTask]) -> str:
    states = {task.status for task in tasks}
    if len(states) == 1:
        return next(iter(states))
    if states & {"queued", "running"}:
        return "running"
    if "canceled" in states:
        return "canceled"
    return "partial"


def job_view(db: Session, job: ExtractionJob) -> ExtractionJobView:
    tasks = get_tasks(db, job)
    return ExtractionJobView(
        id=job.id,
        parser_version=job.parser_version,
        created_at=datetime_at(job.created_at_us),
        status=job_status(tasks),
        files=[
            ExtractionTaskView(
                file_id=task.file_id,
                status=task.status,
                attempts=task.attempts,
                record_count=task.record_count,
                ocr_pages=task.ocr_pages,
                error_code=task.error_code,
            )
            for task in tasks
        ],
    )


def session_jobs(db: Session, session: MigrationSession) -> list[ExtractionJobView]:
    jobs = db.scalars(
        select(ExtractionJob)
        .where(
            ExtractionJob.shop_id == session.shop_id,
            ExtractionJob.session_id == session.id,
        )
        .order_by(ExtractionJob.created_at_us.desc(), ExtractionJob.id.desc())
        .limit(25)
    )
    return [job_view(db, job) for job in jobs]


def session_status(db: Session, session: MigrationSession) -> str:
    if session.canceled_at_us is not None:
        return "canceled"
    states = set(
        db.scalars(
            select(ExtractionTask.status)
            .where(
                ExtractionTask.shop_id == session.shop_id,
                ExtractionTask.session_id == session.id,
            )
            .distinct()
        )
    )
    if not states:
        return "staging"
    if states & {"queued", "running"}:
        return "extracting"
    if states == {"succeeded"}:
        return "review_ready"
    return next(iter(states)) if len(states) == 1 else "partial"


def enqueue(db: Session, session: MigrationSession, now_us: int, body: AnalyzeEvidenceRequest):
    fingerprint = post_fingerprint(
        "/api/v1/migration/sessions/analyze", body.model_dump(mode="json")
    )
    existing = db.scalar(
        select(ExtractionJob).where(
            ExtractionJob.shop_id == session.shop_id,
            ExtractionJob.session_id == session.id,
            ExtractionJob.fingerprint == fingerprint,
        )
    )
    if existing is not None:
        return job_view(db, existing)
    if session.canceled_at_us is not None:
        raise conflict("IMPORT_CANCELED", "এই আমদানি সেশন বাতিল হয়েছে।")
    files = set(
        db.scalars(
            select(SourceFile.id).where(
                SourceFile.shop_id == session.shop_id,
                SourceFile.session_id == session.id,
                SourceFile.id.in_(body.file_ids),
            )
        )
    )
    if files != set(body.file_ids):
        raise not_found()
    job = ExtractionJob(
        shop_id=session.shop_id,
        session_id=session.id,
        fingerprint=fingerprint,
        parser_version=body.parser_version,
        created_at_us=now_us,
    )
    db.add(job)
    db.flush()
    db.add_all(
        ExtractionTask(
            shop_id=session.shop_id,
            session_id=session.id,
            job_id=job.id,
            file_id=file_id,
            available_at_us=now_us,
        )
        for file_id in body.file_ids
    )
    session.version += 1
    db.flush()
    return job_view(db, job)


def cancel(db: Session, session: MigrationSession, version: int, reason: str, now_us: int) -> None:
    if session.version != version:
        raise conflict("VERSION_CONFLICT", "সেশনের তথ্য বদলেছে। আবার চেষ্টা করুন।")
    if session.canceled_at_us is not None:
        raise conflict("IMPORT_CANCELED", "এই আমদানি সেশন বাতিল হয়েছে।")
    session.canceled_at_us = now_us
    session.cancellation_reason = reason
    session.version += 1
    db.execute(
        update(ExtractionTask)
        .where(
            ExtractionTask.shop_id == session.shop_id,
            ExtractionTask.session_id == session.id,
            ExtractionTask.status.in_(("queued", "running")),
        )
        .values(status="canceled", lease_token=None, lease_until_us=None, error_code=None)
    )
    db.flush()


@dataclass(frozen=True)
class Lease:
    shop_id: UUID
    session_id: UUID
    task_id: UUID
    file_id: UUID
    token: UUID
    parser_version: str


@contextmanager
def writer(factory, clock: Callable[[], int]):
    with factory() as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        yield db, clock()


def claim(factory, clock) -> Lease | None:
    with writer(factory, clock) as (db, now):
        expired = and_(ExtractionTask.status == "running", ExtractionTask.lease_until_us <= now)
        db.execute(
            update(ExtractionTask)
            .where(expired, ExtractionTask.attempts >= MAX_ATTEMPTS)
            .values(
                status="failed", lease_token=None, lease_until_us=None, error_code="LEASE_EXPIRED"
            )
        )
        result = db.execute(
            select(ExtractionTask, ExtractionJob.parser_version)
            .join(
                ExtractionJob,
                (ExtractionJob.shop_id == ExtractionTask.shop_id)
                & (ExtractionJob.id == ExtractionTask.job_id),
            )
            .join(
                MigrationSession,
                (MigrationSession.shop_id == ExtractionTask.shop_id)
                & (MigrationSession.id == ExtractionTask.session_id),
            )
            .join(Shop, Shop.id == ExtractionTask.shop_id)
            .join(User, User.id == Shop.owner_id)
            .where(
                MigrationSession.canceled_at_us.is_(None),
                User.disabled.is_(False),
                User.email_verified_at_us >= User.created_at_us,
                User.email_verified_at_us <= now,
                ExtractionTask.attempts < MAX_ATTEMPTS,
                or_(
                    and_(ExtractionTask.status == "queued", ExtractionTask.available_at_us <= now),
                    expired,
                ),
            )
            .order_by(
                ExtractionTask.available_at_us, ExtractionJob.created_at_us, ExtractionTask.id
            )
            .limit(1)
        ).one_or_none()
        if result is None:
            return None
        task, parser = result
        task.attempts += 1
        task.status = "running"
        task.lease_token = uuid4()
        task.lease_until_us = now + LEASE_US
        task.error_code = None
        return Lease(task.shop_id, task.session_id, task.id, task.file_id, task.lease_token, parser)


def live_task(db: Session, lease: Lease, now: int) -> ExtractionTask | None:
    session = db.get(MigrationSession, (lease.shop_id, lease.session_id))
    task = db.get(ExtractionTask, (lease.shop_id, lease.task_id))
    if (
        session is None
        or session.canceled_at_us is not None
        or task is None
        or task.status != "running"
        or task.session_id != lease.session_id
        or task.lease_token != lease.token
        or task.lease_until_us <= now
    ):
        return None
    shop = db.get(Shop, lease.shop_id)
    if shop is None or not user_can_authenticate(db.get(User, shop.owner_id), now):
        return None
    return task


def renew(factory, clock, lease: Lease) -> bool:
    with writer(factory, clock) as (db, now):
        task = live_task(db, lease, now)
        if task is None:
            return False
        task.lease_until_us = now + LEASE_US
        return True


def finish(
    factory, clock, lease: Lease, *, records=None, ocr_pages=None, error_code=None, retryable=False
) -> bool:
    with writer(factory, clock) as (db, now):
        task = live_task(db, lease, now)
        if task is None:
            return False
        task.lease_token = task.lease_until_us = None
        task.error_code = error_code
        if error_code:
            task.status = "queued" if retryable and task.attempts < MAX_ATTEMPTS else "failed"
            task.available_at_us = now + 5_000_000 * task.attempts
            return True
        task.record_count = len(records)
        task.ocr_pages = ocr_pages
        task.status = "needs_ocr" if ocr_pages else "succeeded"
        for start in range(0, len(records), 500):
            db.execute(
                insert(ExtractedEvidence),
                [
                    {
                        "shop_id": task.shop_id,
                        "session_id": task.session_id,
                        "task_id": task.id,
                        "ordinal": index,
                        "locator": locator,
                        "raw": raw,
                    }
                    for index, (locator, raw) in enumerate(
                        records[start : start + 500], start=start + 1
                    )
                ],
            )
        return True
