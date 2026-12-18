"""Shop-scoped product masters, exact conversion versions and suppliers."""

from decimal import Decimal
from uuid import UUID

from ledger import LedgerError, conflict, not_found
from schemas import (
    ProductCreate,
    ProductUnitInput,
    ProductUpdate,
    ProductView,
    SupplierCreate,
    SupplierView,
)
from sqlalchemy import select
from sqlalchemy.orm import Session
from table import (
    InventoryAdjustment,
    Product,
    ProductUnit,
    ProductUnitVersion,
    PurchaseOrderLine,
    Supplier,
)

PIECE_NAMES = {"piece", "pieces", "pc", "pcs", "পিস", "টি"}


def get_product(db: Session, shop_id: UUID, product_id: UUID) -> Product:
    product = db.get(Product, (shop_id, product_id))
    if product is None:
        raise not_found()
    return product


def product_view(db: Session, product: Product) -> ProductView:
    unit_set = db.scalars(
        select(ProductUnitVersion)
        .where(
            ProductUnitVersion.shop_id == product.shop_id,
            ProductUnitVersion.product_id == product.id,
        )
        .order_by(ProductUnitVersion.version.desc())
        .limit(1)
    ).one()
    units = db.scalars(
        select(ProductUnit)
        .where(
            ProductUnit.shop_id == product.shop_id,
            ProductUnit.product_id == product.id,
            ProductUnit.unit_version == unit_set.version,
        )
        .order_by(ProductUnit.unit_key)
    )
    return ProductView(
        id=product.id,
        name=product.name,
        base_unit=unit_set.base_unit,
        precision=unit_set.precision,
        units=[
            ProductUnitInput(
                name=unit.name,
                base_quantity=format(Decimal(unit.base_quantity_milli).scaleb(-3), "f"),
                confirmed=True,
            )
            for unit in units
        ],
        sku=product.sku,
        barcode=product.barcode,
        selling_price_paisa=product.selling_price_paisa,
        archived=product.archived,
        version=product.version,
        unit_version=unit_set.version,
    )


def check_product_codes(
    db: Session,
    shop_id: UUID,
    sku: str | None,
    barcode: str | None,
    *,
    product_id: UUID | None = None,
) -> None:
    query = select(Product.id).where(Product.shop_id == shop_id)
    if product_id is not None:
        query = query.where(Product.id != product_id)
    if sku is not None and db.scalar(query.where(Product.sku_key == sku.casefold()).limit(1)):
        raise conflict("SKU_EXISTS", "এই পণ্য কোডটি আগে ব্যবহার করা হয়েছে।")
    if barcode is not None and db.scalar(query.where(Product.barcode == barcode).limit(1)):
        raise conflict("BARCODE_EXISTS", "এই বারকোডটি আগে ব্যবহার করা হয়েছে।")


def add_unit_version(
    db: Session,
    product: Product,
    version: int,
    base_unit: str,
    precision: int,
    units: list[ProductUnitInput],
) -> None:
    base_key = base_unit.casefold()
    if base_key in PIECE_NAMES and precision:
        raise LedgerError(422, "INVALID_UNIT_PRECISION", "পিস এককের পরিমাণ পূর্ণ সংখ্যা হতে হবে।")
    used_keys = {base_key}
    rows = []
    step = 10 ** (3 - precision)
    for unit in units:
        key = unit.name.casefold()
        quantity_milli = int(Decimal(unit.base_quantity) * 1000)
        if key in used_keys:
            raise LedgerError(422, "DUPLICATE_UNIT", "এককের নাম একবার ব্যবহার করুন।")
        if quantity_milli % step:
            raise LedgerError(
                422, "INVALID_UNIT_PRECISION", "রূপান্তরের পরিমাণ মূল এককের নির্ভুলতার সঙ্গে মেলে না।"
            )
        used_keys.add(key)
        rows.append(
            ProductUnit(
                shop_id=product.shop_id,
                product_id=product.id,
                unit_version=version,
                unit_key=key,
                name=unit.name,
                base_quantity_milli=quantity_milli,
            )
        )
    db.add(
        ProductUnitVersion(
            shop_id=product.shop_id,
            product_id=product.id,
            version=version,
            base_unit=base_unit,
            precision=precision,
            unit_count=len(rows),
        )
    )
    db.flush()
    db.add_all(rows)
    db.flush()


