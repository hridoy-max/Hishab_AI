"""Tenant-scoped customer, obligation and posting transactions."""

from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from auth.auth import Identity
from pydantic import BaseModel
from schemas import (
    MAX_BALANCE_PAISA,
    AllocationView,
    CustomerAdjustment,
    CustomerCreate,
    CustomerSummary,
    CustomerUpdate,
    CustomerWriteoffReceipt,
    CustomerWriteoffRequest,
    EntryCreate,
    EntryReceipt,
    EntryView,
)
from shop import owner_shop, post_fingerprint
from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session, aliased
from table import (
    Customer,
    CustomerAllocation,
    CustomerIdentityRevision,
    CustomerWriteoff,
    EntryRevision,
    LedgerEntry,
    LedgerWriteReceipt,
    SaleChange,
    SalesModeActivation,
    Shop,
)

DHAKA = ZoneInfo("Asia/Dhaka")
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
OBLIGATION_KINDS = ("opening", "credit_sale", "debit_adjustment")


class LedgerError(Exception):
    def __init__(
        self, status: int, code: str, message_bn: str, entry_ids: list[UUID] | None = None
    ):
        self.status = status
        self.code = code
        self.message_bn = message_bn
        self.entry_ids = entry_ids


def conflict(code: str, message: str) -> LedgerError:
    return LedgerError(409, code, message)


def not_found() -> LedgerError:
    return LedgerError(404, "NOT_FOUND", "তথ্যটি পাওয়া যায়নি।")


@contextmanager
def ledger_scope(
    db: Session, authenticate: Callable[[int], Identity], clock: Callable[[], int], *, write: bool
) -> Iterator[tuple[UUID, int]]:
    db.rollback()
    try:
        db.execute(text("BEGIN IMMEDIATE" if write else "BEGIN"))
        now_us = clock()
        owner = authenticate(now_us)
        shop = owner_shop(db, owner.user_id)
        if shop is None:
            raise LedgerError(403, "SHOP_REQUIRED", "আগে একটি দোকান তৈরি করুন।")
        yield shop.id, now_us
        db.commit()
    except Exception:
        db.rollback()
        raise


def datetime_at(now_us: int) -> datetime:
    return EPOCH + timedelta(microseconds=now_us)


def business_date_at(now_us: int) -> date:
    return datetime_at(now_us).astimezone(DHAKA).date()


def uses_itemized_sales(db: Session, shop_id: UUID, day: date) -> bool:
    activation = db.get(SalesModeActivation, shop_id)
    return activation is not None and day >= activation.effective_business_date


def check_business_date(expected: date, now_us: int) -> None:
    if expected != business_date_at(now_us):
        raise conflict("BUSINESS_DATE_CHANGED", "দোকানের হিসাবের তারিখ বদলেছে।")


def next_posting_time(now_us: int, last: tuple[int, int] | None) -> int:
    if last is None:
        return now_us
    last_occurred, last_posted = last
    occurred_us = max(now_us, last_occurred + 1)
    if last_posted > now_us or business_date_at(occurred_us) != business_date_at(now_us):
        raise conflict("POSTING_TIME_CONFLICT", "হিসাবের সময়ের ক্রম যাচাই করা যায়নি।")
    return occurred_us


def get_customer(db: Session, shop_id: UUID, customer_id: UUID) -> Customer:
    customer = db.get(Customer, (shop_id, customer_id))
    if customer is None:
        raise not_found()
    return customer


def latest_revision():
    candidate = aliased(EntryRevision)
    return and_(
        EntryRevision.shop_id == LedgerEntry.shop_id,
        EntryRevision.entry_id == LedgerEntry.id,
        EntryRevision.version
        == select(func.max(candidate.version))
        .where(candidate.shop_id == LedgerEntry.shop_id, candidate.entry_id == LedgerEntry.id)
        .correlate(LedgerEntry)
        .scalar_subquery(),
    )


