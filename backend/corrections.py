"""Preview, validate and append ledger corrections within the ledger writer."""

from uuid import UUID

from ledger import (
    LedgerError,
    conflict,
    customer_history,
    datetime_at,
    entry_view,
    get_customer,
    latest_revision,
    not_found,
    original_allocations,
    project_customer,
)
from schemas import (
    AllocationChange,
    BalanceChange,
    CorrectionCommitRequest,
    CorrectionImpact,
    CorrectionPlanRequest,
    CorrectionPreview,
    CorrectionReceipt,
    EntryChange,
    EntryDetail,
    EntryReceipt,
    EntryRevisionRequest,
    EntryState,
    EntryView,
    PlanAction,
    RevisionView,
)
from shop import post_fingerprint
from sqlalchemy import select
from sqlalchemy.orm import Session
from table import (
    CorrectionGroup,
    CorrectionPlan,
    CustomerWriteoff,
    EntryRevision,
    LedgerEntry,
    SaleChange,
    SaleInvoice,
    Shop,
)


def current_entry(db: Session, shop_id: UUID, entry_id: UUID) -> tuple[LedgerEntry, EntryView]:
    row = db.execute(
        select(LedgerEntry, EntryRevision)
        .outerjoin(EntryRevision, latest_revision())
        .where(LedgerEntry.shop_id == shop_id, LedgerEntry.id == entry_id)
    ).one_or_none()
    if row is None:
        raise not_found()
    return row[0], entry_view(*row)


def entry_state(view: EntryView) -> EntryState:
    return EntryState(amount_paisa=view.amount_paisa, version=view.version, voided=view.voided)


def source_sale_id(db: Session, shop_id: UUID, entry_id: UUID) -> UUID | None:
    return db.scalar(
        select(SaleInvoice.id).where(
            SaleInvoice.shop_id == shop_id, SaleInvoice.due_entry_id == entry_id
        )
    ) or db.scalar(
        select(SaleChange.invoice_id).where(
            SaleChange.shop_id == shop_id, SaleChange.ledger_entry_id == entry_id
        )
    )


def refunded_obligations(db: Session, shop_id: UUID, customer_id: UUID) -> set[UUID]:
    invoices = select(SaleChange.invoice_id).where(
        SaleChange.shop_id == shop_id,
        SaleChange.customer_id == customer_id,
        SaleChange.tender_delta_paisa < 0,
    )
    return set(
        db.scalars(
            select(SaleInvoice.due_entry_id)
            .where(
                SaleInvoice.shop_id == shop_id,
                SaleInvoice.id.in_(invoices),
                SaleInvoice.due_entry_id.is_not(None),
            )
            .union(
                select(SaleChange.ledger_entry_id).where(
                    SaleChange.shop_id == shop_id,
                    SaleChange.invoice_id.in_(invoices),
                    SaleChange.revenue_delta_paisa > SaleChange.tender_delta_paisa,
                )
            )
        )
    )


def read_entry_detail(db: Session, shop_id: UUID, entry_id: UUID) -> EntryDetail:
    entry, current = current_entry(db, shop_id, entry_id)
    revisions = []
    before = entry_state(entry_view(entry))
    rows = db.execute(
        select(EntryRevision, CorrectionGroup)
        .join(
            CorrectionGroup,
            (CorrectionGroup.shop_id == EntryRevision.shop_id)
            & (CorrectionGroup.id == EntryRevision.group_id),
        )
        .where(EntryRevision.shop_id == shop_id, EntryRevision.entry_id == entry_id)
        .order_by(EntryRevision.version)
    )
    for revision, group in rows:
        after = entry_state(entry_view(entry, revision))
        revisions.append(
            RevisionView(
                group_id=group.id,
                actor_id=group.actor_id,
                reason=group.reason,
                posted_at=datetime_at(group.posted_at_us),
                before=before,
                after=after,
            )
        )
        before = after
    effective = []
    if entry.customer_id is not None:
        _, _, allocations = project_customer(customer_history(db, shop_id, entry.customer_id))
        effective = allocations.get(entry.id, [])
    sale_id = source_sale_id(db, shop_id, entry_id)
    writeoff = db.get(CustomerWriteoff, (shop_id, entry_id))
    return EntryDetail(
        entry=current,
        revisions=revisions,
        source="writeoff" if writeoff else ("sale" if sale_id else "manual"),
        source_id=entry_id if writeoff else sale_id,
        allocations=effective,
        original_allocations=original_allocations(db, entry),
    )


