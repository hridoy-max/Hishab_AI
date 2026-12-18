"""Authenticated product catalog and supplier directory routes."""

from typing import Annotated
from uuid import UUID

from auth.auth import current_identity
from catalog import (
    create_product,
    create_supplier,
    product_view,
    supplier_view,
    update_product,
)
from fastapi import APIRouter, Depends, Query
from ledger import datetime_at, receipted_post
from reorder_settings import product_detail, save_reorder_settings
from schemas import (
    ErrorEnvelope,
    Page,
    ProductCreate,
    ProductDetail,
    ProductUpdate,
    ProductView,
    ReorderSettingsRequest,
    ReorderSettingsView,
    SupplierCreate,
    SupplierView,
    normalize_name,
)
from sqlalchemy import or_, select
from table import Product, Supplier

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
    tags=["catalog"],
    dependencies=[Depends(current_identity)],
    responses={
        code: {"model": ErrorEnvelope}
        for code in (400, 401, 403, 404, 409, 413, 415, 422, 500, 503)
    },
)
Search = Annotated[str | None, Query(max_length=100)]


@router.get("/products", response_model=Page[ProductView])
def list_products(
    ledger: LedgerRequestDep,
    q: Search = None,
    cursor: Cursor = None,
    limit: Limit = 25,
    archived: bool = False,
):
    with ledger.scope() as (db, shop_id, now_us):
        search = normalize_name(q) if q else ""
        scope = (shop_id, "products", search, archived)
        query = select(Product).where(Product.shop_id == shop_id, Product.archived == archived)
        if search:
            query = query.where(
                or_(
                    Product.search_name.contains(search.casefold(), autoescape=True),
                    Product.sku_key.contains(search.casefold(), autoescape=True),
                    Product.barcode == search,
                )
            )
        if cursor is not None:
            query = query.where(Product.id > UUID(cursor_position(cursor, scope)))
        products = list(db.scalars(query.order_by(Product.id).limit(limit + 1)))
        next_cursor = (
            signed_cursor(str(products[limit - 1].id), scope) if len(products) > limit else None
        )
        return Page[ProductView](
            items=[product_view(db, product) for product in products[:limit]],
            next_cursor=next_cursor,
            as_of=datetime_at(now_us),
        )


@router.post("/products", response_model=ProductView, status_code=201, responses=REPLAY_HEADER)
def add_product(body: ProductCreate, key: IdempotencyKey, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, _now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            "/api/v1/products",
            body,
            lambda: create_product(db, shop_id, body),
        )
    return write_response(receipt, replay)


@router.get("/products/{product_id}", response_model=ProductDetail)
def read_product(product_id: UUID, ledger: LedgerRequestDep):
    with ledger.scope() as (db, shop_id, _now_us):
        return product_detail(db, shop_id, product_id)


@router.patch("/products/{product_id}", response_model=ProductView)
def patch_product(product_id: UUID, body: ProductUpdate, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, _now_us):
        return update_product(db, shop_id, product_id, body)


@router.patch("/products/{product_id}/reorder-settings", response_model=ReorderSettingsView)
def patch_reorder_settings(
    product_id: UUID, body: ReorderSettingsRequest, ledger: LedgerRequestDep
):
    with ledger.scope(write=True) as (db, shop_id, now_us):
        return save_reorder_settings(db, shop_id, product_id, body, now_us)


@router.get("/suppliers", response_model=Page[SupplierView])
def list_suppliers(
    ledger: LedgerRequestDep,
    q: Search = None,
    cursor: Cursor = None,
    limit: Limit = 25,
):
    with ledger.scope() as (db, shop_id, now_us):
        search = normalize_name(q).casefold() if q else ""
        scope = (shop_id, "suppliers", search)
        query = select(Supplier).where(Supplier.shop_id == shop_id)
        if search:
            query = query.where(Supplier.search_name.contains(search, autoescape=True))
        if cursor is not None:
            query = query.where(Supplier.id > UUID(cursor_position(cursor, scope)))
        suppliers = list(db.scalars(query.order_by(Supplier.id).limit(limit + 1)))
        next_cursor = (
            signed_cursor(str(suppliers[limit - 1].id), scope) if len(suppliers) > limit else None
        )
        return Page[SupplierView](
            items=[supplier_view(supplier) for supplier in suppliers[:limit]],
            next_cursor=next_cursor,
            as_of=datetime_at(now_us),
        )


@router.post("/suppliers", response_model=SupplierView, status_code=201, responses=REPLAY_HEADER)
def add_supplier(body: SupplierCreate, key: IdempotencyKey, ledger: LedgerRequestDep):
    with ledger.scope(write=True) as (db, shop_id, _now_us):
        receipt, replay = receipted_post(
            db,
            shop_id,
            key,
            "/api/v1/suppliers",
            body,
            lambda: create_supplier(db, shop_id, body),
        )
    return write_response(receipt, replay)
