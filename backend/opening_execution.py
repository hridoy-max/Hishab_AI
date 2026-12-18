"""Queue and post approved openings one customer transaction at a time."""

from datetime import date
from hmac import compare_digest
from uuid import UUID

from auth.auth import user_can_authenticate, utc_now_us
from evidence import EvidenceIntegrityError, get_session, read_original
from extraction_queue import writer
from import_plans import PLAN_HASH_SCOPE, freeze_group, revalidate_opening_plan
from ledger import LedgerError, add_entry, business_date_at, conflict, not_found
from schemas import OpeningBatchView, OpeningEvidenceGroup, OpeningImportExecutionView
from shop import post_fingerprint
from sqlalchemy import select, update
from table import (
    LedgerEntry,
    OpeningImportBatch,
    OpeningImportPlan,
    OpeningPlanApproval,
    Shop,
    User,
)

RETRY_DELAY_US = 5_000_000


def plan_batches(plan):
    return (
        select(OpeningImportBatch)
        .where(OpeningImportBatch.shop_id == plan.shop_id, OpeningImportBatch.plan_id == plan.id)
        .order_by(OpeningImportBatch.customer_id)
    )


def check_posting_date(plan, now_us):
    if date.fromisoformat(plan.snapshot["cutover_business_date"]) != business_date_at(now_us):
        raise conflict("IMPORT_CUTOVER_DAY_MISMATCH", "শুধু অনুমোদিত দিনে শুরুর বকেয়া যোগ করা যাবে।")


def enqueue_openings(db, session, body, now_us, root):
    plan = db.get(OpeningImportPlan, (session.shop_id, body.plan_id))
    if plan is None or plan.session_id != session.id:
        raise not_found()
    approval = db.get(OpeningPlanApproval, (session.shop_id, plan.id))
    if (
        approval is None
        or approval.actor_id != db.get(Shop, session.shop_id).owner_id
        or not compare_digest(approval.plan_hash, body.approved_hash)
    ):
        raise conflict("IMPORT_APPROVAL_REQUIRED", "ঠিক এই প্রিভিউর মালিকের অনুমোদন প্রয়োজন।")
    existing = list(db.scalars(plan_batches(plan)))
    if not existing:
        check_posting_date(plan, now_us)
        revalidate_opening_plan(db, plan, root)
        existing = [
            OpeningImportBatch(
                shop_id=plan.shop_id,
                plan_id=plan.id,
                customer_id=UUID(effect["customer_id"]),
                status="queued",
                available_at_us=now_us,
            )
            for effect in plan.snapshot["effects"]
        ]
        db.add_all(existing)
    return OpeningImportExecutionView(
        plan_id=plan.id,
        batches=[
            OpeningBatchView(
                customer_id=batch.customer_id,
                status=batch.status,
                entry_id=batch.entry_id,
                error_code=batch.error_code,
            )
            for batch in sorted(existing, key=lambda batch: batch.customer_id)
        ],
    )


def cancel_openings(db, session):
    plan_ids = select(OpeningImportPlan.id).where(
        OpeningImportPlan.shop_id == session.shop_id, OpeningImportPlan.session_id == session.id
    )
    db.execute(
        update(OpeningImportBatch)
        .where(
            OpeningImportBatch.shop_id == session.shop_id,
            OpeningImportBatch.plan_id.in_(plan_ids),
            OpeningImportBatch.status == "queued",
        )
        .values(status="canceled", error_code="IMPORT_CANCELED")
    )


def verify_batch(db, batch, now_us, root):
    plan = db.get(OpeningImportPlan, (batch.shop_id, batch.plan_id))
    approval = db.get(OpeningPlanApproval, (batch.shop_id, batch.plan_id))
    owner_id = db.get(Shop, batch.shop_id).owner_id
    if approval.actor_id != owner_id or not user_can_authenticate(db.get(User, owner_id), now_us):
        raise conflict("IMPORT_OWNER_INACTIVE", "মালিকের বর্তমান অনুমোদন যাচাই করা যায়নি।")
    frozen = plan.snapshot
    digest = post_fingerprint(PLAN_HASH_SCOPE, frozen)
    if not compare_digest(digest, approval.plan_hash) or not compare_digest(digest, plan.plan_hash):
        raise conflict("IMPORT_PLAN_STALE", "তথ্য বদলেছে। নতুন প্রিভিউ তৈরি করুন।")
    session = get_session(db, batch.shop_id, plan.session_id)
    if session.canceled_at_us is not None:
        raise conflict("IMPORT_CANCELED", "এই আমদানি সেশন বাতিল হয়েছে।")
    check_posting_date(plan, now_us)
    if session.version != frozen["session_version"]:
        raise conflict("VERSION_CONFLICT", "সেশনের তথ্য বদলেছে। আবার চেষ্টা করুন।")
    effect, evidence = next(
        (effect, evidence)
        for effect, evidence in zip(frozen["effects"], frozen["groups"], strict=True)
        if effect["customer_id"] == str(batch.customer_id)
    )
    group = OpeningEvidenceGroup(
        records=[
            {"record_id": row["record_id"], "expected_version": row["version"]} for row in evidence
        ],
    )
    if freeze_group(db, session, group) != evidence:
        raise conflict("IMPORT_PLAN_STALE", "প্রমাণ বদলেছে। নতুন প্রিভিউ তৈরি করুন।")
    has_history = db.scalar(
        select(LedgerEntry.id)
        .where(LedgerEntry.shop_id == batch.shop_id, LedgerEntry.customer_id == batch.customer_id)
        .limit(1)
    )
    if has_history is not None:
        raise conflict("CUSTOMER_HAS_LEDGER_HISTORY", "গ্রাহকের খাতায় আগে থেকেই লেনদেন আছে।")
    for file_id in sorted({row["file_id"] for row in evidence}):
        read_original(db, root, batch.shop_id, session.id, UUID(file_id))
    return plan, effect


def post_next_opening(factory, root, clock=utc_now_us):
    with writer(factory, clock) as (db, now_us):
        batch = db.scalar(
            select(OpeningImportBatch)
            .where(
                OpeningImportBatch.status == "queued", OpeningImportBatch.available_at_us <= now_us
            )
            .order_by(
                OpeningImportBatch.available_at_us,
                OpeningImportBatch.shop_id,
                OpeningImportBatch.plan_id,
                OpeningImportBatch.customer_id,
            )
            .limit(1)
        )
        if batch is None:
            return False
        try:
            plan, effect = verify_batch(db, batch, now_us, root)
            posted_at = clock()
            check_posting_date(plan, posted_at)
            entry = add_entry(
                db,
                batch.shop_id,
                posted_at,
                kind="opening",
                customer_id=batch.customer_id,
                amount=effect["amount_paisa"],
            )
        except LedgerError as exc:
            batch.error_code = exc.code
            if exc.code == "IMPORT_CANCELED":
                batch.status = "canceled"
            elif exc.status == 503 and not isinstance(exc, EvidenceIntegrityError):
                batch.available_at_us = now_us + RETRY_DELAY_US
            else:
                batch.status = "failed"
        else:
            batch.status = "posted"
            batch.entry_id = entry.id
            batch.error_code = None
        return True