def customer_history(db: Session, shop_id: UUID, customer_id: UUID) -> list[EntryView]:
    targeted = {}
    for allocation in db.scalars(
        select(CustomerAllocation)
        .join(
            SaleChange,
            (SaleChange.shop_id == CustomerAllocation.shop_id)
            & (SaleChange.ledger_entry_id == CustomerAllocation.source_id),
        )
        .join(
            LedgerEntry,
            (LedgerEntry.shop_id == CustomerAllocation.shop_id)
            & (LedgerEntry.id == CustomerAllocation.obligation_id),
        )
        .where(
            CustomerAllocation.shop_id == shop_id,
            CustomerAllocation.customer_id == customer_id,
            SaleChange.revenue_delta_paisa < SaleChange.tender_delta_paisa,
        )
        .order_by(LedgerEntry.occurred_at_us)
    ):
        targeted.setdefault(allocation.source_id, []).append(
            AllocationView(
                obligation_id=allocation.obligation_id,
                amount_paisa=allocation.amount_paisa,
            )
        )
    rows = db.execute(
        select(LedgerEntry, EntryRevision)
        .outerjoin(EntryRevision, latest_revision())
        .where(LedgerEntry.shop_id == shop_id, LedgerEntry.customer_id == customer_id)
        .order_by(LedgerEntry.occurred_at_us)
    )
    return [
        entry_view(entry, revision).model_copy(update={"targeted_allocations": targeted[entry.id]})
        if entry.id in targeted
        else entry_view(entry, revision)
        for entry, revision in rows
    ]


def allocate_fifo(obligations: deque[tuple[UUID, int]], amount: int) -> list[AllocationView]:
    allocations = []
    while amount:
        obligation, remaining = obligations.popleft()
        applied = min(amount, remaining)
        allocations.append(AllocationView(obligation_id=obligation, amount_paisa=applied))
        if remaining > applied:
            obligations.appendleft((obligation, remaining - applied))
        amount -= applied
    return allocations


def allocate_targeted(
    obligations: deque[tuple[UUID, int]], entry: EntryView
) -> list[AllocationView]:
    targets = {item.obligation_id: item.amount_paisa for item in entry.targeted_allocations}
    updated = deque()
    for obligation_id, balance in obligations:
        applied = targets.pop(obligation_id, 0)
        if applied > balance:
            break
        if balance > applied:
            updated.append((obligation_id, balance - applied))
    else:
        if (
            not targets
            and sum(item.amount_paisa for item in entry.targeted_allocations) == entry.amount_paisa
        ):
            obligations.clear()
            obligations.extend(updated)
            return entry.targeted_allocations
    raise LedgerError(
        409, "HISTORICAL_BALANCE_CONFLICT", "এই চালানের সমন্বয়ের জন্য পর্যাপ্ত বকেয়া নেই।", [entry.id]
    )


def project_customer(entries: list[EntryView]):
    obligations = deque()
    allocations = {}
    balance = 0
    for entry in entries:
        if entry.voided or not entry.amount_paisa:
            continue
        amount = entry.amount_paisa
        if entry.kind in OBLIGATION_KINDS:
            balance += amount
            if balance > MAX_BALANCE_PAISA:
                raise LedgerError(
                    409, "BALANCE_LIMIT", "গ্রাহকের বকেয়া অনুমোদিত সীমা ছাড়িয়েছে।", [entry.id]
                )
            obligations.append((entry.id, amount))
        else:
            if amount > balance:
                raise LedgerError(
                    409,
                    "HISTORICAL_BALANCE_CONFLICT",
                    "আগের একটি লেনদেনে পর্যাপ্ত বকেয়া নেই।",
                    [entry.id],
                )
            allocations[entry.id] = (
                allocate_targeted(obligations, entry)
                if entry.targeted_allocations is not None
                else allocate_fifo(obligations, amount)
            )
            balance -= amount
    return balance, obligations, allocations


def customer_balance(db: Session, customer: Customer) -> int:
    balance, _, _ = project_customer(customer_history(db, customer.shop_id, customer.id))
    return balance


def customer_summary(db: Session, customer: Customer) -> CustomerSummary:
    return CustomerSummary(
        id=customer.id,
        name=customer.name,
        label=customer.label,
        phone_last4=customer.phone[-4:] if customer.phone else None,
        version=customer.version,
        archived=customer.archived,
        balance_paisa=customer_balance(db, customer),
    )


