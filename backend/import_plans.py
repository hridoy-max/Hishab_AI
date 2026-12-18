"""Build and revalidate immutable, opening-only customer ledger previews."""

from collections import Counter
from hmac import compare_digest
from uuid import UUID, uuid4

from evidence import get_session, read_original
from evidence_review import validate_candidate, writable_review
from ledger import conflict, datetime_at, not_found
from schemas import (
    OpeningImportEffect,
    OpeningImportException,
    OpeningImportPlanView,
    OpeningImportPreview,
    OpeningPlanApprovalView,
)
from shop import post_fingerprint
from sqlalchemy import select
from table import (
    ExtractionJob,
    ExtractionTask,
    LedgerEntry,
    OpeningImportPlan,
    OpeningPlanApproval,
    Shop,
    SourceFile,
)

PLAN_HASH_SCOPE = "/api/v1/migration/opening-plan/v1"


def freeze_group(db, session, group):
    evidence = []
    for choice in group.records:
        record, review = writable_review(db, session, choice.record_id, choice.expected_version)
        if review.status != "eligible" or review.candidate is None:
            raise conflict("RECORD_NOT_ELIGIBLE", "রেকর্ডটি আমদানির জন্য নির্বাচিত নয়।")
        validate_candidate(db, session, review.candidate)
        task = db.get(ExtractionTask, (session.shop_id, record.task_id))
        source = db.get(SourceFile, (session.shop_id, task.file_id))
        job = db.get(ExtractionJob, (session.shop_id, task.job_id))
        evidence.append(
            {
                **review.model_dump(mode="json"),
                "file_id": str(source.id),
                "sha256": source.sha256,
                "locator": record.locator,
                "parser_version": job.parser_version,
                "task_status": task.status,
            }
        )
    return evidence


def opening_exceptions(evidence, source_end, occurrences, customers_with_history):
    candidate = evidence[0]["candidate"]
    customer = candidate["customer_id"]
    conditions = (
        ("REPLAY_REQUIRED", any(row["candidate"]["kind"] != "opening" for row in evidence)),
        (
            "OPENING_DATE_MISMATCH",
            any(row["candidate"]["business_date"] != source_end for row in evidence),
        ),
        ("EVIDENCE_DISAGREES", any(row["candidate"] != candidate for row in evidence[1:])),
        ("INCOMPLETE_EXTRACTION", any(row["task_status"] != "succeeded" for row in evidence)),
        ("DUPLICATE_CUSTOMER_OPENING", occurrences[customer] > 1),
        ("CUSTOMER_HAS_LEDGER_HISTORY", customer in customers_with_history),
    )
    record_ids = [row["record_id"] for row in evidence]
    return [
        OpeningImportException(code=code, record_ids=record_ids)
        for code, applies in conditions
        if applies
    ]


def opening_snapshot(db, session, body):
    if session.canceled_at_us is not None:
        raise conflict("IMPORT_CANCELED", "এই আমদানি সেশন বাতিল হয়েছে।")
    if session.version != body.expected_session_version:
        raise conflict("VERSION_CONFLICT", "সেশনের তথ্য বদলেছে। আবার চেষ্টা করুন।")
    if body.cutover_business_date <= session.source_end:
        raise conflict("INVALID_IMPORT_CUTOVER", "শুরুর তারিখ উৎসের শেষ দিনের পরে হতে হবে।")

    groups = [freeze_group(db, session, group) for group in body.decisions]
    occurrences = Counter(
        customer
        for group in groups
        for customer in {row["candidate"]["customer_id"] for row in group}
    )
    customers_with_history = {
        str(customer_id)
        for customer_id in db.scalars(
            select(LedgerEntry.customer_id)
            .where(
                LedgerEntry.shop_id == session.shop_id,
                LedgerEntry.customer_id.in_([UUID(customer_id) for customer_id in occurrences]),
            )
            .distinct()
        )
    }

    effects = []
    exceptions = []
    for group in groups:
        issues = opening_exceptions(
            group, session.source_end.isoformat(), occurrences, customers_with_history
        )
        exceptions.extend(issues)
        if not issues:
            candidate = group[0]["candidate"]
            effects.append(
                OpeningImportEffect(
                    customer_id=candidate["customer_id"],
                    customer_version=candidate["mapping_version"],
                    business_date=body.cutover_business_date,
                    amount_paisa=candidate["amount_paisa"],
                    record_ids=[row["record_id"] for row in group],
                )
            )

    return {
        "schema_version": 1,
        "shop_id": str(session.shop_id),
        "session_id": str(session.id),
        "session_version": session.version,
        "source_start": session.source_start.isoformat(),
        "source_end": session.source_end.isoformat(),
        "source_coverage_confirmed": body.source_coverage_confirmed,
        "cutover_mode": body.cutover_mode,
        "cutover_business_date": body.cutover_business_date.isoformat(),
        "status": "blocked" if exceptions else "ready",
        "total_opening_paisa": sum(effect.amount_paisa for effect in effects),
        "groups": groups,
        "effects": [effect.model_dump(mode="json") for effect in effects],
        "exceptions": [exception.model_dump(mode="json") for exception in exceptions],
    }


