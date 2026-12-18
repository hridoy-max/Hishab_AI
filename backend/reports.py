"""Financial reports and export over a verified ledger snapshot."""

import csv
import hashlib
from datetime import date
from io import StringIO
from typing import get_args
from unicodedata import category, normalize
from uuid import UUID

from day_coverage import coverage_view
from ledger import (
    LedgerError,
    business_date_at,
    customer_summary,
    datetime_at,
    entry_view,
    latest_revision,
    uses_itemized_sales,
)
from schemas import CustomerSummary, DailyReport, EntryKind
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from table import (
    CorrectionGroup,
    Customer,
    CustomerWriteoff,
    EntryRevision,
    LedgerEntry,
    SaleChange,
    SaleInvoice,
    SaleLine,
    SaleReturnLine,
)

CSV_COLUMNS = (
    "entry_id",
    "customer_id",
    "kind",
    "business_date",
    "occurred_at",
    "posted_at",
    "original_amount_paisa",
    "amount_paisa",
    "category",
    "note",
    "version",
    "voided",
    "source",
    "source_id",
)


def effective_entries(db: Session, shop_id: UUID, date_from: date, date_to: date):
    rows = db.execute(
        select(
            LedgerEntry,
            EntryRevision,
            func.coalesce(SaleInvoice.id, SaleChange.invoice_id),
            CustomerWriteoff.entry_id,
        )
        .select_from(LedgerEntry)
        .outerjoin(EntryRevision, latest_revision())
        .outerjoin(
            CustomerWriteoff,
            (CustomerWriteoff.shop_id == LedgerEntry.shop_id)
            & (CustomerWriteoff.entry_id == LedgerEntry.id),
        )
        .outerjoin(
            SaleInvoice,
            (SaleInvoice.shop_id == LedgerEntry.shop_id)
            & (SaleInvoice.due_entry_id == LedgerEntry.id),
        )
        .outerjoin(
            SaleChange,
            (SaleChange.shop_id == LedgerEntry.shop_id)
            & (SaleChange.ledger_entry_id == LedgerEntry.id),
        )
        .where(
            LedgerEntry.shop_id == shop_id, LedgerEntry.business_date.between(date_from, date_to)
        )
        .order_by(LedgerEntry.occurred_at_us)
    )
    return (
        (
            entry_view(entry, revision),
            "writeoff" if writeoff_id else ("sale" if sale_id else "manual"),
            writeoff_id or sale_id,
        )
        for entry, revision, sale_id, writeoff_id in rows
    )


