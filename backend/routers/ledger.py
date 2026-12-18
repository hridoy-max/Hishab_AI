"""Authenticated customer ledger and manual posting routes."""

import hashlib
import hmac
import json
import secrets
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from auth.auth import bearer, current_identity, utc_now_us
from corrections import commit_correction, preview_correction, read_entry_detail, revise_entry
from fastapi import APIRouter, Body, Depends, Header, Query, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from ledger import (
    LedgerError,
    create_customer,
    customer_summary,
    datetime_at,
    entry_view,
    get_customer,
    latest_revision,
    ledger_scope,
    patch_customer,
    post_entry,
    post_writeoff,
    receipted_post,
)
from schemas import (
    BusinessDate,
    CorrectionCommitRequest,
    CorrectionPlanRequest,
    CorrectionPreview,
    CorrectionReceipt,
    CustomerCreate,
    CustomerDetail,
    CustomerLedger,
    CustomerSummary,
    CustomerUpdate,
    CustomerWriteoffReceipt,
    CustomerWriteoffRequest,
    EntryCreate,
    EntryDetail,
    EntryKind,
    EntryReceipt,
    EntryRevisionRequest,
    EntryView,
    ErrorEnvelope,
    Page,
    normalize_name,
)
from sqlalchemy import select
from sqlalchemy.orm import Session
from table import Customer, EntryRevision, LedgerEntry

from routers.identity import DatabaseSession

router = APIRouter(
    prefix="/api/v1",
    tags=["customer ledger"],
    dependencies=[Depends(current_identity)],
    responses={
        code: {"model": ErrorEnvelope}
        for code in (400, 401, 403, 404, 409, 413, 415, 422, 500, 503)
    },
)
REPLAY_HEADER = {
    201: {"headers": {"Idempotent-Replay": {"schema": {"type": "string", "enum": ["true"]}}}}
}
IdempotencyKey = Annotated[UUID, Header(alias="Idempotency-Key")]
Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[str | None, Query(max_length=128)]
CURSOR_SECRET = secrets.token_bytes(32)


def live_clock() -> Callable[[], int]:
    return utc_now_us


class LedgerRequest:
    def __init__(
        self,
        request: Request,
        db: DatabaseSession,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        clock: Annotated[Callable[[], int], Depends(live_clock)],
    ):
        self.request = request
        self.db = db
        self.credentials = credentials
        self.clock = clock

    def authenticate(self, now_us: int):
        return current_identity(self.request, self.credentials, self.db, now_us)

    @contextmanager
    def scope(self, *, write: bool = False) -> Iterator[tuple[Session, UUID, int]]:
        with ledger_scope(self.db, self.authenticate, self.clock, write=write) as (shop_id, now_us):
            yield self.db, shop_id, now_us


LedgerRequestDep = Annotated[LedgerRequest, Depends(LedgerRequest)]


def signed_cursor(position: str, scope: tuple) -> str:
    payload = json.dumps([position, *scope], default=str, separators=(",", ":")).encode()
    return f"{position}.{hmac.digest(CURSOR_SECRET, payload, hashlib.sha256).hex()}"


def cursor_position(cursor: str, scope: tuple) -> str:
    position = cursor.partition(".")[0]
    if not hmac.compare_digest(cursor.encode(), signed_cursor(position, scope).encode()):
        raise LedgerError(400, "INVALID_CURSOR", "তালিকার অবস্থানটি সঠিক নয়।")
    return position


def write_response(receipt, replay: bool) -> JSONResponse:
    return JSONResponse(
        content=receipt.response_body,
        status_code=receipt.status_code,
        headers={"Idempotent-Replay": "true"} if replay else None,
    )


@router.post("/customers", response_model=CustomerSummary, status_code=201, responses=REPLAY_HEADER)
def add_customer(body: CustomerCreate, key: IdempotencyKey, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            "/api/v1/customers",
            body,
            lambda: create_customer(db, shop_id, now_us, body),
        )
    return write_response(receipt, replay)


@router.get("/customers", response_model=Page[CustomerSummary])
def find_customers(
    ledger: LedgerRequestDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    archived: bool = False,
    cursor: Cursor = None,
    limit: Limit = 25,
):
    with ledger.scope() as (db, shop_id, now_us):
        query = select(Customer).where(Customer.shop_id == shop_id, Customer.archived == archived)
        search = normalize_name(q).casefold() if q else ""
        scope = (shop_id, "customers", search, archived)
        if search:
            query = query.where(Customer.search_name.contains(search, autoescape=True))
        if cursor is not None:
            query = query.where(Customer.id > UUID(cursor_position(cursor, scope)))
        rows = list(db.scalars(query.order_by(Customer.id).limit(limit + 1)))
        next_cursor = signed_cursor(str(rows[limit - 1].id), scope) if len(rows) > limit else None
        return Page[CustomerSummary](
            items=[customer_summary(db, customer) for customer in rows[:limit]],
            next_cursor=next_cursor,
            as_of=datetime_at(now_us),
        )


@router.get("/customers/{customer_id}", response_model=CustomerDetail)
def read_customer(customer_id: UUID, ledger: LedgerRequestDep):
    with ledger.scope() as (db, shop_id, _now_us):
        customer = get_customer(db, shop_id, customer_id)
        return CustomerDetail(**customer_summary(db, customer).model_dump(), phone=customer.phone)


