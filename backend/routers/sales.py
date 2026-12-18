"""Authenticated checkout, invoice lookup and owner sales cutover."""

from uuid import UUID

from auth.auth import current_identity
from fastapi import APIRouter, Depends
from ledger import receipted_post
from returns import adjust_sale, return_sale
from sales import activate_sales_mode, post_sale, read_sale
from schemas import (
    ErrorEnvelope,
    SaleAdjustmentRequest,
    SaleChangeReceipt,
    SaleRequest,
    SaleReturnRequest,
    SalesModeRequest,
    SalesModeView,
    SaleView,
)

from routers.ledger import REPLAY_HEADER, IdempotencyKey, LedgerRequestDep, write_response

router = APIRouter(
    prefix="/api/v1",
    tags=["sales"],
    dependencies=[Depends(current_identity)],
    responses={
        code: {"model": ErrorEnvelope} for code in (401, 403, 404, 409, 413, 415, 422, 500, 503)
    },
)


@router.post(
    "/shop/sales-mode/activate", response_model=SalesModeView, responses={200: REPLAY_HEADER[201]}
)
def schedule_itemized(body: SalesModeRequest, key: IdempotencyKey, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            "/api/v1/shop/sales-mode/activate",
            body,
            lambda: activate_sales_mode(db, shop_id, now_us, body),
            status_code=200,
        )
    return write_response(receipt, replay)


@router.post("/sales", response_model=SaleView, status_code=201, responses=REPLAY_HEADER)
def add_sale(body: SaleRequest, key: IdempotencyKey, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            "/api/v1/sales",
            body,
            lambda: post_sale(db, shop_id, now_us, body),
        )
    return write_response(receipt, replay)


@router.get("/sales/{sale_id}", response_model=SaleView)
def sale_detail(sale_id: UUID, ledger: LedgerRequestDep):
    with ledger.scope() as (db, shop_id, _now_us):
        return read_sale(db, shop_id, sale_id)


@router.post(
    "/sales/{sale_id}/returns",
    response_model=SaleChangeReceipt,
    status_code=201,
    responses=REPLAY_HEADER,
)
def add_sale_return(
    sale_id: UUID, body: SaleReturnRequest, key: IdempotencyKey, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            f"/api/v1/sales/{sale_id}/returns",
            body,
            lambda: return_sale(db, shop_id, sale_id, now_us, body),
        )
    return write_response(receipt, replay)


@router.post(
    "/sales/{sale_id}/adjustments",
    response_model=SaleChangeReceipt,
    status_code=201,
    responses=REPLAY_HEADER,
)
def add_sale_adjustment(
    sale_id: UUID, body: SaleAdjustmentRequest, key: IdempotencyKey, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            f"/api/v1/sales/{sale_id}/adjustments",
            body,
            lambda: adjust_sale(db, shop_id, sale_id, now_us, body),
        )
    return write_response(receipt, replay)
