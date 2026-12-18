"""Authenticated purchase, receiving and supplier payable routes."""

from uuid import UUID

from auth.auth import current_identity
from fastapi import APIRouter, Depends
from ledger import datetime_at, receipted_post
from purchasing import create_order, pay_supplier, receive_order, supplier_ledger
from returns import return_to_supplier
from schemas import (
    ErrorEnvelope,
    PurchaseOrderRequest,
    PurchaseOrderView,
    PurchaseReceiptView,
    PurchaseReceiveRequest,
    SupplierLedger,
    SupplierPaymentReceipt,
    SupplierPaymentRequest,
    SupplierReturnReceipt,
    SupplierReturnRequest,
)

from routers.ledger import (
    REPLAY_HEADER,
    Cursor,
    IdempotencyKey,
    LedgerRequestDep,
    Limit,
    cursor_position,
    signed_cursor,
    write_response,
)

router = APIRouter(
    prefix="/api/v1",
    tags=["purchasing"],
    dependencies=[Depends(current_identity)],
    responses={
        code: {"model": ErrorEnvelope}
        for code in (400, 401, 403, 404, 409, 413, 415, 422, 500, 503)
    },
)


@router.post(
    "/purchases", response_model=PurchaseOrderView, status_code=201, responses=REPLAY_HEADER
)
def add_order(body: PurchaseOrderRequest, key: IdempotencyKey, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            "/api/v1/purchases",
            body,
            lambda: create_order(db, shop_id, now_us, body),
        )
    return write_response(receipt, replay)


@router.post(
    "/purchases/{order_id}/receive",
    response_model=PurchaseReceiptView,
    status_code=201,
    responses=REPLAY_HEADER,
)
def receive_purchase(
    order_id: UUID, body: PurchaseReceiveRequest, key: IdempotencyKey, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            f"/api/v1/purchases/{order_id}/receive",
            body,
            lambda: receive_order(db, shop_id, order_id, now_us, body),
        )
    return write_response(receipt, replay)


@router.post(
    "/supplier-payments",
    response_model=SupplierPaymentReceipt,
    status_code=201,
    responses=REPLAY_HEADER,
)
def add_supplier_payment(
    body: SupplierPaymentRequest, key: IdempotencyKey, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            "/api/v1/supplier-payments",
            body,
            lambda: pay_supplier(db, shop_id, now_us, body),
        )
    return write_response(receipt, replay)


@router.get("/suppliers/{supplier_id}/ledger", response_model=SupplierLedger)
def read_supplier_ledger(
    supplier_id: UUID, ledger: LedgerRequestDep, cursor: Cursor = None, limit: Limit = 25
):
    with ledger.scope() as (db, shop_id, now_us):
        scope = (shop_id, "supplier_ledger", supplier_id)
        before = int(cursor_position(cursor, scope)) if cursor is not None else None
        history, payable = supplier_ledger(db, shop_id, supplier_id)
        page = [(time, item) for time, item in history if before is None or time < before][
            : limit + 1
        ]
        next_cursor = signed_cursor(str(page[limit - 1][0]), scope) if len(page) > limit else None
        return SupplierLedger(
            payable_paisa=payable,
            items=[item for _, item in page[:limit]],
            next_cursor=next_cursor,
            as_of=datetime_at(now_us),
        )


@router.post(
    "/purchase-receipts/{receipt_id}/returns",
    response_model=SupplierReturnReceipt,
    status_code=201,
    responses=REPLAY_HEADER,
)
def add_supplier_return(
    receipt_id: UUID, body: SupplierReturnRequest, key: IdempotencyKey, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            f"/api/v1/purchase-receipts/{receipt_id}/returns",
            body,
            lambda: return_to_supplier(db, shop_id, receipt_id, now_us, body),
        )
    return write_response(receipt, replay)