def create_product(db: Session, shop_id: UUID, body: ProductCreate) -> ProductView:
    check_product_codes(db, shop_id, body.sku, body.barcode)
    product = Product(
        shop_id=shop_id,
        name=body.name,
        search_name=body.name.casefold(),
        sku=body.sku,
        sku_key=body.sku.casefold() if body.sku else None,
        barcode=body.barcode,
        selling_price_paisa=body.selling_price_paisa,
    )
    db.add(product)
    db.flush()
    add_unit_version(db, product, 1, body.base_unit, body.precision, body.units)
    return product_view(db, product)


def update_product(
    db: Session, shop_id: UUID, product_id: UUID, body: ProductUpdate
) -> ProductView:
    product = get_product(db, shop_id, product_id)
    if product.version != body.expected_version:
        raise conflict("VERSION_CONFLICT", "তথ্য বদলেছে। আবার খুলে চেষ্টা করুন।")
    current = product_view(db, product)
    changes = body.changed_fields
    base_unit = changes.base_unit if changes.base_unit is not None else current.base_unit
    precision = changes.precision if changes.precision is not None else current.precision
    if (base_unit.casefold(), precision) != (
        current.base_unit.casefold(),
        current.precision,
    ) and any(
        db.scalar(
            select(model.id)
            .where(model.shop_id == shop_id, model.product_id == product.id)
            .limit(1)
        )
        is not None
        for model in (PurchaseOrderLine, InventoryAdjustment)
    ):
        raise conflict("PRODUCT_UNIT_IN_USE", "ক্রয় আদেশে ব্যবহৃত মূল একক বা নির্ভুলতা বদলানো যায় না।")
    if (
        base_unit.casefold() != current.base_unit.casefold()
        and current.units
        and changes.units is None
    ):
        raise LedgerError(
            422, "UNITS_CONFIRMATION_REQUIRED", "মূল একক বদলালে রূপান্তরগুলো আবার নিশ্চিত করুন।"
        )
    units = (
        sorted(changes.units, key=lambda unit: unit.name.casefold())
        if changes.units is not None
        else current.units
    )
    unit_changed = (base_unit, precision, units) != (
        current.base_unit,
        current.precision,
        current.units,
    )
    fields = changes.model_dump(exclude_unset=True, exclude={"base_unit", "precision", "units"})
    fields = {key: value for key, value in fields.items() if getattr(product, key) != value}
    if not fields and not unit_changed:
        return current
    check_product_codes(
        db,
        shop_id,
        fields.get("sku", product.sku),
        fields.get("barcode", product.barcode),
        product_id=product.id,
    )
    if unit_changed:
        add_unit_version(db, product, current.unit_version + 1, base_unit, precision, units)
    for key, value in fields.items():
        setattr(product, key, value)
    product.search_name = product.name.casefold()
    product.sku_key = product.sku.casefold() if product.sku else None
    product.version += 1
    db.flush()
    return product_view(db, product)


def supplier_view(supplier: Supplier) -> SupplierView:
    return SupplierView(
        id=supplier.id,
        name=supplier.name,
        label=supplier.label,
        phone=supplier.phone,
        terms=supplier.terms,
        lead_time_days=supplier.lead_time_days,
    )


def create_supplier(db: Session, shop_id: UUID, body: SupplierCreate) -> SupplierView:
    supplier = Supplier(shop_id=shop_id, search_name=body.name.casefold(), **body.model_dump())
    db.add(supplier)
    db.flush()
    return supplier_view(supplier)
