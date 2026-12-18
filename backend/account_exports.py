"""Private account export jobs, expiry and checked download access."""

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from uuid import UUID, uuid4

from auth.auth import user_can_authenticate, utc_now_us
from extraction_queue import writer
from ledger import LedgerError, conflict, datetime_at, not_found
from schemas import AccountExportView
from sqlalchemy import or_, select, update
from table import AccountExport, AccountExportDownload, Shop, User

LEASE_US = 600_000_000
RETENTION_US = 86_400_000_000
MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class ExportLease:
    shop_id: UUID
    export_id: UUID
    token: UUID


def export_path(root, lease, suffix=".zip"):
    path = root / lease.shop_id.hex / lease.export_id.hex / (lease.token.hex + suffix)
    if path.resolve() != root.resolve() / path.relative_to(root):
        raise storage_unavailable()
    return path


def storage_unavailable():
    return LedgerError(503, "EXPORT_STORAGE_UNAVAILABLE", "এক্সপোর্ট ফাইল এখন পাওয়া যাচ্ছে না।")


def export_view(job, now_us):
    status = job.status
    if status == "ready" and job.expires_at_us <= now_us:
        status = "expired"
    return AccountExportView(
        id=job.id,
        status=status,
        requested_at=datetime_at(job.requested_at_us),
        completed_at=datetime_at(job.completed_at_us) if job.completed_at_us is not None else None,
        expires_at=datetime_at(job.expires_at_us) if job.expires_at_us is not None else None,
        error_code=job.error_code,
        size_bytes=job.size_bytes if status == "ready" else None,
        sha256=job.sha256 if status == "ready" else None,
    )


def queue_export(db, shop_id, key, now_us):
    job = db.get(AccountExport, (shop_id, key))
    if job is not None:
        return export_view(job, now_us), True
    if (
        db.scalar(
            select(AccountExport.id)
            .where(
                AccountExport.shop_id == shop_id, AccountExport.status.in_(("queued", "running"))
            )
            .limit(1)
        )
        is not None
    ):
        raise conflict("EXPORT_IN_PROGRESS", "একটি এক্সপোর্ট ইতিমধ্যে প্রস্তুত হচ্ছে।")
    job = AccountExport(
        id=key,
        shop_id=shop_id,
        requested_by=db.get(Shop, shop_id).owner_id,
        status="queued",
        requested_at_us=now_us,
        available_at_us=now_us,
    )
    db.add(job)
    return export_view(job, now_us), False


def get_export(db, shop_id, export_id):
    job = db.get(AccountExport, (shop_id, export_id))
    if job is None:
        raise not_found()
    return job


def claim_export(factory, clock=utc_now_us):
    with writer(factory, clock) as (db, now_us):
        expired = (AccountExport.status == "running") & (AccountExport.lease_until_us <= now_us)
        db.execute(
            update(AccountExport)
            .where(expired, AccountExport.attempts >= MAX_ATTEMPTS)
            .values(
                status="failed",
                lease_token=None,
                lease_until_us=None,
                error_code="EXPORT_INTERRUPTED",
            )
        )
        job = db.scalar(
            select(AccountExport)
            .where(
                or_(
                    (AccountExport.status == "queued") & (AccountExport.available_at_us <= now_us),
                    expired,
                ),
                AccountExport.attempts < MAX_ATTEMPTS,
            )
            .order_by(AccountExport.available_at_us, AccountExport.id)
            .limit(1)
        )
        if job is None:
            return None
        shop = db.get(Shop, job.shop_id)
        if shop.owner_id != job.requested_by or not user_can_authenticate(
            db.get(User, shop.owner_id), now_us
        ):
            job.status = "failed"
            job.error_code = "EXPORT_OWNER_INACTIVE"
            job.lease_token = job.lease_until_us = None
            return None
        job.attempts += 1
        job.status = "running"
        job.error_code = None
        job.lease_token = uuid4()
        job.lease_until_us = now_us + LEASE_US
        return ExportLease(job.shop_id, job.id, job.lease_token)


def complete_export(factory, lease, clock, *, artifact=None, error_code=None, retry=False):
    with writer(factory, clock) as (db, now_us):
        job = db.get(AccountExport, (lease.shop_id, lease.export_id))
        if (
            job.status != "running"
            or job.lease_token != lease.token
            or job.lease_until_us <= now_us
        ):
            return False
        shop = db.get(Shop, job.shop_id)
        if shop.owner_id != job.requested_by or not user_can_authenticate(
            db.get(User, shop.owner_id), now_us
        ):
            error_code, retry, artifact = "EXPORT_OWNER_INACTIVE", False, None
        job.lease_token = job.lease_until_us = None
        if artifact is None:
            job.status = "queued" if retry and job.attempts < MAX_ATTEMPTS else "failed"
            job.available_at_us = now_us + 5_000_000 * job.attempts
            job.error_code = error_code
            return False
        job.status = "ready"
        job.artifact_token = lease.token
        job.completed_at_us = now_us
        job.expires_at_us = now_us + RETENTION_US
        job.size_bytes, job.sha256 = artifact
        return True


def download_lease(job, now_us):
    if export_view(job, now_us).status != "ready":
        raise conflict("EXPORT_NOT_DOWNLOADABLE", "এক্সপোর্টটি এখনও প্রস্তুত নয় বা মেয়াদ শেষ হয়েছে।")
    return ExportLease(job.shop_id, job.id, job.artifact_token)


def verified_download(root, lease, size, digest):
    stream = None
    try:
        stream = export_path(root, lease).open("rb")
        if stream.seek(0, 2) != size:
            raise storage_unavailable()
        stream.seek(0)
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise storage_unavailable()
        stream.seek(0)
        return stream
    except (OSError, LedgerError):
        if stream is not None:
            stream.close()
        raise storage_unavailable() from None


def record_download(db, lease, now_us):
    job = get_export(db, lease.shop_id, lease.export_id)
    if download_lease(job, now_us) != lease:
        raise storage_unavailable()
    db.add(
        AccountExportDownload(
            shop_id=lease.shop_id,
            export_id=lease.export_id,
            actor_id=db.get(Shop, lease.shop_id).owner_id,
            authorized_at_us=now_us,
        )
    )


def stream_zip(stream) -> Iterator[bytes]:
    with stream:
        while chunk := stream.read(64 * 1024):
            yield chunk


def clean_exports(factory, root, clock=utc_now_us):
    with writer(factory, clock) as (db, now_us):
        for path in root.glob("*/*/*"):
            if path.suffix not in {".zip", ".exportpart"}:
                continue
            try:
                lease = ExportLease(
                    UUID(hex=path.parent.parent.name),
                    UUID(hex=path.parent.name),
                    UUID(hex=path.stem),
                )
            except ValueError:
                continue
            try:
                canonical_path = export_path(root, lease, path.suffix)
            except LedgerError:
                continue
            if canonical_path != path:
                continue
            job = db.get(AccountExport, (lease.shop_id, lease.export_id))
            if job is not None and (
                (
                    job.status == "running"
                    and job.lease_token == lease.token
                    and job.lease_until_us > now_us
                )
                or (
                    job.status == "ready"
                    and job.artifact_token == lease.token
                    and job.expires_at_us > now_us
                )
            ):
                continue
            try:
                path.unlink(missing_ok=True)
            except OSError:
                continue
        db.execute(
            update(AccountExport)
            .where(AccountExport.status == "ready", AccountExport.expires_at_us <= now_us)
            .values(status="expired", artifact_token=None, size_bytes=None, sha256=None)
        )