@router.patch("/customers/{customer_id}", response_model=CustomerSummary)
def update_customer(customer_id: UUID, body: CustomerUpdate, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        return patch_customer(db, shop_id, customer_id, now_us, body)


def entry_page(db: Session, query, scope: tuple, cursor: str | None, limit: int, now_us: int):
    if cursor is not None:
        query = query.where(LedgerEntry.occurred_at_us < int(cursor_position(cursor, scope)))
    rows = db.execute(
        query.add_columns(EntryRevision)
        .outerjoin(EntryRevision, latest_revision())
        .order_by(LedgerEntry.occurred_at_us.desc())
        .limit(limit + 1)
    ).all()
    next_cursor = (
        signed_cursor(str(rows[limit - 1][0].occurred_at_us), scope) if len(rows) > limit else None
    )
    return Page[EntryView](
        items=[entry_view(entry, revision) for entry, revision in rows[:limit]],
        next_cursor=next_cursor,
        as_of=datetime_at(now_us),
    )


@router.get("/customers/{customer_id}/ledger", response_model=CustomerLedger)
def customer_ledger(
    customer_id: UUID, ledger: LedgerRequestDep, cursor: Cursor = None, limit: Limit = 25
):
    with ledger.scope() as (db, shop_id, now_us):
        customer = customer_summary(db, get_customer(db, shop_id, customer_id))
        query = select(LedgerEntry).where(
            LedgerEntry.shop_id == shop_id, LedgerEntry.customer_id == customer_id
        )
        page = entry_page(
            db, query, (shop_id, "customer_ledger", customer_id), cursor, limit, now_us
        )
        return CustomerLedger(
            **page.model_dump(), customer=customer, balance_paisa=customer.balance_paisa
        )


@router.post(
    "/customers/{customer_id}/writeoffs",
    response_model=CustomerWriteoffReceipt,
    status_code=201,
    responses=REPLAY_HEADER,
)
def write_off_customer_due(
    customer_id: UUID, body: CustomerWriteoffRequest, key: IdempotencyKey, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            f"/api/v1/customers/{customer_id}/writeoffs",
            body,
            lambda: post_writeoff(db, shop_id, customer_id, now_us, body),
        )
    return write_response(receipt, replay)


@router.post("/entries", response_model=EntryReceipt, status_code=201, responses=REPLAY_HEADER)
def add_posting(
    body: Annotated[EntryCreate, Body()], key: IdempotencyKey, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            "/api/v1/entries",
            body,
            lambda: post_entry(db, shop_id, now_us, body),
        )
    return write_response(receipt, replay)


@router.get("/entries", response_model=Page[EntryView])
def list_entries(
    ledger: LedgerRequestDep,
    date_from: BusinessDate | None = None,
    date_to: BusinessDate | None = None,
    kind: EntryKind | None = None,
    customer_id: UUID | None = None,
    revised_later: bool | None = None,
    cursor: Cursor = None,
    limit: Limit = 25,
):
    if date_from is not None and date_to is not None and date_from > date_to:
        raise LedgerError(422, "INVALID_PERIOD", "তারিখের সীমা সঠিক নয়।")
    with ledger.scope() as (db, shop_id, now_us):
        query = select(LedgerEntry).where(LedgerEntry.shop_id == shop_id)
        if customer_id is not None:
            get_customer(db, shop_id, customer_id)
            query = query.where(LedgerEntry.customer_id == customer_id)
        if date_from is not None:
            query = query.where(LedgerEntry.business_date >= date_from)
        if date_to is not None:
            query = query.where(LedgerEntry.business_date <= date_to)
        if kind is not None:
            query = query.where(LedgerEntry.kind == kind)
        if revised_later is not None:
            query = query.where(
                EntryRevision.version.is_not(None)
                if revised_later
                else EntryRevision.version.is_(None)
            )
        scope = (shop_id, "entries", date_from, date_to, kind, customer_id, revised_later)
        return entry_page(db, query, scope, cursor, limit, now_us)


@router.get("/entries/{entry_id}", response_model=EntryDetail)
def read_entry(entry_id: UUID, ledger: LedgerRequestDep):
    with ledger.scope() as (db, shop_id, _now_us):
        return read_entry_detail(db, shop_id, entry_id)


@router.post(
    "/entries/{entry_id}/revisions",
    response_model=EntryReceipt,
    status_code=201,
    responses=REPLAY_HEADER,
)
def add_revision(
    entry_id: UUID, body: EntryRevisionRequest, key: IdempotencyKey, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            f"/api/v1/entries/{entry_id}/revisions",
            body,
            lambda: revise_entry(db, shop_id, entry_id, now_us, body),
        )
    return write_response(receipt, replay)


@router.post(
    "/correction-plans", response_model=CorrectionPreview, status_code=201, responses=REPLAY_HEADER
)
def add_correction_plan(body: CorrectionPlanRequest, key: IdempotencyKey, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            "/api/v1/correction-plans",
            body,
            lambda: preview_correction(db, shop_id, now_us, body),
        )
    return write_response(receipt, replay)


@router.post(
    "/correction-plans/{plan_id}/commit",
    response_model=CorrectionReceipt,
    responses={200: REPLAY_HEADER[201]},
)
def commit_correction_plan(
    plan_id: UUID, body: CorrectionCommitRequest, key: IdempotencyKey, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            f"/api/v1/correction-plans/{plan_id}/commit",
            body,
            lambda: commit_correction(db, shop_id, plan_id, now_us, body),
            status_code=200,
        )
    return write_response(receipt, replay)
