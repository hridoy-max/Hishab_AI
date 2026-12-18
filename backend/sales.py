"""Itemized checkout and the one-way Dhaka sales recording cutover."""

from uuid import UUID

from catalog import get_product, product_view
from inventory import (
    product_quantity,
    quantity_as_text,
    round_half_up,
    stock_pool,
    stock_posting_time,
)
from ledger import (
    LedgerError,
    add_entry,
    business_date_at,
    check_business_date,
    conflict,
    customer_balance,
    customer_history,
    datetime_at,
    get_customer,
    not_found,
    project_customer,
    uses_itemized_sales,
)
from schemas import (
    MAX_BALANCE_PAISA,
    MAX_ENTRY_PAISA,
    SaleChangeSummary,
    SaleLineView,
    SaleRequest,
    SalesModeRequest,
    SalesModeView,
    SaleTenderRequest,
    SaleView,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from table import (
    LedgerEntry,
    SaleChange,
    SaleInvoice,
    SaleLine,
    SalePriceRevisionLine,
    SaleReturnLine,
    SalesModeActivation,
    SaleTender,
    Shop,
)


def activate_sales_mode(
    db: Session, shop_id: UUID, now_us: int, body: SalesModeRequest
) -> SalesModeView:
    if db.get(SalesModeActivation, shop_id) is not None:
        raise conflict(
            "SALES_MODE_ALREADY_SCHEDULED", "পণ্যভিত্তিক বিক্রির শুরুর তারিখ আগে নির্ধারণ করা হয়েছে।"
        )
    if body.expected_version != 1:
        raise conflict("VERSION_CONFLICT", "বিক্রির ধরন আবার যাচাই করুন।")
    if not body.confirmed or body.effective_business_date <= business_date_at(now_us):
        raise LedgerError(
            422, "INVALID_SALES_CUTOVER", "পরবর্তী হিসাবের তারিখ বেছে নিয়ে পরিবর্তন নিশ্চিত করুন।"
        )
    if (
        db.scalar(
            select(LedgerEntry.id)
            .where(
                LedgerEntry.shop_id == shop_id,
                LedgerEntry.kind.in_(("cash_sales", "credit_sale")),
                LedgerEntry.business_date >= body.effective_business_date,
            )
            .limit(1)
        )
        is not None
    ):
        raise conflict("SALES_CUTOVER_CONFLICT", "এই তারিখে আগের বিক্রির হিসাব আছে।")
    activation = SalesModeActivation(
        shop_id=shop_id,
        actor_id=db.get(Shop, shop_id).owner_id,
        effective_business_date=body.effective_business_date,
        activated_at_us=now_us,
    )
    db.add(activation)
    db.flush()
    return SalesModeView(
        mode="legacy",
        effective_business_date=activation.effective_business_date,
        version=activation.version,
        scheduled_at=datetime_at(now_us),
    )


def allocate_discount(subtotals: list[int], discount_paisa: int) -> list[int]:
    gross = sum(subtotals)
    if gross > MAX_ENTRY_PAISA:
        raise conflict("AMOUNT_LIMIT", "বিক্রির মোট পরিমাণ অনুমোদিত সীমা ছাড়িয়েছে।")
    if discount_paisa >= gross:
        raise LedgerError(
            422, "INVALID_SALE_TOTAL", "ছাড় দেওয়ার পর বিক্রির মোট মূল্য শূন্যের বেশি হতে হবে।"
        )
    shares = [divmod(discount_paisa * subtotal, gross) for subtotal in subtotals]
    residual = discount_paisa - sum(share for share, _ in shares)
    ranked = sorted(range(len(shares)), key=lambda index: (-shares[index][1], index))
    extra = set(ranked[:residual])
    return [share + (index in extra) for index, (share, _) in enumerate(shares)]


def price_sale(db: Session, shop_id: UUID, body: SaleRequest) -> tuple[list[SaleLine], int]:
    lines = []
    gross = 0
    for position, item in enumerate(body.items, start=1):
        product = product_view(db, get_product(db, shop_id, item.product_id))
        if product.archived:
            raise conflict("PRODUCT_ARCHIVED", "পণ্যটি আর্কাইভ করা আছে।")
        if product.version != item.expected_product_version:
            raise conflict("PRODUCT_VERSION_CONFLICT", "পণ্যের দাম বা একক বদলেছে। আবার যাচাই করুন।")
        if product.selling_price_paisa is None:
            raise conflict("PRODUCT_PRICE_REQUIRED", "পণ্যের বিক্রয়মূল্য আগে নির্ধারণ করুন।")
        unit, factor, quantity, base_quantity = product_quantity(product, item.unit, item.quantity)
        line_subtotal = round_half_up(base_quantity * product.selling_price_paisa, 1000)
        gross += line_subtotal
        if gross > MAX_ENTRY_PAISA:
            raise conflict("AMOUNT_LIMIT", "বিক্রির মোট পরিমাণ অনুমোদিত সীমা ছাড়িয়েছে।")
        lines.append(
            SaleLine(
                shop_id=shop_id,
                position=position,
                product_id=product.id,
                unit_version=product.unit_version,
                unit=unit,
                quantity_milli=quantity,
                factor_milli=factor,
                base_quantity_milli=base_quantity,
                unit_price_paisa=product.selling_price_paisa,
                gross_paisa=line_subtotal,
            )
        )
    for line, discount in zip(
        lines,
        allocate_discount([line.gross_paisa for line in lines], body.discount_paisa),
        strict=True,
    ):
        line.discount_paisa = discount
        line.net_paisa = line.gross_paisa - line.discount_paisa
    return lines, gross


def value_stock_issues(db: Session, shop_id: UUID, lines: list[SaleLine]) -> None:
    positions = {}
    total_cost = 0
    for line in lines:
        if line.product_id not in positions:
            positions[line.product_id] = stock_pool(db, shop_id, line.product_id)
        cost, unknown = positions[line.product_id].issue(line.base_quantity_milli)
        line.cost_paisa = cost
        line.unknown_quantity_milli = unknown
        total_cost += cost
        if total_cost > MAX_BALANCE_PAISA:
            raise conflict("STOCK_COST_LIMIT", "বিক্রি করা মজুদের মূল্য অনুমোদিত সীমা ছাড়িয়েছে।")


def invoice_lines(db: Session, invoice: SaleInvoice) -> list[SaleLine]:
    return list(
        db.scalars(
            select(SaleLine)
            .where(SaleLine.shop_id == invoice.shop_id, SaleLine.invoice_id == invoice.id)
            .order_by(SaleLine.position)
        )
    )


def invoice_changes(db: Session, invoice: SaleInvoice) -> list[SaleChange]:
    return list(
        db.scalars(
            select(SaleChange)
            .where(SaleChange.shop_id == invoice.shop_id, SaleChange.invoice_id == invoice.id)
            .order_by(SaleChange.version)
        )
    )


def effective_prices(
    db: Session, invoice: SaleInvoice, lines: list[SaleLine], changes: list[SaleChange]
):
    revision = next((change for change in reversed(changes) if change.kind == "adjustment"), None)
    if revision is None:
        return {
            line.id: (line.unit_price_paisa, line.gross_paisa, line.discount_paisa)
            for line in lines
        }
    return {
        line.sale_line_id: (line.unit_price_paisa, line.gross_paisa, line.discount_paisa)
        for line in db.scalars(
            select(SalePriceRevisionLine).where(
                SalePriceRevisionLine.shop_id == invoice.shop_id,
                SalePriceRevisionLine.change_id == revision.id,
            )
        )
    }


def open_invoice_dues(
    db: Session, invoice: SaleInvoice, changes: list[SaleChange]
) -> list[tuple[UUID, int]]:
    ids = {
        change.ledger_entry_id
        for change in changes
        if change.revenue_delta_paisa > change.tender_delta_paisa
    }
    if invoice.due_entry_id is not None:
        ids.add(invoice.due_entry_id)
    if not ids:
        return []
    _, outstanding, _ = project_customer(customer_history(db, invoice.shop_id, invoice.customer_id))
    return [(entry_id, amount) for entry_id, amount in outstanding if entry_id in ids]


def sale_view(db: Session, invoice: SaleInvoice) -> SaleView:
    original = invoice_lines(db, invoice)
    changes = invoice_changes(db, invoice)
    prices = effective_prices(db, invoice, original, changes)
    returned = dict(
        db.execute(
            select(SaleReturnLine.sale_line_id, func.sum(SaleReturnLine.base_quantity_milli))
            .where(
                SaleReturnLine.shop_id == invoice.shop_id, SaleReturnLine.invoice_id == invoice.id
            )
            .group_by(SaleReturnLine.sale_line_id)
        ).all()
    )
    lines = [
        SaleLineView(
            id=line.id,
            product_id=line.product_id,
            unit=line.unit,
            unit_version=line.unit_version,
            quantity=quantity_as_text(line.quantity_milli),
            base_quantity=quantity_as_text(line.base_quantity_milli),
            base_unit_price_paisa=line.unit_price_paisa,
            gross_paisa=line.gross_paisa,
            discount_paisa=line.discount_paisa,
            net_paisa=line.net_paisa,
            cost_paisa=line.cost_paisa,
            unknown_cost_quantity=quantity_as_text(line.unknown_quantity_milli),
            effective_net_paisa=prices[line.id][1] - prices[line.id][2],
            remaining_returnable_quantity=quantity_as_text(
                (line.base_quantity_milli - returned.get(line.id, 0)) * 1000 // line.factor_milli
            ),
        )
        for line in original
    ]
    tenders = [
        SaleTenderRequest(method=tender.method, amount_paisa=tender.amount_paisa)
        for tender in db.scalars(
            select(SaleTender)
            .where(SaleTender.shop_id == invoice.shop_id, SaleTender.invoice_id == invoice.id)
            .order_by(SaleTender.method)
        )
    ]
    remaining = sum(amount for _, amount in open_invoice_dues(db, invoice, changes))
    return SaleView(
        id=invoice.id,
        customer_id=invoice.customer_id,
        due_entry_id=invoice.due_entry_id,
        business_date=invoice.business_date,
        posted_at=datetime_at(invoice.posted_at_us),
        gross_paisa=invoice.gross_paisa,
        discount_paisa=invoice.discount_paisa,
        total_paisa=invoice.total_paisa,
        paid_paisa=invoice.paid_paisa,
        due_paisa=invoice.due_paisa,
        cost_of_goods_paisa=(
            sum(line.cost_paisa for line in lines)
            if all(line.unknown_cost_quantity == "0" for line in lines)
            else None
        ),
        known_cost_of_goods_paisa=sum(line.cost_paisa for line in lines),
        remaining_due_paisa=remaining,
        version=changes[-1].version if changes else 1,
        effective_total_paisa=invoice.total_paisa
        + sum(change.revenue_delta_paisa for change in changes),
        items=lines,
        payment_split=tenders,
        changes=[
            SaleChangeSummary(
                id=change.id,
                kind=change.kind,
                version=change.version,
                actor_id=change.actor_id,
                reason=change.reason,
                revenue_delta_paisa=change.revenue_delta_paisa,
                tender_delta_paisa=change.tender_delta_paisa,
                due_delta_paisa=change.revenue_delta_paisa - change.tender_delta_paisa,
                method=change.method,
                business_date=change.business_date,
                posted_at=datetime_at(change.posted_at_us),
            )
            for change in changes
        ],
    )


def read_sale(db: Session, shop_id: UUID, invoice_id: UUID) -> SaleView:
    invoice = db.get(SaleInvoice, (shop_id, invoice_id))
    if invoice is None:
        raise not_found()
    return sale_view(db, invoice)


def post_sale(db: Session, shop_id: UUID, now_us: int, body: SaleRequest) -> SaleView:
    check_business_date(body.expected_business_date, now_us)
    if not uses_itemized_sales(db, shop_id, body.expected_business_date):
        raise conflict("ITEMIZED_SALES_INACTIVE", "এই তারিখে পণ্যভিত্তিক বিক্রি চালু নেই।")
    lines, gross = price_sale(db, shop_id, body)
    total = gross - body.discount_paisa
    paid = sum(payment.amount_paisa for payment in body.payment_split)
    if paid > total:
        raise conflict("PAYMENT_EXCEEDS_SALE", "পরিশোধের পরিমাণ বিক্রির মূল্যের চেয়ে বেশি।")
    due = total - paid
    customer = get_customer(db, shop_id, body.customer_id) if body.customer_id is not None else None
    if customer is not None and customer.archived:
        raise conflict("CUSTOMER_ARCHIVED", "গ্রাহকটি আর্কাইভ করা আছে।")
    if due and customer is None:
        raise LedgerError(422, "CUSTOMER_REQUIRED", "বাকিতে বিক্রির জন্য গ্রাহক বেছে নিন।")
    if due and customer_balance(db, customer) + due > MAX_BALANCE_PAISA:
        raise conflict("BALANCE_LIMIT", "গ্রাহকের বকেয়া অনুমোদিত সীমা ছাড়িয়েছে।")
    value_stock_issues(db, shop_id, lines)
    occurred = stock_posting_time(db, shop_id, now_us)
    due_entry = (
        add_entry(db, shop_id, now_us, kind="credit_sale", amount=due, customer_id=customer.id)
        if due
        else None
    )
    invoice = SaleInvoice(
        shop_id=shop_id,
        actor_id=db.get(Shop, shop_id).owner_id,
        customer_id=body.customer_id,
        due_entry_id=due_entry.id if due_entry else None,
        gross_paisa=gross,
        discount_paisa=body.discount_paisa,
        total_paisa=total,
        paid_paisa=paid,
        due_paisa=due,
        business_date=body.expected_business_date,
        posted_at_us=now_us,
        occurred_at_us=occurred,
    )
    db.add(invoice)
    db.flush()
    for line in lines:
        line.invoice_id = invoice.id
    db.add_all(lines)
    db.add_all(
        SaleTender(
            shop_id=shop_id,
            invoice_id=invoice.id,
            method=item.method,
            amount_paisa=item.amount_paisa,
        )
        for item in body.payment_split
    )
    db.flush()
    return sale_view(db, invoice)
