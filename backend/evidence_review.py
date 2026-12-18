"""Owner review of extracted customer ledger candidates."""

from uuid import UUID

from ledger import conflict, get_customer, not_found
from schemas import LedgerImportCandidate, RecordReviewView
from sqlalchemy import func, select
from sqlalchemy.orm import aliased
from table import EvidenceReviewRevision, ExtractedEvidence, Shop


def review_key(record):
    return (
        (EvidenceReviewRevision.shop_id == record.shop_id)
        & (EvidenceReviewRevision.task_id == record.task_id)
        & (EvidenceReviewRevision.ordinal == record.ordinal)
    )


def latest_review_join():
    previous = aliased(EvidenceReviewRevision)
    version = (
        select(func.max(previous.version))
        .where(
            previous.shop_id == ExtractedEvidence.shop_id,
            previous.task_id == ExtractedEvidence.task_id,
            previous.ordinal == ExtractedEvidence.ordinal,
        )
        .correlate(ExtractedEvidence)
        .scalar_subquery()
    )
    return review_key(ExtractedEvidence) & (EvidenceReviewRevision.version == version)


def review_view(record, revision):
    view = RecordReviewView(record_id=f"{record.task_id.hex}:{record.ordinal}")
    if revision is None:
        return view
    return RecordReviewView(
        record_id=view.record_id,
        version=revision.version,
        status=revision.status,
        candidate=revision.candidate,
    )


def writable_review(db, session, record_id, expected_version):
    if session.canceled_at_us is not None:
        raise conflict("IMPORT_CANCELED", "এই আমদানি সেশন বাতিল হয়েছে।")
    task, ordinal = record_id.split(":")
    record = db.get(ExtractedEvidence, (session.shop_id, UUID(task), int(ordinal)))
    if record is None or record.session_id != session.id:
        raise not_found()
    revision = db.scalar(
        select(EvidenceReviewRevision)
        .where(review_key(record))
        .order_by(EvidenceReviewRevision.version.desc())
        .limit(1)
    )
    current = review_view(record, revision)
    if current.version != expected_version:
        raise conflict("VERSION_CONFLICT", "রেকর্ডটি বদলেছে। আবার চেষ্টা করুন।")
    return record, current


def validate_candidate(db, session, candidate: LedgerImportCandidate):
    if not session.source_start <= candidate.business_date <= session.source_end:
        raise conflict("OUTSIDE_SOURCE_PERIOD", "তারিখটি উৎসের সময়সীমার বাইরে।")
    customer = get_customer(db, session.shop_id, candidate.customer_id)
    if customer.archived or customer.version != candidate.mapping_version:
        raise conflict("STALE_CUSTOMER_MAPPING", "গ্রাহকের বর্তমান তথ্য যাচাই করুন।")


def append_review(db, record, current, candidate, status, reason, now_us):
    revision = EvidenceReviewRevision(
        shop_id=record.shop_id,
        task_id=record.task_id,
        ordinal=record.ordinal,
        version=current.version + 1,
        actor_id=db.get(Shop, record.shop_id).owner_id,
        candidate=candidate.model_dump(mode="json") if candidate is not None else None,
        status=status,
        reason=reason,
        created_at_us=now_us,
    )
    db.add(revision)
    return review_view(record, revision)


def correct_record(db, session, record_id, body, now_us):
    record, current = writable_review(db, session, record_id, body.expected_version)
    validate_candidate(db, session, body.corrected_fields)
    return append_review(
        db, record, current, body.corrected_fields, "unreviewed", body.reason, now_us
    )


def decide_records(db, session, body, now_us):
    results = []
    for choice in body.records:
        record, current = writable_review(db, session, choice.record_id, choice.expected_version)
        if body.decision == "eligible":
            if current.candidate is None:
                raise conflict("CANDIDATE_REQUIRED", "আগে প্রার্থীর তথ্য যাচাই করে সংরক্ষণ করুন।")
            validate_candidate(db, session, current.candidate)
        results.append(
            append_review(
                db,
                record,
                current,
                current.candidate,
                "eligible" if body.decision == "eligible" else "archived",
                body.reason,
                now_us,
            )
        )
    return results