def entry_view(entry: LedgerEntry, revision: EntryRevision | None = None) -> EntryView:
    return EntryView(
        id=entry.id,
        customer_id=entry.customer_id,
        kind=entry.kind,
        original_amount_paisa=entry.amount_paisa,
        amount_paisa=revision.amount_paisa if revision else entry.amount_paisa,
        category=entry.category,
        note=entry.note,
        business_date=entry.business_date,
        occurred_at=datetime_at(entry.occurred_at_us),
        posted_at=datetime_at(entry.posted_at_us),
        version=revision.version if revision else 1,
        voided=revision.voided if revision else False,
    )


def original_allocations(db: Session, entry: LedgerEntry) -> list[AllocationView]:
    rows = db.execute(
        select(CustomerAllocation.obligation_id, CustomerAllocation.amount_paisa)
        .join(
            LedgerEntry,
            (LedgerEntry.shop_id == CustomerAllocation.shop_id)
            & (LedgerEntry.id == CustomerAllocation.obligation_id),
        )
        .where(
            CustomerAllocation.shop_id == entry.shop_id, CustomerAllocation.source_id == entry.id
        )
        .order_by(LedgerEntry.occurred_at_us)
    )
    return [
        AllocationView(obligation_id=entry_id, amount_paisa=amount) for entry_id, amount in rows
    ]


def receipted_post(
    db: Session,
    shop_id: UUID,
    key: UUID,
    path: str,
    body: BaseModel,
    post: Callable[[], BaseModel],
    *,
    status_code: int = 201,
) -> tuple[LedgerWriteReceipt, bool]:
    fingerprint = post_fingerprint(path, body.model_dump(mode="json"))
    receipt = db.get(LedgerWriteReceipt, (shop_id, key))
    if receipt is not None:
        if receipt.fingerprint != fingerprint:
            raise conflict("KEY_REUSED", "এই অনুরোধের চাবি আগে ব্যবহার করা হয়েছে।")
        return receipt, True
    receipt = LedgerWriteReceipt(
        shop_id=shop_id,
        key=key,
        fingerprint=fingerprint,
        status_code=status_code,
        response_body=post().model_dump(mode="json"),
    )
    db.add(receipt)
    return receipt, False


def add_entry(
    db: Session,
    shop_id: UUID,
    now_us: int,
    *,
    kind: str,
    amount: int,
    customer_id: UUID | None = None,
    category: str | None = None,
    note: str | None = None,
) -> LedgerEntry:
    last = db.execute(
        select(LedgerEntry.occurred_at_us, LedgerEntry.posted_at_us)
        .where(LedgerEntry.shop_id == shop_id)
        .order_by(LedgerEntry.occurred_at_us.desc())
        .limit(1)
    ).one_or_none()
    entry = LedgerEntry(
        shop_id=shop_id,
        customer_id=customer_id,
        kind=kind,
        amount_paisa=amount,
        category=category,
        note=note,
        business_date=business_date_at(now_us),
        occurred_at_us=next_posting_time(now_us, last),
        posted_at_us=now_us,
    )
    db.add(entry)
    db.flush()
    return entry


def create_customer(
    db: Session, shop_id: UUID, now_us: int, body: CustomerCreate
) -> CustomerSummary:
    if body.expected_business_date is not None:
        check_business_date(body.expected_business_date, now_us)
    customer = Customer(
        shop_id=shop_id,
        name=body.name,
        search_name=body.name.casefold(),
        label=body.label,
        phone=body.phone,
    )
    db.add(customer)
    db.flush()
    if body.opening_due_paisa:
        add_entry(
            db,
            shop_id,
            now_us,
            kind="opening",
            amount=body.opening_due_paisa,
            customer_id=customer.id,
        )
    return customer_summary(db, customer)


def patch_customer(
    db: Session, shop_id: UUID, customer_id: UUID, now_us: int, body: CustomerUpdate
) -> CustomerSummary:
    customer = get_customer(db, shop_id, customer_id)
    if customer.version != body.expected_version:
        raise conflict("VERSION_CONFLICT", "তথ্য বদলেছে। আবার খুলে চেষ্টা করুন।")
    changes = body.model_dump(exclude_unset=True, exclude={"expected_version"})
    before = {field: getattr(customer, field) for field in changes}
    if changes == before:
        return customer_summary(db, customer)
    if changes.get("archived") and customer_balance(db, customer):
        raise conflict("CUSTOMER_HAS_DUE", "বকেয়া থাকলে গ্রাহককে আর্কাইভ করা যায় না।")
    for field, value in changes.items():
        setattr(customer, field, value)
    customer.search_name = customer.name.casefold()
    customer.version += 1
    db.add(
        CustomerIdentityRevision(
            shop_id=shop_id,
            customer_id=customer_id,
            version=customer.version,
            before=before,
            after=changes,
            posted_at_us=now_us,
        )
    )
    return customer_summary(db, customer)