def after_state(entry: EntryView, action: PlanAction, expected_version: int) -> EntryState:
    if entry.version != expected_version:
        raise conflict("VERSION_CONFLICT", "তথ্য বদলেছে। আবার খুলে চেষ্টা করুন।")
    if entry.voided:
        raise conflict("ENTRY_VOIDED", "বাতিল লেনদেন পরিবর্তন করা যায় না।")
    if action.action == "void":
        if entry.kind == "opening":
            raise conflict("OPENING_VOID_FORBIDDEN", "শুরুর বকেয়া বাতিল করা যায় না।")
        return EntryState(amount_paisa=0, version=entry.version + 1, voided=True)
    if action.amount_paisa == 0 and entry.kind not in {"opening", "cash_sales"}:
        raise LedgerError(422, "INVALID_AMOUNT", "এই লেনদেনের পরিমাণ শূন্য হতে পারে না।")
    if action.amount_paisa == entry.amount_paisa:
        raise conflict("NO_CHANGE", "লেনদেনের পরিমাণে পরিবর্তন নেই।")
    return EntryState(amount_paisa=action.amount_paisa, version=entry.version + 1, voided=False)


def evaluate(
    db: Session, shop_id: UUID, request: CorrectionPlanRequest
) -> tuple[CorrectionImpact, str]:
    """Freeze the complete affected history, including payments made after preview."""
    changes = {}
    customers = set()
    for action in request.actions:
        _, current = current_entry(db, shop_id, action.entry_id)
        if source_sale_id(db, shop_id, action.entry_id) is not None:
            raise conflict("SOURCE_SALE_REQUIRED", "এই বকেয়া মূল বিক্রির মাধ্যমে সংশোধন করুন।")
        changes[current.id] = EntryChange(
            entry_id=current.id,
            before=entry_state(current),
            after=after_state(current, action, request.expected_versions[current.id]),
        )
        if current.customer_id is not None:
            customers.add(current.customer_id)
    balances = []
    allocation_changes = []
    history_versions = []
    for customer_id in sorted(customers):
        customer = get_customer(db, shop_id, customer_id)
        if customer.archived:
            raise conflict("CUSTOMER_ARCHIVED", "গ্রাহকটি আর্কাইভ করা আছে।")
        history = customer_history(db, shop_id, customer_id)
        history_versions.append(
            [
                str(customer_id),
                customer.version,
                [[str(entry.id), entry.version] for entry in history],
            ]
        )
        before_balance, _, before_allocations = project_customer(history)
        revised = [
            entry.model_copy(update=changes[entry.id].after.model_dump())
            if entry.id in changes
            else entry
            for entry in history
        ]
        after_balance, _, after_allocations = project_customer(revised)
        balances.append(
            BalanceChange(
                customer_id=customer_id,
                before_paisa=before_balance,
                after_paisa=after_balance,
            )
        )
        protected = refunded_obligations(db, shop_id, customer_id)
        for entry in history:
            before = before_allocations.get(entry.id, [])
            after = after_allocations.get(entry.id, [])
            if before != after:
                if entry.kind == "collection" and any(
                    allocation.obligation_id in protected for allocation in before + after
                ):
                    raise LedgerError(
                        409,
                        "REFUNDED_SALE_DEPENDENCY",
                        "এই আদায় ফেরত দেওয়া চালানের সঙ্গে যুক্ত আছে।",
                        [entry.id],
                    )
                allocation_changes.append(
                    AllocationChange(source_id=entry.id, before=before, after=after)
                )
    impact = CorrectionImpact(
        entries=list(changes.values()), allocations=allocation_changes, balances=balances
    )
    plan_hash = post_fingerprint(
        "/api/v1/correction-plans",
        {
            "shop_id": str(shop_id),
            "request": request.model_dump(mode="json"),
            "history_versions": history_versions,
            "impact": impact.model_dump(mode="json"),
        },
    )
    return impact, plan_hash


