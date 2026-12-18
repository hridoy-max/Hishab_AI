"""Append-only returns, invoice repricing and their settlement effects."""

from uuid import UUID

from inventory import (
    converted_quantity,
    prorated_delta,
    quantity_as_milli,
    quantity_as_text,
    round_half_up,
    stock_pool,
    stock_position,
    stock_posting_time,
)
from ledger import (
    LedgerError,
    add_entry,
    check_business_date,
    conflict,
    customer_balance,
    customer_history,
    get_customer,
    not_found,
    project_customer,
)
from purchasing import receipt_balances
from sales import (
    allocate_discount,
    effective_prices,
    invoice_changes,
    invoice_lines,
    open_invoice_dues,
    sale_view,
)
from schemas import (
    MAX_BALANCE_PAISA,
    ConfirmedMovement,
    ReturnLineView,
    SaleAdjustmentRequest,
    SaleChangeReceipt,
    SaleReturnRequest,
    SupplierReturnReceipt,
    SupplierReturnRequest,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from table import (
    CustomerAllocation,
    InventoryMovement,
    ProductUnitVersion,
    PurchaseOrderLine,
    PurchaseReceipt,
    SaleChange,
    SaleInvoice,
    SalePriceRevisionLine,
    SaleReturnLine,
    Shop,
    SupplierReturn,
    SupplierReturnLine,
)


def confirmed_amount(movement: ConfirmedMovement | None, expected: int) -> str | None:
    if expected == 0 and movement is None:
        return None
    if (
        expected <= 0
        or movement is None
        or not movement.confirmed
        or movement.amount_paisa != expected
    ):
        raise LedgerError(
            422, "MONEY_CONFIRMATION_REQUIRED", "সঠিক পরিমাণ ও মাধ্যম দিয়ে টাকা লেনদেন নিশ্চিত করুন।"
        )
    return movement.method


def check_unique_ids(values) -> None:
    ids = list(values)
    if len(ids) != len(set(ids)):
        raise LedgerError(422, "DUPLICATE_SOURCE_LINE", "একই লাইন একবার দিন।")


def checked_invoice(db: Session, shop_id: UUID, sale_id: UUID, expected: int, day, now_us: int):
    invoice = db.get(SaleInvoice, (shop_id, sale_id))
    if invoice is None:
        raise not_found()
    check_business_date(day, now_us)
    if day < invoice.business_date:
        raise conflict("POSTING_TIME_CONFLICT", "মূল বিক্রির আগের তারিখ ব্যবহার করা যায় না।")
    changes = invoice_changes(db, invoice)
    if expected != (changes[-1].version if changes else 1):
        raise conflict("VERSION_CONFLICT", "বিক্রির তথ্য বদলেছে। আবার চেষ্টা করুন।")
    return invoice, changes


def refundable_sale_tender(db: Session, invoice: SaleInvoice, changes: list[SaleChange]) -> int:
    net_tender = invoice.paid_paisa + sum(change.tender_delta_paisa for change in changes)
    if invoice.customer_id is None:
        return net_tender
    history = customer_history(db, invoice.shop_id, invoice.customer_id)
    _, _, allocations = project_customer(history)
    obligations = {invoice.due_entry_id} | {
        change.ledger_entry_id
        for change in changes
        if change.revenue_delta_paisa > change.tender_delta_paisa
    }
    collections = sum(
        item.amount_paisa
        for entry in history
        if entry.kind == "collection"
        for item in allocations.get(entry.id, [])
        if item.obligation_id in obligations
    )
    return net_tender + collections


def settle_sale_change(
    db: Session,
    invoice: SaleInvoice,
    changes: list[SaleChange],
    now_us: int,
    body: SaleReturnRequest | SaleAdjustmentRequest,
    kind: str,
    revenue_delta: int,
) -> SaleChange:
    applied = []
    cash_delta = 0
    method = None
    decrease = max(0, -revenue_delta)
    if decrease:
        remaining = decrease
        for obligation_id, available in open_invoice_dues(db, invoice, changes):
            amount = min(remaining, available)
            if amount:
                applied.append((obligation_id, amount))
                remaining -= amount
            if not remaining:
                break
        if remaining > refundable_sale_tender(db, invoice, changes):
            raise conflict("REFUND_EXCEEDS_PAID", "ফেরতের পরিমাণ চালানের পরিশোধের চেয়ে বেশি।")
        method = confirmed_amount(body.refund, remaining)
        cash_delta = -remaining
    else:
        confirmed_amount(body.refund, 0)
    if isinstance(body, SaleAdjustmentRequest) and body.payment is not None:
        if not 0 < body.payment.amount_paisa <= revenue_delta:
            raise LedgerError(422, "INVALID_CORRECTION_PAYMENT", "অতিরিক্ত পরিশোধের পরিমাণ সঠিক নয়।")
        cash_delta = body.payment.amount_paisa
        method = confirmed_amount(body.payment, cash_delta)
    due_delta = revenue_delta - cash_delta
    occurred = stock_posting_time(db, invoice.shop_id, now_us)
    linked = None
    if due_delta:
        if invoice.customer_id is None:
            raise LedgerError(422, "CUSTOMER_REQUIRED", "অতিরিক্ত বকেয়া লেখার জন্য চালানে গ্রাহক থাকতে হবে।")
        customer = get_customer(db, invoice.shop_id, invoice.customer_id)
        if customer.archived:
            raise conflict("CUSTOMER_ARCHIVED", "গ্রাহকটি আর্কাইভ করা আছে।")
        if due_delta > 0 and customer_balance(db, customer) + due_delta > MAX_BALANCE_PAISA:
            raise conflict("BALANCE_LIMIT", "গ্রাহকের বকেয়া অনুমোদিত সীমা ছাড়িয়েছে।")
        linked = add_entry(
            db,
            invoice.shop_id,
            now_us,
            kind="credit_sale" if due_delta > 0 else "credit_adjustment",
            amount=abs(due_delta),
            customer_id=invoice.customer_id,
            note=body.reason,
        )
    change = SaleChange(
        shop_id=invoice.shop_id,
        invoice_id=invoice.id,
        customer_id=invoice.customer_id,
        ledger_entry_id=linked.id if linked else None,
        actor_id=db.get(Shop, invoice.shop_id).owner_id,
        version=changes[-1].version + 1 if changes else 2,
        kind=kind,
        reason=body.reason,
        revenue_delta_paisa=revenue_delta,
        tender_delta_paisa=cash_delta,
        method=method,
        business_date=body.expected_business_date,
        posted_at_us=now_us,
        occurred_at_us=occurred,
    )
    db.add(change)
    db.add_all(
        CustomerAllocation(
            shop_id=invoice.shop_id,
            customer_id=invoice.customer_id,
            source_id=linked.id,
            obligation_id=target,
            amount_paisa=amount,
        )
        for target, amount in applied
    )
    db.flush()
    return change


def sale_change_receipt(
    db: Session, invoice: SaleInvoice, change: SaleChange, lines=None
) -> SaleChangeReceipt:
    lines = lines or []
    damaged = [line for line in lines if line.condition == "damaged"]
    known_loss = sum(line.cost_paisa for line in damaged)
    return SaleChangeReceipt(
        change_id=change.id,
        sale=sale_view(db, invoice),
        revenue_delta_paisa=change.revenue_delta_paisa,
        tender_delta_paisa=change.tender_delta_paisa,
        due_delta_paisa=change.revenue_delta_paisa - change.tender_delta_paisa,
        damaged_loss_paisa=known_loss
        if all(line.unknown_cost_quantity == "0" for line in damaged)
        else None,
        known_damaged_loss_paisa=known_loss,
        lines=lines,
        business_date=change.business_date,
    )


def return_sale(
    db: Session, shop_id: UUID, sale_id: UUID, now_us: int, body: SaleReturnRequest
) -> SaleChangeReceipt:
    invoice, changes = checked_invoice(
        db, shop_id, sale_id, body.expected_version, body.expected_business_date, now_us
    )
    originals = invoice_lines(db, invoice)
    prices = effective_prices(db, invoice, originals, changes)
    lines = {line.id: line for line in originals}
    check_unique_ids(item.original_line_id for item in body.lines)
    staged = []
    positions = {}
    for item in body.lines:
        original = lines.get(item.original_line_id)
        if original is None:
            raise not_found()
        version = db.get(ProductUnitVersion, (shop_id, original.product_id, original.unit_version))
        quantity = converted_quantity(
            quantity_as_milli(item.quantity), original.factor_milli, version.precision
        )
        if quantity is None:
            raise LedgerError(422, "INVALID_QUANTITY", "ফেরতের পরিমাণ সঠিক নয়।")
        previous, previous_unknown = db.execute(
            select(
                func.coalesce(func.sum(SaleReturnLine.base_quantity_milli), 0),
                func.coalesce(func.sum(SaleReturnLine.unknown_quantity_milli), 0),
            ).where(
                SaleReturnLine.shop_id == shop_id,
                SaleReturnLine.sale_line_id == original.id,
            )
        ).one()
        if previous + quantity > original.base_quantity_milli:
            raise conflict("RETURN_EXCEEDS_SOURCE", "ফেরতের পরিমাণ মূল বিক্রির সীমা ছাড়িয়েছে।")
        _, gross, discount = prices[original.id]
        value = prorated_delta(gross - discount, original.base_quantity_milli, previous, quantity)
        step = 10 ** (3 - version.precision)
        unknown = (
            round_half_up(
                (original.unknown_quantity_milli // step) * (previous + quantity),
                original.base_quantity_milli,
            )
            * step
            - previous_unknown
        )
        known_quantity = quantity - unknown
        cost = (
            prorated_delta(
                original.cost_paisa,
                original.base_quantity_milli - original.unknown_quantity_milli,
                previous - previous_unknown,
                known_quantity,
            )
            if known_quantity
            else 0
        )
        if item.condition == "sellable":
            if original.product_id not in positions:
                positions[original.product_id] = stock_position(db, shop_id, original.product_id)
            on_hand, on_hand_cost = positions[original.product_id]
            if on_hand + quantity > MAX_BALANCE_PAISA or on_hand_cost + cost > MAX_BALANCE_PAISA:
                raise conflict("STOCK_LIMIT", "মজুদ অনুমোদিত সীমা ছাড়িয়েছে।")
            positions[original.product_id] = (on_hand + quantity, on_hand_cost + cost)
        staged.append((original.id, quantity, item.condition, value, cost, unknown))
    change = settle_sale_change(
        db, invoice, changes, now_us, body, "return", -sum(row[3] for row in staged)
    )
    views = []
    for line_id, quantity, condition, value, cost, unknown in staged:
        db.add(
            SaleReturnLine(
                shop_id=shop_id,
                invoice_id=invoice.id,
                change_id=change.id,
                sale_line_id=line_id,
                condition=condition,
                base_quantity_milli=quantity,
                value_paisa=value,
                cost_paisa=cost,
                unknown_quantity_milli=unknown,
            )
        )
        views.append(
            ReturnLineView(
                original_line_id=line_id,
                base_quantity=quantity_as_text(quantity),
                value_paisa=value,
                cost_paisa=cost,
                condition=condition,
                unknown_cost_quantity=quantity_as_text(unknown),
            )
        )
    db.flush()
    return sale_change_receipt(db, invoice, change, views)


def adjust_sale(
    db: Session, shop_id: UUID, sale_id: UUID, now_us: int, body: SaleAdjustmentRequest
) -> SaleChangeReceipt:
    invoice, changes = checked_invoice(
        db, shop_id, sale_id, body.expected_version, body.expected_business_date, now_us
    )
    if any(change.kind == "return" for change in changes):
        raise conflict("SALE_HAS_RETURNS", "ফেরত দেওয়া বিক্রির মূল্য পরিবর্তন করা যায় না।")
    originals = invoice_lines(db, invoice)
    prices = effective_prices(db, invoice, originals, changes)
    check_unique_ids(item.original_line_id for item in body.changes.prices)
    requested = {item.original_line_id: item.base_unit_price_paisa for item in body.changes.prices}
    if not requested.keys() <= prices.keys():
        raise not_found()
    unit_prices = [requested.get(line.id, prices[line.id][0]) for line in originals]
    subtotals = [
        round_half_up(price * line.base_quantity_milli, 1000)
        for line, price in zip(originals, unit_prices, strict=True)
    ]
    previous_discount = sum(price[2] for price in prices.values())
    discount = (
        body.changes.discount_paisa
        if body.changes.discount_paisa is not None
        else previous_discount
    )
    if discount == previous_discount and all(
        price == prices[line.id][0] for line, price in zip(originals, unit_prices, strict=True)
    ):
        raise conflict("NO_CHANGE", "চালানের মূল্য বা ছাড় পরিবর্তন হয়নি।")
    discounts = allocate_discount(subtotals, discount)
    delta = sum(subtotals) - discount - sum(gross - share for _, gross, share in prices.values())
    change = settle_sale_change(db, invoice, changes, now_us, body, "adjustment", delta)
    for line, price, gross, share in zip(originals, unit_prices, subtotals, discounts, strict=True):
        db.add(
            SalePriceRevisionLine(
                shop_id=shop_id,
                invoice_id=invoice.id,
                change_id=change.id,
                sale_line_id=line.id,
                unit_price_paisa=price,
                gross_paisa=gross,
                discount_paisa=share,
            )
        )
    db.flush()
    return sale_change_receipt(db, invoice, change)


def return_to_supplier(
    db: Session, shop_id: UUID, receipt_id: UUID, now_us: int, body: SupplierReturnRequest
) -> SupplierReturnReceipt:
    receipt = db.get(PurchaseReceipt, (shop_id, receipt_id))
    if receipt is None:
        raise not_found()
    check_business_date(body.expected_business_date, now_us)
    if body.expected_business_date < receipt.business_date:
        raise conflict("POSTING_TIME_CONFLICT", "মূল চালানের আগের তারিখ ব্যবহার করা যায় না।")
    version = (
        db.scalar(
            select(func.max(SupplierReturn.version)).where(
                SupplierReturn.shop_id == shop_id,
                SupplierReturn.receipt_id == receipt_id,
            )
        )
        or 1
    )
    if version != body.expected_version:
        raise conflict("VERSION_CONFLICT", "চালানের তথ্য বদলেছে। আবার চেষ্টা করুন।")
    check_unique_ids(item.original_line_id for item in body.lines)
    positions = {}
    staged = []
    for item in body.lines:
        original = db.get(InventoryMovement, (shop_id, item.original_line_id))
        if original is None or original.receipt_id != receipt.id:
            raise not_found()
        order_line = db.get(PurchaseOrderLine, (shop_id, original.order_line_id))
        precision = db.get(
            ProductUnitVersion, (shop_id, original.product_id, order_line.unit_version)
        ).precision
        quantity = converted_quantity(
            quantity_as_milli(item.quantity), order_line.factor_milli, precision
        )
        if quantity is None:
            raise LedgerError(422, "INVALID_QUANTITY", "ফেরতের পরিমাণ সঠিক নয়।")
        previous = db.scalar(
            select(func.coalesce(func.sum(SupplierReturnLine.base_quantity_milli), 0)).where(
                SupplierReturnLine.shop_id == shop_id,
                SupplierReturnLine.movement_id == original.id,
            )
        )
        if previous + quantity > original.quantity_milli:
            raise conflict("RETURN_EXCEEDS_SOURCE", "ফেরতের পরিমাণ মূল চালানের সীমা ছাড়িয়েছে।")
        if original.product_id not in positions:
            positions[original.product_id] = stock_pool(db, shop_id, original.product_id)
        cost, _ = positions[original.product_id].issue(quantity, known_only=True)
        value = prorated_delta(original.cost_paisa, original.quantity_milli, previous, quantity)
        staged.append((original.id, quantity, value, cost))
    balances = receipt_balances(db, shop_id, receipt.supplier_id)
    open_payable = next((balance for row, _, balance in balances if row.id == receipt.id), 0)
    value = sum(row[2] for row in staged)
    carrying_cost = sum(row[3] for row in staged)
    if carrying_cost > MAX_BALANCE_PAISA:
        raise conflict("STOCK_COST_LIMIT", "ফেরত মজুদের মূল্য অনুমোদিত সীমা ছাড়িয়েছে।")
    credit = min(value, open_payable)
    refund = value - credit
    method = confirmed_amount(body.refund, refund)
    returned = SupplierReturn(
        shop_id=shop_id,
        receipt_id=receipt.id,
        supplier_id=receipt.supplier_id,
        actor_id=db.get(Shop, shop_id).owner_id,
        version=version + 1,
        reason=body.reason,
        payable_credit_paisa=credit,
        refund_paisa=refund,
        method=method,
        business_date=body.expected_business_date,
        posted_at_us=now_us,
        occurred_at_us=stock_posting_time(db, shop_id, now_us),
    )
    db.add(returned)
    db.flush()
    db.add_all(
        SupplierReturnLine(
            shop_id=shop_id,
            return_id=returned.id,
            movement_id=line_id,
            base_quantity_milli=quantity,
            value_paisa=line_value,
            cost_paisa=cost,
        )
        for line_id, quantity, line_value, cost in staged
    )
    return SupplierReturnReceipt(
        return_id=returned.id,
        receipt_id=receipt.id,
        version=returned.version,
        payable_credit_paisa=credit,
        refund_paisa=refund,
        valuation_variance_paisa=value - carrying_cost,
        payable_paisa=sum(balance for _, _, balance in balances) - credit,
        lines=[
            ReturnLineView(
                original_line_id=line_id,
                base_quantity=quantity_as_text(quantity),
                value_paisa=line_value,
                cost_paisa=cost,
            )
            for line_id, quantity, line_value, cost in staged
        ],
        business_date=returned.business_date,
    )
