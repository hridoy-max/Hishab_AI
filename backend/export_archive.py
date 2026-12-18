"""Create and publish owner archives without copying the database file."""

import hashlib
import json
import os
from zipfile import ZIP_DEFLATED, ZipFile

from account_exports import claim_export, complete_export, export_path
from auth.auth import utc_now_us
from database import Base
from evidence import EvidenceIntegrityError, read_original
from ledger import LedgerError, datetime_at
from sqlalchemy import select, text
from table import SourceFile

# Explicit business table allowlist. Identity, credentials and operational receipts are excluded.
EXPORT_TABLES = (
    "shops",
    "shop_day_coverage_revisions",
    "customers",
    "entries",
    "customer_allocations",
    "customer_writeoffs",
    "customer_identity_revisions",
    "correction_plans",
    "correction_groups",
    "entry_revisions",
    "products",
    "product_unit_versions",
    "product_units",
    "product_reorder_revisions",
    "stock_alert_episodes",
    "suppliers",
    "purchase_orders",
    "purchase_order_lines",
    "purchase_invoices",
    "purchase_receipts",
    "receiving_reviews",
    "inventory_movements",
    "supplier_payments",
    "supplier_payment_allocations",
    "sales_mode_activations",
    "sale_invoices",
    "sale_lines",
    "sale_tenders",
    "sale_changes",
    "sale_return_lines",
    "sale_price_revision_lines",
    "supplier_returns",
    "supplier_return_lines",
    "inventory_adjustments",
    "migration_sessions",
    "source_files",
    "extraction_jobs",
    "extraction_tasks",
    "extracted_evidence",
    "evidence_review_revisions",
    "opening_import_plans",
    "opening_plan_approvals",
    "opening_import_batches",
)
OMITTED_COLUMNS = {"lease_token", "lease_until_us"}


def json_bytes(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
    ).encode("utf-8")


def add_archive_member(archive, name, chunks):
    digest = hashlib.sha256()
    size = 0
    with archive.open(name, "w", force_zip64=True) as target:
        for chunk in chunks:
            target.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    return {"path": name, "sha256": digest.hexdigest(), "size_bytes": size}


def export_table_rows(db, shop_id, name):
    table = Base.metadata.tables[name]
    key = table.c.id if name == "shops" else table.c.shop_id
    columns = [column for column in table.c if column.name not in OMITTED_COLUMNS]
    rows = db.execute(
        select(*columns)
        .where(key == shop_id)
        .order_by(*table.primary_key)
        .execution_options(yield_per=200)
    ).mappings()
    for row in rows:
        yield json_bytes(dict(row)) + b"\n"


def build_archive(factory, evidence_root, root, lease, clock):
    partial = export_path(root, lease, ".exportpart")
    partial.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with partial.open("xb") as stream:
        os.chmod(partial, 0o600)
        with ZipFile(stream, "w", compression=ZIP_DEFLATED, compresslevel=1) as archive:
            with factory() as db:
                db.execute(text("BEGIN"))
                sources = db.execute(
                    select(SourceFile.session_id, SourceFile.id)
                    .where(SourceFile.shop_id == lease.shop_id)
                    .order_by(SourceFile.id)
                ).all()
                snapshot_at = datetime_at(clock()).isoformat()
                members = [
                    add_archive_member(
                        archive, f"records/{name}.jsonl", export_table_rows(db, lease.shop_id, name)
                    )
                    for name in EXPORT_TABLES
                ]
            # Source originals and metadata are immutable. Read the pinned list after the snapshot.
            with factory() as db:
                for session_id, file_id in sources:
                    _, original = read_original(
                        db, evidence_root, lease.shop_id, session_id, file_id
                    )
                    members.append(add_archive_member(archive, f"evidence/{file_id}", (original,)))
            archive.writestr(
                "manifest.json",
                json_bytes(
                    {
                        "format_version": 1,
                        "shop_id": str(lease.shop_id),
                        "snapshot_at": snapshot_at,
                        "members": members,
                    }
                ),
            )
        stream.flush()
        os.fsync(stream.fileno())
    size = partial.stat().st_size
    with partial.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    partial.replace(export_path(root, lease))
    return size, digest


def remove_attempt(root, lease):
    for suffix in (".exportpart", ".zip"):
        try:
            export_path(root, lease, suffix).unlink(missing_ok=True)
        except (OSError, LedgerError):
            pass


def run_export(factory, evidence_root, export_root, clock=utc_now_us):
    lease = claim_export(factory, clock)
    if lease is None:
        return False
    try:
        artifact = build_archive(factory, evidence_root, export_root, lease, clock)
    except (OSError, LedgerError) as error:
        remove_attempt(export_root, lease)
        integrity_error = isinstance(error, EvidenceIntegrityError)
        complete_export(
            factory,
            lease,
            clock,
            error_code="EXPORT_EVIDENCE_INTEGRITY"
            if integrity_error
            else "EXPORT_STORAGE_UNAVAILABLE",
            retry=not integrity_error,
        )
    else:
        # Leave a file in place if the commit outcome is unknown. Cleanup checks durable state.
        if not complete_export(factory, lease, clock, artifact=artifact):
            remove_attempt(export_root, lease)
    return True