def append_group(
    db: Session,
    shop_id: UUID,
    now_us: int,
    reason: str,
    impact: CorrectionImpact,
    plan_id: UUID | None = None,
) -> CorrectionGroup:
    group = CorrectionGroup(
        shop_id=shop_id,
        plan_id=plan_id,
        actor_id=db.get(Shop, shop_id).owner_id,
        reason=reason,
        impact=impact.model_dump(mode="json"),
        posted_at_us=now_us,
    )
    db.add(group)
    db.flush()
    db.add_all(
        EntryRevision(
            shop_id=shop_id,
            entry_id=change.entry_id,
            group_id=group.id,
            version=change.after.version,
            amount_paisa=change.after.amount_paisa,
            voided=change.after.voided,
        )
        for change in impact.entries
    )
    db.flush()
    return group


def revise_entry(
    db: Session, shop_id: UUID, entry_id: UUID, now_us: int, body: EntryRevisionRequest
) -> EntryReceipt:
    plan_request = CorrectionPlanRequest(
        affected_ids=[entry_id],
        actions=[PlanAction(entry_id=entry_id, action=body.action, amount_paisa=body.amount_paisa)],
        expected_versions={entry_id: body.expected_version},
        reason=body.reason,
    )
    impact, _ = evaluate(db, shop_id, plan_request)
    dependent_ids = [item.source_id for item in impact.allocations if item.source_id != entry_id]
    if dependent_ids:
        raise LedgerError(
            409,
            "CORRECTION_PLAN_REQUIRED",
            "পরবর্তী লেনদেন পরিবর্তনের পরিকল্পনা প্রয়োজন।",
            dependent_ids,
        )
    append_group(db, shop_id, now_us, body.reason, impact)
    _, current = current_entry(db, shop_id, entry_id)
    allocations = next(
        (item.after for item in impact.allocations if item.source_id == entry_id), None
    )
    if allocations is None and current.customer_id is not None:
        _, _, effective = project_customer(customer_history(db, shop_id, current.customer_id))
        allocations = effective.get(entry_id, [])
    return EntryReceipt(
        entry=current,
        balance_paisa=impact.balances[0].after_paisa if impact.balances else None,
        allocations=allocations or [],
        as_of=datetime_at(now_us),
    )


def preview_correction(
    db: Session, shop_id: UUID, now_us: int, body: CorrectionPlanRequest
) -> CorrectionPreview:
    impact, plan_hash = evaluate(db, shop_id, body)
    plan = CorrectionPlan(
        shop_id=shop_id,
        plan_hash=plan_hash,
        request_body=body.model_dump(mode="json"),
        impact=impact.model_dump(mode="json"),
        created_at_us=now_us,
    )
    db.add(plan)
    db.flush()
    return CorrectionPreview(plan_id=plan.id, hash=plan_hash, impact=impact)


def commit_correction(
    db: Session, shop_id: UUID, plan_id: UUID, now_us: int, body: CorrectionCommitRequest
) -> CorrectionReceipt:
    plan = db.get(CorrectionPlan, (shop_id, plan_id))
    if plan is None:
        raise not_found()
    if (
        db.scalar(
            select(CorrectionGroup.id).where(
                CorrectionGroup.shop_id == shop_id, CorrectionGroup.plan_id == plan_id
            )
        )
        is not None
    ):
        raise conflict("PLAN_COMMITTED", "এই পরিকল্পনা ইতিমধ্যে কার্যকর হয়েছে।")
    request = CorrectionPlanRequest.model_validate(plan.request_body)
    if body.expected_hash != plan.plan_hash or body.expected_versions != request.expected_versions:
        raise conflict("PLAN_MISMATCH", "অনুমোদনের তথ্য পরিকল্পনার সঙ্গে মিলছে না।")
    try:
        impact, current_hash = evaluate(db, shop_id, request)
    except LedgerError as exc:
        raise conflict("PLAN_STALE", "হিসাব বদলেছে। আবার পরিকল্পনা তৈরি করুন।") from exc
    if current_hash != plan.plan_hash:
        raise conflict("PLAN_STALE", "হিসাব বদলেছে। আবার পরিকল্পনা তৈরি করুন।")
    group = append_group(db, shop_id, now_us, request.reason, impact, plan.id)
    return CorrectionReceipt(
        group_id=group.id, plan_id=plan.id, impact=impact, as_of=datetime_at(now_us)
    )
