"""Reconcile frozen opening plans with posted ledger entries and their revisions."""

from collections import defaultdict
from uuid import UUID

from evidence_review import latest_review_join
from ledger import datetime_at, latest_revision
from schemas import OpeningPlanReconciliation, OpeningReconciliationRow
from sqlalchemy import func, select
from table import (
    EntryRevision,
    EvidenceReviewRevision,
    ExtractedEvidence,
    LedgerEntry,
    OpeningImportBatch,
    OpeningImportPlan,
)


def ledger_batch_query(*columns):
    return (
        select(*columns)
        .select_from(OpeningImportBatch)
        .outerjoin(
            LedgerEntry,
            (LedgerEntry.shop_id == OpeningImportBatch.shop_id)
            & (LedgerEntry.customer_id == OpeningImportBatch.customer_id)
            & (LedgerEntry.id == OpeningImportBatch.entry_id),
        )
        .outerjoin(EntryRevision, latest_revision())
    )


def evidence_review_counts(db, session):
    status = func.coalesce(EvidenceReviewRevision.status, "unreviewed")
    return dict(
        db.execute(
            select(status, func.count())
            .select_from(ExtractedEvidence)
            .outerjoin(EvidenceReviewRevision, latest_review_join())
            .where(
                ExtractedEvidence.shop_id == session.shop_id,
                ExtractedEvidence.session_id == session.id,
            )
            .group_by(status)
        ).all()
    )


def session_posted_totals(db, session):
    return db.execute(
        ledger_batch_query(
            func.count(LedgerEntry.id),
            func.coalesce(func.sum(LedgerEntry.amount_paisa), 0),
            func.coalesce(
                func.sum(func.coalesce(EntryRevision.amount_paisa, LedgerEntry.amount_paisa)), 0
            ),
        )
        .join(
            OpeningImportPlan,
            (OpeningImportPlan.shop_id == OpeningImportBatch.shop_id)
            & (OpeningImportPlan.id == OpeningImportBatch.plan_id),
        )
        .where(
            OpeningImportPlan.shop_id == session.shop_id, OpeningImportPlan.session_id == session.id
        )
    ).one()


def reconcile_plans(db, shop_id, plans):
    if not plans:
        return []
    batches_by_plan = defaultdict(dict)
    for batch, entry, revision in db.execute(
        ledger_batch_query(OpeningImportBatch, LedgerEntry, EntryRevision).where(
            OpeningImportBatch.shop_id == shop_id,
            OpeningImportBatch.plan_id.in_([plan.id for plan, _ in plans]),
        )
    ):
        batches_by_plan[batch.plan_id][batch.customer_id] = (batch, entry, revision)
    return [reconcile_plan(plan, approval, batches_by_plan[plan.id]) for plan, approval in plans]


def reconcile_plan(plan, approval, batches):
    frozen = plan.snapshot
    evidence = {row["record_id"]: row for group in frozen["groups"] for row in group}
    openings = []
    for effect in frozen["effects"]:
        customer_id = UUID(effect["customer_id"])
        batch, entry, revision = batches.get(customer_id, (None, None, None))
        original = entry.amount_paisa if entry else None
        openings.append(
            OpeningReconciliationRow(
                customer_id=customer_id,
                status=batch.status if batch else ("approved" if approval else "planned"),
                planned_amount_paisa=effect["amount_paisa"],
                entry_id=entry.id if entry else None,
                posted_amount_paisa=original,
                effective_amount_paisa=revision.amount_paisa if revision else original,
                error_code=batch.error_code if batch else None,
                evidence=[
                    {
                        "record_id": record_id,
                        "version": evidence[record_id]["version"],
                        "file_id": evidence[record_id]["file_id"],
                    }
                    for record_id in effect["record_ids"]
                ],
            )
        )
    planned = sum(row.planned_amount_paisa for row in openings)
    posted = sum(row.posted_amount_paisa or 0 for row in openings)
    return OpeningPlanReconciliation(
        plan_id=plan.id,
        hash=plan.plan_hash,
        cutover_business_date=frozen["cutover_business_date"],
        preview_status=frozen["status"],
        approved_at=datetime_at(approval.approved_at_us) if approval else None,
        planned_total_paisa=planned,
        approved_total_paisa=planned if approval else None,
        posted_total_paisa=posted,
        effective_total_paisa=sum(row.effective_amount_paisa or 0 for row in openings),
        approved_minus_posted_paisa=planned - posted if approval else None,
        openings=openings,
        exceptions=frozen["exceptions"],
    )