def create_opening_plan(db, session, body, now_us):
    snapshot = opening_snapshot(db, session, body)
    plan_id = uuid4()
    plan_hash = post_fingerprint(PLAN_HASH_SCOPE, snapshot)
    db.add(
        OpeningImportPlan(
            id=plan_id,
            shop_id=session.shop_id,
            session_id=session.id,
            plan_hash=plan_hash,
            snapshot=snapshot,
            created_at_us=now_us,
        )
    )
    return OpeningImportPlanView(
        plan_id=plan_id,
        hash=plan_hash,
        cutover_business_date=body.cutover_business_date,
        status=snapshot["status"],
        total_opening_paisa=snapshot["total_opening_paisa"],
        effects=snapshot["effects"],
        exceptions=snapshot["exceptions"],
    )


def approve_opening_plan(db, shop_id, plan_id, body, now_us, evidence_root):
    plan = db.get(OpeningImportPlan, (shop_id, plan_id))
    if plan is None:
        raise not_found()
    if not compare_digest(plan.plan_hash, body.expected_hash):
        raise conflict("PLAN_HASH_MISMATCH", "প্রিভিউটি বদলেছে। আবার যাচাই করুন।")
    revalidate_opening_plan(db, plan, evidence_root)

    approval = db.get(OpeningPlanApproval, (shop_id, plan_id))
    if approval is None:
        approval = OpeningPlanApproval(
            shop_id=shop_id,
            plan_id=plan_id,
            actor_id=db.get(Shop, shop_id).owner_id,
            plan_hash=plan.plan_hash,
            approved_at_us=now_us,
        )
        db.add(approval)
    return OpeningPlanApprovalView(
        plan_id=plan_id, hash=approval.plan_hash, approved_at=datetime_at(approval.approved_at_us)
    )


def revalidate_opening_plan(db, plan, evidence_root):
    frozen = plan.snapshot
    if frozen["status"] != "ready":
        raise conflict("IMPORT_PLAN_BLOCKED", "আগে আমদানি প্রিভিউর সমস্যাগুলো ঠিক করুন।")
    session = get_session(db, plan.shop_id, plan.session_id)
    preview_request = OpeningImportPreview(
        expected_session_version=frozen["session_version"],
        cutover_mode=frozen["cutover_mode"],
        cutover_business_date=frozen["cutover_business_date"],
        source_coverage_confirmed=frozen["source_coverage_confirmed"],
        decisions=[
            {
                "records": [
                    {"record_id": row["record_id"], "expected_version": row["version"]}
                    for row in group
                ]
            }
            for group in frozen["groups"]
        ],
    )
    current = opening_snapshot(db, session, preview_request)
    if not compare_digest(post_fingerprint(PLAN_HASH_SCOPE, current), plan.plan_hash):
        raise conflict("IMPORT_PLAN_STALE", "তথ্য বদলেছে। নতুন প্রিভিউ তৈরি করুন।")
    for file_id in sorted({row["file_id"] for group in current["groups"] for row in group}):
        read_original(db, evidence_root, plan.shop_id, session.id, UUID(file_id))
