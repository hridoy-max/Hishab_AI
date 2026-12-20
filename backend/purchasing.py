"""Purchase order, receiving and supplier settlement business rules."""

from collections import defaultdict
from typing import Literal
from uuid import UUID

from catalog import get_product, product_view
from inventory import (
    converted_quantity,
    product_quantity,
    quantity_as_milli,
    quantity_as_text,
    stock_position,
    stock_posting_time,
)
from ledger import (
    LedgerError,
    check_business_date,
    conflict,
    datetime_at,
    not_found,
)
from schemas import (
    MAX_BALANCE_PAISA,
    LatestPurchaseReceipt,
    OpenReceivingReview,
    PendingReceiptLine,
    PurchaseLineView,
    PurchaseOrderRequest,
    PurchaseOrderSummary,
    PurchaseOrderView,
    PurchaseReceiptView,
    PurchaseReceiveRequest,
    ReceivedItemRequest,
    ReceivedLineView,
    SupplierLedgerItem,
    SupplierPaymentReceipt,
    SupplierPaymentRequest,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased
from table import (
    InventoryMovement,
    Product,
    ProductUnitVersion,
    PurchaseInvoice,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseReceipt,
    ReceivingReview,
    Shop,
    Supplier,
    SupplierPayment,
    SupplierPaymentAllocation,
    SupplierReturn,
    SupplierReturnLine,
)


def get_supplier(db: Session, shop_id: UUID, supplier_id: UUID) -> Supplier:
    supplier = db.get(Supplier, (shop_id, supplier_id))
    if supplier is None:
        raise not_found()
    return supplier


def get_order(db: Session, shop_id: UUID, order_id: UUID) -> PurchaseOrder:
    order = db.get(PurchaseOrder, (shop_id, order_id))
    if order is None:
        raise not_found()
    return order


def received_order_line_quantity():
    return (
        select(func.coalesce(func.sum(InventoryMovement.quantity_milli), 0))
        .where(
            InventoryMovement.shop_id == PurchaseOrderLine.shop_id,
            InventoryMovement.order_line_id == PurchaseOrderLine.id,
        )
        .correlate(PurchaseOrderLine)
        .scalar_subquery()
    )


def order_quantities(db: Session, order: PurchaseOrder) -> list[tuple[PurchaseOrderLine, int]]:
    return [
        (line, quantity)
        for line, quantity in db.execute(
            select(PurchaseOrderLine, received_order_line_quantity())
            .where(
                PurchaseOrderLine.shop_id == order.shop_id, PurchaseOrderLine.order_id == order.id
            )
            .order_by(PurchaseOrderLine.position)
        )
    ]


def order_status(
    quantities: list[tuple[PurchaseOrderLine, int]],
) -> Literal["open", "partially_received", "received"]:
    if all(received == line.base_quantity_milli for line, received in quantities):
        return "received"
    if any(received for _, received in quantities):
        return "partially_received"
    return "open"


def order_view(db: Session, order: PurchaseOrder) -> PurchaseOrderView:
    quantities = order_quantities(db, order)
    return PurchaseOrderView(
        id=order.id,
        supplier_id=order.supplier_id,
        expected_receipt_date=order.expected_receipt_date,
        version=order.version,
        status=order_status(quantities),
        items=[
            PurchaseLineView(
                id=line.id,
                product_id=line.product_id,
                unit=line.unit,
                unit_version=line.unit_version,
                quantity=quantity_as_text(line.quantity_milli),
                base_quantity=quantity_as_text(line.base_quantity_milli),
                remaining_base_quantity=quantity_as_text(line.base_quantity_milli - received),
                estimated_cost_paisa=line.estimated_cost_paisa,
            )
            for line, received in quantities
        ],
    )


def summarize_orders(
    db: Session, shop_id: UUID, rows: list[tuple[PurchaseOrder, str]]
) -> list[PurchaseOrderSummary]:
    lines = defaultdict(list)
    for line, received in db.execute(
        select(PurchaseOrderLine, received_order_line_quantity()).where(
            PurchaseOrderLine.shop_id == shop_id,
            PurchaseOrderLine.order_id.in_(order.id for order, _ in rows),
        )
    ):
        lines[line.order_id].append((line, received))
    return [
        PurchaseOrderSummary(
            id=order.id,
            supplier_id=order.supplier_id,
            supplier_name=name,
            expected_receipt_date=order.expected_receipt_date,
            created_at=datetime_at(order.created_at_us),
            version=order.version,
            status=order_status(lines[order.id]),
        )
        for order, name in rows
    ]


def order_product_names(db: Session, order: PurchaseOrderView, shop_id: UUID) -> dict[UUID, str]:
    return {
        product_id: name
        for product_id, name in db.execute(
            select(Product.id, Product.name).where(
                Product.shop_id == shop_id, Product.id.in_(line.product_id for line in order.items)
            )
        )
    }


def open_order_reviews(
    db: Session, order: PurchaseOrder, after: UUID | None, limit: int
) -> list[OpenReceivingReview]:
    successor = aliased(ReceivingReview)
    query = (
        select(ReceivingReview, PurchaseReceipt.invoice_ref)
        .join(
            PurchaseReceipt,
            (PurchaseReceipt.shop_id == ReceivingReview.shop_id)
            & (PurchaseReceipt.order_id == ReceivingReview.order_id)
            & (PurchaseReceipt.id == ReceivingReview.receipt_id),
        )
        .where(
            ReceivingReview.shop_id == order.shop_id,
            ReceivingReview.order_id == order.id,
            ReceivingReview.accepted.is_(False),
            ~select(successor.id)
            .where(
                successor.shop_id == ReceivingReview.shop_id,
                successor.order_id == ReceivingReview.order_id,
                successor.previous_id == ReceivingReview.id,
            )
            .exists(),
        )
        .order_by(ReceivingReview.id)
        .limit(limit)
    )
    if after is not None:
        query = query.where(ReceivingReview.id > after)
    return [
        OpenReceivingReview(
            review_id=review.id,
            reason=review.reason,
            candidate=ReceivedItemRequest.model_validate(review.candidate),
            invoice_ref=invoice_ref,
        )
        for review, invoice_ref in db.execute(query)
    ]


def latest_order_receipt(db: Session, order: PurchaseOrder) -> LatestPurchaseReceipt | None:
    receipt = db.scalar(
        select(PurchaseReceipt)
        .where(PurchaseReceipt.shop_id == order.shop_id, PurchaseReceipt.order_id == order.id)
        .order_by(PurchaseReceipt.occurred_at_us.desc())
        .limit(1)
    )
    if receipt is None:
        return None
    count, cost = db.execute(
        select(func.count(), func.coalesce(func.sum(InventoryMovement.cost_paisa), 0)).where(
            InventoryMovement.shop_id == order.shop_id,
            InventoryMovement.order_id == order.id,
            InventoryMovement.receipt_id == receipt.id,
        )
    ).one()
    return LatestPurchaseReceipt(
        receipt_id=receipt.id,
        invoice_ref=receipt.invoice_ref,
        business_date=receipt.business_date,
        posted_line_count=count,
        receipt_cost_paisa=cost,
    )


def create_order(
    db: Session, shop_id: UUID, now_us: int, body: PurchaseOrderRequest
) -> PurchaseOrderView:
    get_supplier(db, shop_id, body.supplier_id)
    if sum(item.estimated_cost_paisa or 0 for item in body.items) > MAX_BALANCE_PAISA:
        raise conflict("AMOUNT_LIMIT", "পরিমাণটি অনুমোদিত সীমা ছাড়িয়েছে।")
    order = PurchaseOrder(
        shop_id=shop_id,
        supplier_id=body.supplier_id,
        expected_receipt_date=body.expected_receipt_date,
        created_at_us=now_us,
    )
    db.add(order)
    db.flush()
    for position, item in enumerate(body.items, start=1):
        product = product_view(db, get_product(db, shop_id, item.product_id))
        if product.archived:
            raise conflict("PRODUCT_ARCHIVED", "পণ্যটি আর্কাইভ করা আছে।")
        if item.unit_version != product.unit_version:
            raise conflict("PRODUCT_UNIT_VERSION_CONFLICT", "পণ্যের একক বদলেছে। আবার যাচাই করুন।")
        unit, factor, quantity, converted = product_quantity(product, item.unit, item.quantity)
        db.add(
            PurchaseOrderLine(
                shop_id=shop_id,
                order_id=order.id,
                product_id=product.id,
                position=position,
                unit_version=product.unit_version,
                unit=unit,
                quantity_milli=quantity,
                factor_milli=factor,
                base_quantity_milli=converted,
                estimated_cost_paisa=item.estimated_cost_paisa,
            )
        )
    db.flush()
    return order_view(db, order)


def receipt_balances(
    db: Session, shop_id: UUID, supplier_id: UUID
) -> list[tuple[PurchaseReceipt, int, int]]:
    cost = (
        select(func.coalesce(func.sum(InventoryMovement.cost_paisa), 0))
        .where(
            InventoryMovement.shop_id == PurchaseReceipt.shop_id,
            InventoryMovement.receipt_id == PurchaseReceipt.id,
        )
        .correlate(PurchaseReceipt)
        .scalar_subquery()
    )
    paid = (
        select(func.coalesce(func.sum(SupplierPaymentAllocation.amount_paisa), 0))
        .where(
            SupplierPaymentAllocation.shop_id == PurchaseReceipt.shop_id,
            SupplierPaymentAllocation.receipt_id == PurchaseReceipt.id,
        )
        .correlate(PurchaseReceipt)
        .scalar_subquery()
    )
    returned = (
        select(func.coalesce(func.sum(SupplierReturn.payable_credit_paisa), 0))
        .where(
            SupplierReturn.shop_id == PurchaseReceipt.shop_id,
            SupplierReturn.receipt_id == PurchaseReceipt.id,
        )
        .correlate(PurchaseReceipt)
        .scalar_subquery()
    )
    return [
        (receipt, original, remaining)
        for receipt, original, remaining in db.execute(
            select(PurchaseReceipt, cost, cost - paid - returned).where(
                PurchaseReceipt.shop_id == shop_id,
                PurchaseReceipt.supplier_id == supplier_id,
                cost > 0,
            )
        )
    ]


def invoice_for_order(db: Session, order: PurchaseOrder, ref: str) -> PurchaseInvoice:
    key = ref.casefold()
    invoice = db.scalar(
        select(PurchaseInvoice).where(
            PurchaseInvoice.shop_id == order.shop_id,
            PurchaseInvoice.supplier_id == order.supplier_id,
            PurchaseInvoice.reference_key == key,
        )
    )
    if invoice is not None:
        if invoice.order_id != order.id:
            raise conflict("INVOICE_ORDER_CONFLICT", "চালানটি অন্য ক্রয় আদেশে যুক্ত আছে।")
        return invoice
    invoice = PurchaseInvoice(
        shop_id=order.shop_id,
        supplier_id=order.supplier_id,
        order_id=order.id,
        reference=ref,
        reference_key=key,
    )
    db.add(invoice)
    db.flush()
    return invoice


def require_open_review(db: Session, order: PurchaseOrder, review_id: UUID) -> None:
    review = db.get(ReceivingReview, (order.shop_id, review_id))
    if review is None or review.order_id != order.id:
        raise not_found()
    if (
        review.accepted
        or db.scalar(
            select(ReceivingReview.id).where(
                ReceivingReview.shop_id == order.shop_id,
                ReceivingReview.previous_id == review_id,
            )
        )
        is not None
    ):
        raise conflict("REVIEW_RESOLVED", "এই যাচাই আগে প্রক্রিয়া করা হয়েছে।")


def check_stock_capacity(
    db: Session, shop_id: UUID, product_id: UUID, quantity: int, cost: int
) -> None:
    current_qty, current_cost = stock_position(db, shop_id, product_id)
    if current_qty + quantity > MAX_BALANCE_PAISA or current_cost + cost > MAX_BALANCE_PAISA:
        raise conflict("STOCK_LIMIT", "মজুদের পরিমাণ বা মূল্য অনুমোদিত সীমা ছাড়িয়েছে।")


def prepare_item(
    db: Session,
    order: PurchaseOrder,
    body: PurchaseReceiveRequest,
    item: ReceivedItemRequest,
    lines: dict[UUID, PurchaseOrderLine],
    remaining: dict[UUID, int],
) -> tuple[str | None, int | None]:
    line = lines.get(item.order_line_id)
    if line is None:
        return "UNMATCHED_ORDER_LINE", None
    if not item.confirmed:
        return "UNCONFIRMED_LINE", None
    if body.invoice_ref is None or item.invoice_line is None:
        return "INVOICE_REQUIRED", None
    if not body.charges_reconciled:
        return "CHARGES_UNRECONCILED", None
    if not item.invoice_line_complete:
        return "INVOICE_LINE_INCOMPLETE", None
    if item.quantity is None or item.cost_paisa is None:
        return "QUANTITY_OR_COST_REQUIRED", None
    # A retry with another key must not create another effect even after the order line is filled.
    existing = db.scalar(
        select(InventoryMovement.id)
        .join(
            PurchaseInvoice,
            (InventoryMovement.shop_id == PurchaseInvoice.shop_id)
            & (InventoryMovement.invoice_id == PurchaseInvoice.id),
        )
        .where(
            PurchaseInvoice.shop_id == order.shop_id,
            PurchaseInvoice.supplier_id == order.supplier_id,
            PurchaseInvoice.reference_key == body.invoice_ref.casefold(),
            InventoryMovement.invoice_line_key == item.invoice_line.casefold(),
        )
    )
    if existing is not None:
        raise conflict("INVOICE_LINE_POSTED", "চালানের এই লাইনটি আগে জমা হয়েছে।")
    version = db.get(ProductUnitVersion, (order.shop_id, line.product_id, line.unit_version))
    quantity = converted_quantity(
        quantity_as_milli(item.quantity), line.factor_milli, version.precision
    )
    if quantity is None:
        return "QUANTITY_NOT_REPRESENTABLE", None
    if quantity > remaining[line.id]:
        return "QUANTITY_EXCEEDS_ORDER", None
    return None, quantity


def receive_order(
    db: Session, shop_id: UUID, order_id: UUID, now_us: int, body: PurchaseReceiveRequest
) -> PurchaseReceiptView:
    order = get_order(db, shop_id, order_id)
    if order.version != body.expected_version:
        raise conflict("VERSION_CONFLICT", "ক্রয় আদেশ বদলেছে। আবার চেষ্টা করুন।")
    check_business_date(body.expected_business_date, now_us)
    quantities = order_quantities(db, order)
    lines = {line.id: line for line, _ in quantities}
    remaining = {line.id: line.base_quantity_milli - received for line, received in quantities}
    current_payable = sum(
        balance for _, _, balance in receipt_balances(db, shop_id, order.supplier_id)
    )
    staged = []
    seen_review_ids = set()
    has_verified_lines = False
    receipt_cost = 0
    for item in body.items:
        if item.review_id is not None:
            if item.review_id in seen_review_ids:
                raise LedgerError(422, "DUPLICATE_REVIEW", "একই যাচাই একবার ব্যবহার করুন।")
            seen_review_ids.add(item.review_id)
            require_open_review(db, order, item.review_id)
        reason, quantity = prepare_item(db, order, body, item, lines, remaining)
        if reason is None:
            has_verified_lines = True
            remaining[item.order_line_id] -= quantity
            receipt_cost += item.cost_paisa
        staged.append((item, reason, quantity))
    if current_payable + receipt_cost > MAX_BALANCE_PAISA:
        raise conflict("PAYABLE_LIMIT", "সরবরাহকারীর বকেয়া অনুমোদিত সীমা ছাড়িয়েছে।")
    invoice = invoice_for_order(db, order, body.invoice_ref) if has_verified_lines else None
    receipt = PurchaseReceipt(
        shop_id=shop_id,
        order_id=order.id,
        supplier_id=order.supplier_id,
        invoice_id=invoice.id if invoice else None,
        invoice_ref=body.invoice_ref,
        charges_reconciled=body.charges_reconciled,
        actor_id=db.get(Shop, shop_id).owner_id,
        business_date=body.expected_business_date,
        occurred_at_us=stock_posting_time(db, shop_id, now_us),
        posted_at_us=now_us,
    )
    db.add(receipt)
    db.flush()
    posted = []
    pending = []
    for item, reason, quantity in staged:
        review = ReceivingReview(
            shop_id=shop_id,
            order_id=order.id,
            receipt_id=receipt.id,
            previous_id=item.review_id,
            candidate=item.model_dump(mode="json"),
            reason=reason,
            accepted=reason is None,
        )
        db.add(review)
        db.flush()
        if reason is not None:
            pending.append(PendingReceiptLine(review_id=review.id, reason=reason, candidate=item))
            continue
        line = lines[item.order_line_id]
        check_stock_capacity(db, shop_id, line.product_id, quantity, item.cost_paisa)
        movement = InventoryMovement(
            shop_id=shop_id,
            order_id=order.id,
            order_line_id=line.id,
            invoice_id=invoice.id,
            invoice_line_key=item.invoice_line.casefold(),
            receipt_id=receipt.id,
            review_id=review.id,
            product_id=line.product_id,
            quantity_milli=quantity,
            cost_paisa=item.cost_paisa,
        )
        db.add(movement)
        db.flush()
        posted.append(
            ReceivedLineView(
                movement_id=movement.id,
                product_id=line.product_id,
                order_line_id=line.id,
                invoice_line=item.invoice_line,
                base_quantity=quantity_as_text(quantity),
                cost_paisa=item.cost_paisa,
            )
        )
    order.version += 1
    return PurchaseReceiptView(
        receipt_id=receipt.id,
        order=order_view(db, order),
        invoice_ref=receipt.invoice_ref,
        business_date=receipt.business_date,
        posted_lines=posted,
        pending_lines=pending,
        receipt_payable_paisa=receipt_cost,
        supplier_payable_paisa=current_payable + receipt_cost,
    )


def pay_supplier(
    db: Session, shop_id: UUID, now_us: int, body: SupplierPaymentRequest
) -> SupplierPaymentReceipt:
    get_supplier(db, shop_id, body.supplier_id)
    check_business_date(body.expected_business_date, now_us)
    balances = {
        receipt.id: remaining
        for receipt, _, remaining in receipt_balances(db, shop_id, body.supplier_id)
    }
    for item in body.allocations:
        receipt = db.get(PurchaseReceipt, (shop_id, item.receipt_id))
        if receipt is None or receipt.supplier_id != body.supplier_id:
            raise not_found()
        if item.amount_paisa > balances.get(item.receipt_id, 0):
            raise conflict("AMOUNT_EXCEEDS_PAYABLE", "পরিমাণটি চালানের বকেয়ার চেয়ে বেশি।")
    payment = SupplierPayment(
        shop_id=shop_id,
        supplier_id=body.supplier_id,
        amount_paisa=body.amount_paisa,
        actor_id=db.get(Shop, shop_id).owner_id,
        method=body.method,
        business_date=body.expected_business_date,
        occurred_at_us=stock_posting_time(db, shop_id, now_us),
        posted_at_us=now_us,
    )
    db.add(payment)
    db.flush()
    db.add_all(
        SupplierPaymentAllocation(
            shop_id=shop_id,
            supplier_id=body.supplier_id,
            payment_id=payment.id,
            receipt_id=item.receipt_id,
            amount_paisa=item.amount_paisa,
        )
        for item in body.allocations
    )
    return SupplierPaymentReceipt(
        payment_id=payment.id,
        supplier_id=body.supplier_id,
        amount_paisa=body.amount_paisa,
        method=body.method,
        allocations=body.allocations,
        payable_paisa=sum(balances.values()) - body.amount_paisa,
        as_of=datetime_at(now_us),
    )


def supplier_ledger(
    db: Session, shop_id: UUID, supplier_id: UUID
) -> tuple[list[tuple[int, SupplierLedgerItem]], int]:
    get_supplier(db, shop_id, supplier_id)
    balances = receipt_balances(db, shop_id, supplier_id)
    returns = list(
        db.scalars(
            select(SupplierReturn).where(
                SupplierReturn.shop_id == shop_id, SupplierReturn.supplier_id == supplier_id
            )
        )
    )
    versions = {}
    for returned in returns:
        versions[returned.receipt_id] = max(versions.get(returned.receipt_id, 1), returned.version)
    history = [
        (
            receipt.occurred_at_us,
            SupplierLedgerItem(
                id=receipt.id,
                kind="receipt",
                amount_paisa=cost,
                remaining_paisa=remaining,
                version=versions.get(receipt.id, 1),
                invoice_ref=receipt.invoice_ref,
                method=None,
                business_date=receipt.business_date,
                occurred_at=datetime_at(receipt.occurred_at_us),
            ),
        )
        for receipt, cost, remaining in balances
    ]
    payments = db.scalars(
        select(SupplierPayment).where(
            SupplierPayment.shop_id == shop_id, SupplierPayment.supplier_id == supplier_id
        )
    )
    history.extend(
        (
            payment.occurred_at_us,
            SupplierLedgerItem(
                id=payment.id,
                kind="payment",
                amount_paisa=payment.amount_paisa,
                remaining_paisa=None,
                invoice_ref=None,
                method=payment.method,
                business_date=payment.business_date,
                occurred_at=datetime_at(payment.occurred_at_us),
            ),
        )
        for payment in payments
    )
    for returned in returns:
        original_cost = sum(
            db.scalars(
                select(SupplierReturnLine.cost_paisa).where(
                    SupplierReturnLine.shop_id == shop_id,
                    SupplierReturnLine.return_id == returned.id,
                )
            )
        )
        total = returned.payable_credit_paisa + returned.refund_paisa
        history.append(
            (
                returned.occurred_at_us,
                SupplierLedgerItem(
                    id=returned.id,
                    kind="return",
                    amount_paisa=total,
                    remaining_paisa=None,
                    invoice_ref=db.get(PurchaseReceipt, (shop_id, returned.receipt_id)).invoice_ref,
                    method=returned.method,
                    business_date=returned.business_date,
                    occurred_at=datetime_at(returned.occurred_at_us),
                    version=returned.version,
                    payable_credit_paisa=returned.payable_credit_paisa,
                    refund_paisa=returned.refund_paisa,
                    valuation_variance_paisa=total - original_cost,
                    source_receipt_id=returned.receipt_id,
                ),
            )
        )
    history.sort(key=lambda event: event[0], reverse=True)
    return history, sum(remaining for _, _, remaining in balances)