def post_entry(db: Session, shop_id: UUID, now_us: int, body: EntryCreate) -> EntryReceipt:
    check_business_date(body.expected_business_date, now_us)
    if body.kind in {"cash_sales", "credit_sale"} and uses_itemized_sales(
        db, shop_id, body.expected_business_date
    ):
        raise conflict("ITEMIZED_SALES_REQUIRED", "এই তারিখে পণ্যভিত্তিক বিক্রি লিখুন।")
    customer_id = getattr(body, "customer_id", None)
    amount = body.amount_paisa
    balance = None
    allocations = []
    if customer_id is not None:
        customer = get_customer(db, shop_id, customer_id)
        if customer.archived:
            raise conflict("CUSTOMER_ARCHIVED", "গ্রাহকটি আর্কাইভ করা আছে।")
        balance, obligations, _ = project_customer(customer_history(db, shop_id, customer_id))
        if body.kind in OBLIGATION_KINDS:
            balance += amount
            if balance > MAX_BALANCE_PAISA:
                raise conflict("BALANCE_LIMIT", "গ্রাহকের বকেয়া অনুমোদিত সীমা ছাড়িয়েছে।")
        else:
            if amount > balance:
                raise conflict("AMOUNT_EXCEEDS_DUE", "পরিমাণটি গ্রাহকের বকেয়ার চেয়ে বেশি।")
            balance -= amount
            allocations = allocate_fifo(obligations, amount)
    if (
        body.kind == "cash_sales"
        and db.scalar(
            select(LedgerEntry.id)
            .outerjoin(EntryRevision, latest_revision())
            .where(
                LedgerEntry.shop_id == shop_id,
                LedgerEntry.kind == "cash_sales",
                LedgerEntry.business_date == body.expected_business_date,
                func.coalesce(EntryRevision.voided, False).is_(False),
            )
        )
        is not None
    ):
        raise conflict("CASH_TOTAL_EXISTS", "এই দিনের নগদ বিক্রি আগে লেখা হয়েছে।")
    entry = add_entry(
        db,
        shop_id,
        now_us,
        kind=body.kind,
        amount=amount,
        customer_id=customer_id,
        category=getattr(body, "category", None),
        note=body.note,
    )
    db.add_all(
        CustomerAllocation(
            shop_id=shop_id,
            customer_id=customer_id,
            source_id=entry.id,
            obligation_id=allocation.obligation_id,
            amount_paisa=allocation.amount_paisa,
        )
        for allocation in allocations
    )
    return EntryReceipt(
        entry=entry_view(entry),
        balance_paisa=balance,
        allocations=allocations,
        as_of=datetime_at(now_us),
    )


def post_writeoff(
    db: Session, shop_id: UUID, customer_id: UUID, now_us: int, body: CustomerWriteoffRequest
) -> CustomerWriteoffReceipt:
    customer = get_customer(db, shop_id, customer_id)
    if customer.version != body.expected_version:
        raise conflict("VERSION_CONFLICT", "গ্রাহকের তথ্য বদলেছে। আবার যাচাই করুন।")
    receipt = post_entry(
        db,
        shop_id,
        now_us,
        CustomerAdjustment(
            kind="credit_adjustment",
            customer_id=customer_id,
            amount_paisa=body.amount_paisa,
            expected_business_date=body.expected_business_date,
            note=body.reason,
        ),
    )
    db.add(
        CustomerWriteoff(
            shop_id=shop_id,
            customer_id=customer_id,
            entry_id=receipt.entry.id,
            actor_id=db.get(Shop, shop_id).owner_id,
            customer_version=customer.version,
        )
    )
    return CustomerWriteoffReceipt(**receipt.model_dump(), group_id=receipt.entry.id)