def daily_report(db: Session, shop_id: UUID, day: date, now_us: int) -> DailyReport:
    coverage = coverage_view(db, shop_id, day)
    confirmed_complete = coverage.recording_status == "complete"
    counts = dict.fromkeys(get_args(EntryKind), 0)
    totals = dict.fromkeys(counts, 0)
    itemized = uses_itemized_sales(db, shop_id, day)
    new_due = writeoffs = 0
    for entry, source, _source_id in effective_entries(db, shop_id, day, day):
        if not entry.voided and entry.kind == "credit_sale":
            new_due += entry.amount_paisa
        if not entry.voided and source == "writeoff":
            writeoffs += entry.amount_paisa
        if not entry.voided and not (itemized and entry.kind in {"cash_sales", "credit_sale"}):
            counts[entry.kind] += 1
            totals[entry.kind] += entry.amount_paisa
    revision_times = db.scalars(
        select(CorrectionGroup.posted_at_us)
        .select_from(EntryRevision)
        .join(
            LedgerEntry,
            (LedgerEntry.shop_id == EntryRevision.shop_id)
            & (LedgerEntry.id == EntryRevision.entry_id),
        )
        .join(
            CorrectionGroup,
            (CorrectionGroup.shop_id == EntryRevision.shop_id)
            & (CorrectionGroup.id == EntryRevision.group_id),
        )
        .where(EntryRevision.shop_id == shop_id, LedgerEntry.business_date == day)
    )
    cash = totals["cash_sales"] if counts["cash_sales"] else None
    invoice_count = tender = refunded = loss = known_loss = 0
    cogs = known_cogs = complete = None
    sales = (cash or 0) + totals["credit_sale"] if cash is not None or confirmed_complete else None
    if itemized:
        invoices = db.execute(
            select(SaleInvoice.total_paisa, SaleInvoice.paid_paisa).where(
                SaleInvoice.shop_id == shop_id,
                SaleInvoice.business_date == day,
            )
        ).all()
        invoice_count = len(invoices)
        changes = db.execute(
            select(SaleChange.revenue_delta_paisa, SaleChange.tender_delta_paisa).where(
                SaleChange.shop_id == shop_id, SaleChange.business_date == day
            )
        ).all()
        sales = (
            sum(invoice.total_paisa for invoice in invoices)
            + sum(row.revenue_delta_paisa for row in changes)
            if invoices or changes
            else None
        )
        tender = sum(invoice.paid_paisa for invoice in invoices) + sum(
            max(0, row.tender_delta_paisa) for row in changes
        )
        refunded = sum(max(0, -row.tender_delta_paisa) for row in changes)
        if invoices or changes:
            sold = db.execute(
                select(SaleLine.cost_paisa, SaleLine.unknown_quantity_milli)
                .join(
                    SaleInvoice,
                    (SaleInvoice.shop_id == SaleLine.shop_id)
                    & (SaleInvoice.id == SaleLine.invoice_id),
                )
                .where(SaleInvoice.shop_id == shop_id, SaleInvoice.business_date == day)
            ).all()
            returned = db.execute(
                select(
                    SaleReturnLine.cost_paisa,
                    SaleReturnLine.condition,
                    SaleReturnLine.unknown_quantity_milli,
                )
                .join(
                    SaleChange,
                    (SaleChange.shop_id == SaleReturnLine.shop_id)
                    & (SaleChange.id == SaleReturnLine.change_id),
                )
                .where(SaleChange.shop_id == shop_id, SaleChange.business_date == day)
            ).all()
            known_cogs = sum(row.cost_paisa for row in sold) - sum(
                row.cost_paisa for row in returned
            )
            complete = not any(row.unknown_quantity_milli for row in sold + returned)
            cogs = known_cogs if complete else None
            damaged = [row for row in returned if row.condition == "damaged"]
            known_loss = sum(row.cost_paisa for row in damaged)
            loss = known_loss if not any(row.unknown_quantity_milli for row in damaged) else None
        elif confirmed_complete:
            sales = cogs = known_cogs = 0
            complete = True
    return DailyReport(
        date=day,
        mode="itemized" if itemized else "legacy",
        counts_by_kind=counts,
        totals_by_kind_paisa=totals,
        recorded_cash_sales_paisa=cash,
        recorded_sales_paisa=sales,
        recorded_new_due_paisa=new_due,
        recorded_writeoffs_paisa=writeoffs,
        coverage=coverage,
        itemized_sale_count=invoice_count,
        itemized_tender_paisa=tender,
        cost_of_goods_paisa=cogs,
        known_cost_of_goods_paisa=known_cogs,
        cost_of_goods_complete=complete,
        sales_refunded_paisa=refunded,
        damaged_return_loss_paisa=loss,
        known_damaged_return_loss_paisa=known_loss,
        later_revision_count=sum(business_date_at(posted_at) > day for posted_at in revision_times),
        as_of=datetime_at(now_us),
    )


def outstanding_snapshot(db: Session, shop_id: UUID) -> tuple[list[CustomerSummary], int, str]:
    digest = hashlib.sha256()
    items = []
    total = 0
    customers = db.scalars(
        select(Customer).where(Customer.shop_id == shop_id).order_by(Customer.id)
    )
    for customer in customers:
        item = customer_summary(db, customer)
        if item.balance_paisa > 0:
            items.append(item)
            total += item.balance_paisa
            digest.update(item.model_dump_json().encode("utf-8"))
            digest.update(b"\n")
    return items, total, digest.hexdigest()


def spreadsheet_text(value: str | None) -> str:
    if not value:
        return ""
    # Spreadsheet programs can ignore leading spaces, controls, and formatting marks.
    normalized = normalize("NFKC", value)
    prefix = next(
        (char for char in normalized if not char.isspace() and category(char)[0] != "C"), ""
    )
    if prefix in {"=", "+", "-", "@"} or value[0] in "\t\r\n":
        return "'" + value
    return value


def entries_csv(db: Session, shop_id: UUID, date_from: date, date_to: date) -> bytes:
    if not 0 <= (date_to - date_from).days < 31:
        raise LedgerError(422, "INVALID_PERIOD", "রপ্তানির জন্য সর্বোচ্চ ৩১ দিনের সঠিক সীমা দিন।")
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(CSV_COLUMNS)
    for entry, source, source_id in effective_entries(db, shop_id, date_from, date_to):
        writer.writerow(
            (
                entry.id,
                entry.customer_id,
                entry.kind,
                entry.business_date,
                entry.occurred_at.isoformat(),
                entry.posted_at.isoformat(),
                entry.original_amount_paisa,
                entry.amount_paisa,
                entry.category,
                spreadsheet_text(entry.note),
                entry.version,
                str(entry.voided).lower(),
                source,
                source_id,
            )
        )
    return output.getvalue().encode("utf-8-sig")
