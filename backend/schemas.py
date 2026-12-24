"""Request/response schemas for implemented HishabAI endpoints."""

import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SecretStr,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)


class HealthStatus(BaseModel):
    status: Literal["ok", "ready", "not_ready"]


class ShopCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    name: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=100)]

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value):
        return validate_display_name(value)


class ShopDetails(BaseModel):
    id: UUID
    name: str
    currency: Literal["BDT"] = "BDT"
    timezone: Literal["Asia/Dhaka"] = "Asia/Dhaka"


class OwnerIdentity(BaseModel):
    user_id: UUID
    shop: ShopDetails | None = None
    capabilities: list[str] = Field(default_factory=list)


class ApiError(BaseModel):
    code: str
    message_bn: str
    request_id: UUID
    entry_ids: list[UUID] | None = None


class ErrorEnvelope(BaseModel):
    error: ApiError


class EmptyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    email: Annotated[str, StringConstraints(strict=True, min_length=3, max_length=254)]

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        # One comparison policy for signup, verification and login. No DNS/network call.
        # ASCII mailbox + IDNA domain; case-insensitive, no provider-specific dot/+ stripping.
        if value != value.strip():
            raise ValueError("Email must not have surrounding whitespace")
        try:
            result = validate_email(value, check_deliverability=False, allow_smtputf8=False)
        except EmailNotValidError:
            raise ValueError("Invalid email address") from None
        return result.ascii_email.lower()


NEW_PASSWORD_MIN_LENGTH = 6
NEW_PASSWORD_MAX_LENGTH = 8
LOGIN_PASSWORD_MAX_LENGTH = 128


class CredentialsRequest(EmailRequest):
    password: SecretStr = Field(
        min_length=NEW_PASSWORD_MIN_LENGTH, max_length=LOGIN_PASSWORD_MAX_LENGTH
    )


class SignupRequest(EmailRequest):
    password: SecretStr = Field(
        min_length=NEW_PASSWORD_MIN_LENGTH, max_length=NEW_PASSWORD_MAX_LENGTH
    )


class VerifyEmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    verification_token: SecretStr = Field(min_length=43, max_length=43)


class SignupAccepted(BaseModel):
    status: Literal["verification_pending"] = "verification_pending"
    message_bn: str = "নতুন নিবন্ধনের জন্য ইমেইলের নির্দেশনা অনুসরণ করুন।"


class EmailVerified(BaseModel):
    status: Literal["verified"] = "verified"


class LoginResponse(BaseModel):
    access_token: str = Field(repr=False)
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    refresh_token: str = Field(repr=False)
    refresh_expires_in: int


class RefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    refresh_token: SecretStr = Field(min_length=43, max_length=43)


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    reset_token: SecretStr = Field(min_length=43, max_length=43)
    new_password: SecretStr = Field(
        min_length=NEW_PASSWORD_MIN_LENGTH, max_length=NEW_PASSWORD_MAX_LENGTH
    )


class RecoveryAccepted(BaseModel):
    status: Literal["recovery_requested"] = "recovery_requested"
    message_bn: str = "যোগ্য অ্যাকাউন্ট থাকলে ইমেইলে নির্দেশনা পাবেন।"


MAX_ENTRY_PAISA = 100_000_000
MAX_BALANCE_PAISA = 2**63 - 1
PositiveAmount = Annotated[int, Field(strict=True, ge=1, le=MAX_ENTRY_PAISA)]
NonnegativeAmount = Annotated[int, Field(strict=True, ge=0, le=MAX_ENTRY_PAISA)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=200)]
Phone = Annotated[str, StringConstraints(pattern=r"^\+?[0-9]{7,15}$")]
EntryKind = Literal[
    "opening",
    "credit_sale",
    "collection",
    "debit_adjustment",
    "credit_adjustment",
    "cash_sales",
    "expense",
]
ExpenseCategory = Literal["transport", "rent", "utilities", "wages", "repairs", "supplies", "other"]


def parse_business_date(value):
    if type(value) is date:
        return value
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Use YYYY-MM-DD")
    return date.fromisoformat(value)


def normalize_name(value):
    return unicodedata.normalize("NFC", value).strip() if isinstance(value, str) else value


def validate_display_name(value):
    if isinstance(value, str) and any(unicodedata.category(char) in {"Cc", "Cs"} for char in value):
        raise ValueError("Invalid name")
    return normalize_name(value)


BusinessDate = Annotated[date, BeforeValidator(parse_business_date)]
Name = Annotated[
    str,
    StringConstraints(strict=True, min_length=1, max_length=100),
    BeforeValidator(validate_display_name),
]


class LedgerInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class CustomerCreate(LedgerInput):
    name: Name
    label: Name | None = None
    phone: Phone | None = None
    opening_due_paisa: NonnegativeAmount = 0
    expected_business_date: BusinessDate | None = None

    @model_validator(mode="after")
    def require_opening_date(self):
        if self.opening_due_paisa and self.expected_business_date is None:
            raise ValueError("Opening requires expected business date")
        return self


class CustomerUpdate(LedgerInput):
    expected_version: Annotated[int, Field(strict=True, ge=1, le=MAX_BALANCE_PAISA)]
    name: Name | None = None
    label: Name | None = None
    phone: Phone | None = None
    archived: StrictBool | None = None

    @model_validator(mode="after")
    def require_changes(self):
        changes = self.model_fields_set - {"expected_version"}
        if not changes or any(
            field in changes and getattr(self, field) is None for field in ("name", "archived")
        ):
            raise ValueError("Provide valid changes")
        return self


class EntryInput(LedgerInput):
    expected_business_date: BusinessDate
    note: Note | None = None


class CustomerPosting(EntryInput):
    kind: Literal["credit_sale", "collection"]
    customer_id: UUID
    amount_paisa: PositiveAmount


class CustomerAdjustment(EntryInput):
    kind: Literal["debit_adjustment", "credit_adjustment"]
    customer_id: UUID
    amount_paisa: PositiveAmount
    note: Reason


class CashSalesPosting(EntryInput):
    kind: Literal["cash_sales"]
    amount_paisa: NonnegativeAmount


class ExpensePosting(EntryInput):
    kind: Literal["expense"]
    amount_paisa: PositiveAmount
    category: ExpenseCategory


EntryCreate = Annotated[
    CustomerPosting | CustomerAdjustment | CashSalesPosting | ExpensePosting,
    Field(discriminator="kind"),
]


class CustomerSummary(BaseModel):
    id: UUID
    name: str
    label: str | None
    phone_last4: str | None
    version: int
    archived: bool
    balance_paisa: int


class CustomerDetail(CustomerSummary):
    phone: str | None


class AllocationView(BaseModel):
    obligation_id: UUID
    amount_paisa: int


class EntryView(BaseModel):
    id: UUID
    customer_id: UUID | None
    kind: EntryKind
    original_amount_paisa: int
    amount_paisa: int
    category: ExpenseCategory | None
    note: str | None
    business_date: date
    occurred_at: datetime
    posted_at: datetime
    version: int = 1
    voided: bool = False
    targeted_allocations: list[AllocationView] | None = Field(default=None, exclude=True)


class EntryReceipt(BaseModel):
    entry: EntryView
    balance_paisa: int | None
    allocations: list[AllocationView]
    as_of: datetime


class EntryState(BaseModel):
    amount_paisa: int
    version: int
    voided: bool


class EntryChange(BaseModel):
    entry_id: UUID
    before: EntryState
    after: EntryState


class AllocationChange(BaseModel):
    source_id: UUID
    before: list[AllocationView]
    after: list[AllocationView]


class BalanceChange(BaseModel):
    customer_id: UUID
    before_paisa: int
    after_paisa: int


class CorrectionImpact(BaseModel):
    entries: list[EntryChange]
    allocations: list[AllocationChange]
    balances: list[BalanceChange]


class RevisionView(BaseModel):
    group_id: UUID
    actor_id: UUID
    reason: str
    posted_at: datetime
    before: EntryState
    after: EntryState


class EntryDetail(BaseModel):
    entry: EntryView
    revisions: list[RevisionView] = Field(default_factory=list)
    source: Literal["manual", "sale", "writeoff"] = "manual"
    source_id: UUID | None = None
    allocations: list[AllocationView]
    original_allocations: list[AllocationView]


ExpectedVersion = Annotated[int, Field(strict=True, ge=1, le=MAX_BALANCE_PAISA)]
ExpectedVersions = Annotated[dict[UUID, ExpectedVersion], Field(min_length=1, max_length=50)]


class CustomerWriteoffRequest(LedgerInput):
    amount_paisa: PositiveAmount
    reason: Reason
    expected_version: ExpectedVersion
    expected_business_date: BusinessDate
    confirmed: StrictBool

    @field_validator("confirmed")
    @classmethod
    def require_confirmation(cls, value):
        if not value:
            raise ValueError("Confirm the debt write-off")
        return value


class CustomerWriteoffReceipt(EntryReceipt):
    group_id: UUID


class RevisionAction(LedgerInput):
    action: Literal["amend", "void"]
    amount_paisa: NonnegativeAmount | None = None

    @model_validator(mode="after")
    def validate_amount(self):
        if (self.action == "amend") != (self.amount_paisa is not None):
            raise ValueError("An amendment requires an amount and a void does not")
        return self


class EntryRevisionRequest(RevisionAction):
    expected_version: ExpectedVersion
    reason: Reason


class PlanAction(RevisionAction):
    entry_id: UUID


class CorrectionPlanRequest(LedgerInput):
    affected_ids: Annotated[list[UUID], Field(min_length=1, max_length=50)]
    actions: Annotated[list[PlanAction], Field(min_length=1, max_length=50)]
    expected_versions: ExpectedVersions
    reason: Reason

    @model_validator(mode="after")
    def validate_targets(self):
        targets = set(self.affected_ids)
        action_ids = {action.entry_id for action in self.actions}
        if (
            len(targets) != len(self.affected_ids)
            or len(action_ids) != len(self.actions)
            or targets != action_ids
            or targets != self.expected_versions.keys()
        ):
            raise ValueError("Each affected entry must have one action and version")
        self.affected_ids.sort()
        self.actions.sort(key=lambda action: action.entry_id)
        return self


class CorrectionCommitRequest(LedgerInput):
    expected_hash: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    expected_versions: ExpectedVersions


class CorrectionPreview(BaseModel):
    plan_id: UUID
    hash: str
    impact: CorrectionImpact


class CorrectionReceipt(BaseModel):
    group_id: UUID
    plan_id: UUID
    impact: CorrectionImpact
    as_of: datetime


Item = TypeVar("Item")


class Page(BaseModel, Generic[Item]):
    items: list[Item]
    next_cursor: str | None
    as_of: datetime


class CustomerLedger(Page[EntryView]):
    customer: CustomerSummary
    balance_paisa: int


OpenStatus = Literal["open", "closed", "unknown"]
RecordingStatus = Literal["complete", "incomplete", "unknown", "not_applicable"]


class ShopDayCoverageRequest(LedgerInput):
    open_status: OpenStatus
    recording_status: RecordingStatus
    expected_version: Annotated[int, Field(strict=True, ge=0, le=MAX_BALANCE_PAISA)]

    @model_validator(mode="after")
    def valid_status_pair(self):
        allowed = {
            "open": {"complete", "incomplete", "unknown"},
            "closed": {"not_applicable"},
            "unknown": {"unknown"},
        }
        if self.recording_status not in allowed[self.open_status]:
            raise ValueError("Recording status must match the shop's open status")
        return self


class ShopDayCoverageView(BaseModel):
    date: date
    open_status: OpenStatus = "unknown"
    recording_status: RecordingStatus = "unknown"
    version: int = 0
    confirmed_at: datetime | None = None


class DailyReport(BaseModel):
    date: date
    mode: Literal["legacy", "itemized"] = "legacy"
    counts_by_kind: dict[EntryKind, int]
    totals_by_kind_paisa: dict[EntryKind, int]
    recorded_cash_sales_paisa: int | None
    recorded_sales_paisa: int | None
    recorded_new_due_paisa: int
    recorded_writeoffs_paisa: int
    coverage: ShopDayCoverageView
    itemized_sale_count: int = 0
    itemized_tender_paisa: int = 0
    cost_of_goods_paisa: int | None = None
    known_cost_of_goods_paisa: int | None = None
    cost_of_goods_complete: bool | None = None
    sales_refunded_paisa: int = 0
    damaged_return_loss_paisa: int | None = 0
    known_damaged_return_loss_paisa: int = 0
    later_revision_count: int
    as_of: datetime


class ProductRecordingCoverage(BaseModel):
    complete_open_days: int = 0
    closed_days: int = 0
    incomplete_open_days: int = 0
    unknown_days: int = 0
    pre_itemized_days: int = 0


class ProductPerformanceReport(BaseModel):
    product_id: UUID
    base_unit: str
    date_from: date
    date_to: date
    recording_coverage: ProductRecordingCoverage
    sold_base_quantity: str
    returned_base_quantity: str
    unknown_sale_cost_quantity: str
    unknown_return_cost_quantity: str
    net_revenue_paisa: int | None
    discount_paisa: int
    returns_paisa: int
    price_adjustments_paisa: int
    cost_of_goods_paisa: int | None
    cost_of_goods_complete: bool | None
    known_cost_of_goods_paisa: int
    known_damaged_return_loss_paisa: int
    damaged_return_loss_paisa: int | None
    gross_profit_paisa: int | None
    gross_margin_basis_points: int | None
    as_of: datetime


class DemandDay(BaseModel):
    date: date
    status: Literal[
        "eligible", "stockout", "unknown_stock", "closed", "incomplete", "unknown", "pre_itemized"
    ]
    stock_exposure: Literal["in_stock", "stockout", "unknown"]
    opening_stock: str | None
    closing_stock: str | None
    observed_sold_quantity: str | None
    eligible_demand_quantity: str | None


class DemandReport(BaseModel):
    product_id: UUID
    base_unit: str
    date_from: date
    date_to: date
    days: list[DemandDay]
    rolling_window_start: date
    rolling_eligible_days: int
    minimum_eligible_days: int
    rolling_mean_daily_quantity: str | None
    baseline_evaluated_days: int
    baseline_mae_quantity: str | None
    as_of: datetime


class ReorderArrival(BaseModel):
    date: date
    quantity: str


class ReorderRecommendation(BaseModel):
    product_id: UUID
    base_unit: str
    status: Literal[
        "ready",
        "settings_required",
        "settings_need_reconfirmation",
        "insufficient_demand_coverage",
        "archived_product",
        "quantity_limit",
    ]
    settings_version: int | None = None
    sellable_quantity: str
    demand_eligible_days: int | None = None
    daily_demand_quantity: str | None = None
    safety_stock_quantity: str | None = None
    minimum_order_quantity: str | None = None
    pack_quantity: str | None = None
    horizon_days: int | None = None
    horizon_end_date: date | None = None
    earliest_new_receipt_date: date | None = None
    inbound: list[ReorderArrival] = Field(default_factory=list)
    undated_inbound_quantity: str = "0"
    overdue_inbound_quantity: str = "0"
    beyond_horizon_quantity: str = "0"
    first_projected_shortage_date: date | None = None
    shortage_before_new_receipt_quantity: str | None = None
    projected_horizon_stock_quantity: str | None = None
    shortfall_quantity: str | None = None
    recommended_order_quantity: str | None = None


class ReorderReport(Page[ReorderRecommendation]):
    business_date: date


NotificationKind = Literal["stockout", "projected_shortage"]
NotificationFilter = Literal["active", "unread", "dismissed", "snoozed", "resolved", "all"]


class NotificationAction(LedgerInput):
    action: Literal["read", "dismiss", "snooze"]
    until: AwareDatetime | None = None
    expected_version: ExpectedVersion

    @field_validator("until", mode="before")
    @classmethod
    def parse_until(cls, value):
        if value is not None and (not isinstance(value, str) or "T" not in value):
            raise ValueError("Use an ISO 8601 datetime with offset")
        return value

    @model_validator(mode="after")
    def check_until(self):
        if (self.action == "snooze") != (self.until is not None):
            raise ValueError("Only snooze requires until")
        return self


class StockNotificationView(BaseModel):
    id: UUID
    product_id: UUID
    kind: NotificationKind
    condition_status: Literal["active", "uncertain", "resolved"]
    version: int
    opened_at: datetime
    last_checked_at: datetime
    resolved_at: datetime | None
    read_at: datetime | None
    dismissed_at: datetime | None
    snoozed_until: datetime | None


class OutstandingReport(Page[CustomerSummary]):
    total_outstanding_paisa: int
    customer_count: int


UnitName = Annotated[
    str,
    StringConstraints(strict=True, min_length=1, max_length=32),
    BeforeValidator(validate_display_name),
]
Sku = Annotated[
    str,
    StringConstraints(strict=True, min_length=1, max_length=64),
    BeforeValidator(validate_display_name),
]
Barcode = Annotated[
    str, StringConstraints(strict=True, min_length=1, max_length=64, pattern=r"^[!-~]+$")
]
QuantityPrecision = Annotated[int, Field(strict=True, ge=0, le=3)]
CatalogPrice = Annotated[int, Field(strict=True, ge=0, le=MAX_BALANCE_PAISA)]


def decimal_quantity(value: str) -> str:
    amount = Decimal(value)
    if not 0 < amount * 1000 <= MAX_BALANCE_PAISA:
        raise ValueError("Quantity must be positive and supported")
    return format(amount.normalize(), "f")


ExactPositiveQuantity = Annotated[
    str,
    StringConstraints(strict=True, pattern=r"^[0-9]{1,16}(\.[0-9]{1,3})?$"),
    AfterValidator(decimal_quantity),
]


class ProductUnitInput(LedgerInput):
    name: UnitName
    base_quantity: ExactPositiveQuantity
    confirmed: StrictBool

    @model_validator(mode="after")
    def require_confirmation(self):
        if not self.confirmed:
            raise ValueError("A unit conversion requires confirmation")
        return self


UnitInputs = Annotated[list[ProductUnitInput], Field(max_length=30)]


class ProductCreate(LedgerInput):
    name: Name
    base_unit: UnitName
    precision: QuantityPrecision
    units: UnitInputs
    sku: Sku | None = None
    barcode: Barcode | None = None
    selling_price_paisa: CatalogPrice | None = None

    @field_validator("units")
    @classmethod
    def sort_units(cls, value):
        return sorted(value, key=lambda unit: unit.name.casefold())


class ProductChanges(LedgerInput):
    name: Name | None = None
    base_unit: UnitName | None = None
    precision: QuantityPrecision | None = None
    units: UnitInputs | None = None
    sku: Sku | None = None
    barcode: Barcode | None = None
    selling_price_paisa: CatalogPrice | None = None
    archived: StrictBool | None = None

    @model_validator(mode="after")
    def require_changes(self):
        if not self.model_fields_set or any(
            field in self.model_fields_set and getattr(self, field) is None
            for field in ("name", "base_unit", "precision", "units", "archived")
        ):
            raise ValueError("Provide valid product changes")
        return self


class ProductUpdate(LedgerInput):
    expected_version: ExpectedVersion
    changed_fields: ProductChanges


class ProductView(BaseModel):
    id: UUID
    name: str
    base_unit: str
    precision: int
    units: list[ProductUnitInput]
    sku: str | None
    barcode: str | None
    selling_price_paisa: int | None
    archived: bool
    version: int
    unit_version: int


ReorderDays = Annotated[int, Field(strict=True, ge=0, le=366)]
ReorderNonnegativeQuantity = ExactPositiveQuantity | Literal["0", "0.0", "0.00", "0.000"]


class ReorderSettingsRequest(LedgerInput):
    expected_version: Annotated[int, Field(strict=True, ge=0, le=MAX_BALANCE_PAISA)]
    expected_unit_version: ExpectedVersion
    lead_time_days: ReorderDays
    target_cover_days: ReorderDays
    review_interval_days: ReorderDays
    safety_stock: ReorderNonnegativeQuantity
    minimum_order_quantity: ReorderNonnegativeQuantity
    pack_quantity: ExactPositiveQuantity


class ReorderSettingsView(BaseModel):
    product_id: UUID
    version: int
    unit_version: int
    base_unit: str
    needs_reconfirmation: bool
    lead_time_days: int
    target_cover_days: int
    review_interval_days: int
    safety_stock: str
    minimum_order_quantity: str
    pack_quantity: str
    updated_at: datetime


class ProductDetail(ProductView):
    reorder_settings: ReorderSettingsView | None = None


class SupplierCreate(LedgerInput):
    name: Name
    label: Name | None = None
    phone: Phone | None = None
    terms: Note | None = None
    lead_time_days: Annotated[int, Field(strict=True, ge=0, le=2**31 - 1)] | None = None


class SupplierView(SupplierCreate):
    id: UUID


PurchaseCost = Annotated[int, Field(strict=True, ge=0, le=MAX_BALANCE_PAISA)]
PaymentAmount = Annotated[int, Field(strict=True, ge=1, le=MAX_BALANCE_PAISA)]
PaymentMethod = Literal["cash", "bkash", "nagad", "bank"]


class PurchaseItemRequest(LedgerInput):
    product_id: UUID
    unit_version: ExpectedVersion
    unit: UnitName
    quantity: ExactPositiveQuantity
    estimated_cost_paisa: PurchaseCost | None = None


class PurchaseOrderRequest(LedgerInput):
    supplier_id: UUID
    items: Annotated[list[PurchaseItemRequest], Field(min_length=1, max_length=25)]
    expected_receipt_date: BusinessDate | None = None


class PurchaseLineView(BaseModel):
    id: UUID
    product_id: UUID
    unit: str
    unit_version: int
    quantity: str
    base_quantity: str
    remaining_base_quantity: str
    estimated_cost_paisa: int | None


class PurchaseOrderView(BaseModel):
    id: UUID
    supplier_id: UUID
    expected_receipt_date: date | None
    version: int
    status: Literal["open", "partially_received", "received"]
    items: list[PurchaseLineView]


class ReceivedItemRequest(LedgerInput):
    order_line_id: UUID | None = None
    invoice_line: Name | None = None
    quantity: ExactPositiveQuantity | None = None
    cost_paisa: PurchaseCost | None = None
    confirmed: StrictBool = False
    invoice_line_complete: StrictBool = False
    review_id: UUID | None = None
    description: Note | None = None


class PurchaseReceiveRequest(LedgerInput):
    expected_version: ExpectedVersion
    expected_business_date: BusinessDate
    invoice_ref: Name | None = None
    charges_reconciled: StrictBool = False
    items: Annotated[list[ReceivedItemRequest], Field(min_length=1, max_length=25)]

    @model_validator(mode="after")
    def unique_invoice_lines(self):
        lines = [
            item.invoice_line.casefold() for item in self.items if item.invoice_line is not None
        ]
        if len(set(lines)) != len(lines):
            raise ValueError("Each invoice line can appear once")
        return self


class ReceivedLineView(BaseModel):
    movement_id: UUID
    product_id: UUID
    order_line_id: UUID
    invoice_line: str
    base_quantity: str
    cost_paisa: int


class PendingReceiptLine(BaseModel):
    review_id: UUID
    reason: str
    candidate: ReceivedItemRequest


class PurchaseReceiptView(BaseModel):
    receipt_id: UUID
    receipt_version: int = 1
    order: PurchaseOrderView
    invoice_ref: str | None
    business_date: date
    posted_lines: list[ReceivedLineView]
    pending_lines: list[PendingReceiptLine]
    receipt_payable_paisa: int
    supplier_payable_paisa: int


class PurchaseOrderSummary(BaseModel):
    id: UUID
    supplier_id: UUID
    supplier_name: str
    expected_receipt_date: date | None
    created_at: datetime
    version: int
    status: Literal["open", "partially_received", "received"]


class OpenReceivingReview(PendingReceiptLine):
    invoice_ref: str | None


class LatestPurchaseReceipt(BaseModel):
    receipt_id: UUID
    invoice_ref: str | None
    business_date: date
    posted_line_count: int
    receipt_cost_paisa: int


class PurchaseOrderDetail(PurchaseOrderView):
    supplier_name: str
    product_names: dict[UUID, str]
    pending_reviews: list[OpenReceivingReview]
    next_review_cursor: str | None
    latest_receipt: LatestPurchaseReceipt | None
    as_of: datetime


class SupplierAllocationInput(LedgerInput):
    receipt_id: UUID
    amount_paisa: PaymentAmount


class SupplierPaymentRequest(LedgerInput):
    supplier_id: UUID
    amount_paisa: PaymentAmount
    method: PaymentMethod
    allocations: Annotated[list[SupplierAllocationInput], Field(min_length=1, max_length=25)]
    expected_business_date: BusinessDate

    @model_validator(mode="after")
    def check_allocations(self):
        if len({item.receipt_id for item in self.allocations}) != len(self.allocations):
            raise ValueError("Each receipt can appear once")
        if sum(item.amount_paisa for item in self.allocations) != self.amount_paisa:
            raise ValueError("Allocations must match the payment total")
        self.allocations.sort(key=lambda item: item.receipt_id)
        return self


class SupplierPaymentReceipt(BaseModel):
    payment_id: UUID
    supplier_id: UUID
    amount_paisa: int
    method: PaymentMethod
    allocations: list[SupplierAllocationInput]
    payable_paisa: int
    as_of: datetime


class SupplierLedgerItem(BaseModel):
    id: UUID
    kind: Literal["receipt", "payment", "return"]
    amount_paisa: int
    remaining_paisa: int | None
    invoice_ref: str | None
    method: PaymentMethod | None
    business_date: date
    occurred_at: datetime
    version: int | None = None
    payable_credit_paisa: int | None = None
    refund_paisa: int | None = None
    valuation_variance_paisa: int | None = None
    source_receipt_id: UUID | None = None


class SupplierLedger(Page[SupplierLedgerItem]):
    payable_paisa: int


class SalesModeRequest(LedgerInput):
    effective_business_date: BusinessDate
    expected_version: ExpectedVersion
    confirmed: StrictBool


class SalesModeView(BaseModel):
    mode: Literal["legacy", "itemized"]
    effective_business_date: date
    version: int
    scheduled_at: datetime


class SaleItemRequest(LedgerInput):
    product_id: UUID
    expected_product_version: ExpectedVersion
    unit: UnitName
    quantity: ExactPositiveQuantity


class SaleTenderRequest(LedgerInput):
    method: PaymentMethod
    amount_paisa: PositiveAmount


class SaleRequest(LedgerInput):
    items: Annotated[list[SaleItemRequest], Field(min_length=1, max_length=25)]
    discount_paisa: NonnegativeAmount = 0
    customer_id: UUID | None = None
    payment_split: Annotated[list[SaleTenderRequest], Field(max_length=4)]
    expected_business_date: BusinessDate

    @field_validator("payment_split")
    @classmethod
    def unique_methods(cls, items):
        if len({item.method for item in items}) != len(items):
            raise ValueError("Each payment method may appear once")
        return sorted(items, key=lambda item: item.method)


class SaleLineView(BaseModel):
    id: UUID
    product_id: UUID
    unit: str
    unit_version: int
    quantity: str
    base_quantity: str
    base_unit_price_paisa: int
    gross_paisa: int
    discount_paisa: int
    net_paisa: int
    cost_paisa: int
    unknown_cost_quantity: str = "0"
    effective_net_paisa: int
    remaining_returnable_quantity: str


class SaleChangeSummary(BaseModel):
    id: UUID
    kind: Literal["return", "adjustment"]
    version: int
    actor_id: UUID
    reason: str
    revenue_delta_paisa: int
    tender_delta_paisa: int
    due_delta_paisa: int
    method: PaymentMethod | None
    business_date: date
    posted_at: datetime


class SaleView(BaseModel):
    id: UUID
    customer_id: UUID | None
    due_entry_id: UUID | None
    business_date: date
    posted_at: datetime
    gross_paisa: int
    discount_paisa: int
    total_paisa: int
    paid_paisa: int
    due_paisa: int
    cost_of_goods_paisa: int | None
    known_cost_of_goods_paisa: int
    remaining_due_paisa: int
    version: int
    effective_total_paisa: int
    items: list[SaleLineView]
    payment_split: list[SaleTenderRequest]
    changes: list[SaleChangeSummary]


class ConfirmedMovement(LedgerInput):
    method: PaymentMethod
    amount_paisa: PaymentAmount
    confirmed: StrictBool


class SourceChangeRequest(LedgerInput):
    expected_version: ExpectedVersion
    expected_business_date: BusinessDate
    reason: Reason
    refund: ConfirmedMovement | None = None


class SaleReturnItem(LedgerInput):
    original_line_id: UUID
    quantity: ExactPositiveQuantity
    condition: Literal["sellable", "damaged"]


class SaleReturnRequest(SourceChangeRequest):
    lines: Annotated[list[SaleReturnItem], Field(min_length=1, max_length=25)]


class SalePriceChange(LedgerInput):
    original_line_id: UUID
    base_unit_price_paisa: CatalogPrice


class SaleInvoiceChanges(LedgerInput):
    prices: Annotated[list[SalePriceChange], Field(max_length=25)] = Field(default_factory=list)
    discount_paisa: NonnegativeAmount | None = None


class SaleAdjustmentRequest(SourceChangeRequest):
    changes: SaleInvoiceChanges
    payment: ConfirmedMovement | None = None


class SupplierReturnItem(LedgerInput):
    original_line_id: UUID
    quantity: ExactPositiveQuantity


class SupplierReturnRequest(SourceChangeRequest):
    lines: Annotated[list[SupplierReturnItem], Field(min_length=1, max_length=25)]


class ReturnLineView(BaseModel):
    original_line_id: UUID
    base_quantity: str
    value_paisa: int
    cost_paisa: int
    unknown_cost_quantity: str = "0"
    condition: Literal["sellable", "damaged"] | None = None


class SaleChangeReceipt(BaseModel):
    change_id: UUID
    sale: SaleView
    revenue_delta_paisa: int
    tender_delta_paisa: int
    due_delta_paisa: int
    damaged_loss_paisa: int | None = 0
    known_damaged_loss_paisa: int = 0
    lines: list[ReturnLineView] = Field(default_factory=list)
    business_date: date


class SupplierReturnReceipt(BaseModel):
    return_id: UUID
    receipt_id: UUID
    version: int
    payable_credit_paisa: int
    refund_paisa: int
    valuation_variance_paisa: int
    payable_paisa: int
    lines: list[ReturnLineView]
    business_date: date


class InventoryAdjustmentRequest(LedgerInput):
    product_id: UUID
    kind: Literal["opening", "count", "damage"]
    quantity: ExactPositiveQuantity | Literal["0", "0.0", "0.00", "0.000"]
    unit: UnitName
    unit_version: ExpectedVersion
    value_paisa: PurchaseCost | None = None
    reason: Reason
    expected_version: Annotated[int, Field(strict=True, ge=0, le=MAX_BALANCE_PAISA)]
    expected_business_date: BusinessDate

    @field_validator("quantity")
    @classmethod
    def canonical_zero(cls, value: str) -> str:
        return value if Decimal(value) else "0"


class InventoryItem(BaseModel):
    product_id: UUID
    name: str
    base_unit: str
    unit_version: int
    archived: bool
    stock_version: int
    sellable_quantity: str
    known_cost_quantity: str
    unknown_cost_quantity: str
    known_carrying_value_paisa: int
    carrying_value_paisa: int | None
    open_order_quantity: str


class StockMovementView(BaseModel):
    source_id: UUID
    line_id: UUID
    kind: Literal[
        "purchase_receipt",
        "sale",
        "sale_return",
        "damaged_return",
        "supplier_return",
        "opening",
        "count",
        "damage",
    ]
    business_date: date
    occurred_at: datetime
    quantity_delta: str
    known_value_delta_paisa: int
    unknown_cost_quantity_delta: str
    known_loss_paisa: int
    unknown_loss_quantity: str
    reason: str | None


class InventoryAdjustmentReceipt(BaseModel):
    adjustment_id: UUID
    inventory: InventoryItem
    movement: StockMovementView


class EvidencePeriod(LedgerInput):
    date_from: BusinessDate
    date_to: BusinessDate

    @model_validator(mode="after")
    def ordered_dates(self):
        if self.date_from > self.date_to:
            raise ValueError("Source period is inverted")
        return self


class MigrationSessionRequest(LedgerInput):
    purpose: Reason
    currency: Literal["BDT"]
    source_period: EvidencePeriod


class EvidenceFileView(BaseModel):
    id: UUID
    filename: str
    label: str | None
    format: Literal["pdf", "png", "jpeg", "csv", "xlsx"]
    size_bytes: int
    sha256: str
    created_at: datetime
    duplicate: bool = False


class MigrationSessionView(BaseModel):
    id: UUID
    purpose: str
    currency: Literal["BDT"] = "BDT"
    source_period: EvidencePeriod
    status: Literal[
        "staging", "extracting", "review_ready", "needs_ocr", "partial", "failed", "canceled"
    ] = "staging"
    version: int = 1
    jobs: list["ExtractionJobView"] = Field(default_factory=list)
    canceled_at: datetime | None = None
    cancellation_reason: str | None = None
    created_at: datetime
    file_count: int
    total_bytes: int
    files: list[EvidenceFileView]


class EvidenceUploadMetadata(LedgerInput):
    label: Name | None = None


class AnalyzeEvidenceRequest(LedgerInput):
    file_ids: Annotated[list[UUID], Field(min_length=1, max_length=25)]
    parser_version: Literal["local-v1"] = "local-v1"

    @field_validator("file_ids")
    @classmethod
    def unique_files(cls, values):
        if len(set(values)) != len(values):
            raise ValueError("Select each file once")
        return sorted(values)


class CancelExtractionRequest(LedgerInput):
    expected_version: ExpectedVersion
    reason: Reason


class ExtractionTaskView(BaseModel):
    file_id: UUID
    status: Literal["queued", "running", "succeeded", "needs_ocr", "failed", "canceled"]
    attempts: int
    record_count: int
    ocr_pages: list[int]
    error_code: str | None


class ExtractionJobView(BaseModel):
    id: UUID
    parser_version: str
    status: Literal["queued", "running", "succeeded", "needs_ocr", "partial", "failed", "canceled"]
    created_at: datetime
    files: list[ExtractionTaskView]


RecordId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}:[1-9][0-9]{0,5}$")]


class LedgerImportCandidate(LedgerInput):
    customer_id: UUID
    mapping_version: ExpectedVersion
    business_date: BusinessDate
    kind: Literal["opening", "credit_sale", "collection", "debit_adjustment", "credit_adjustment"]
    amount_paisa: PositiveAmount


class RecordCorrection(LedgerInput):
    expected_version: ExpectedVersion
    corrected_fields: LedgerImportCandidate
    reason: Reason


class RecordVersion(LedgerInput):
    record_id: RecordId
    expected_version: ExpectedVersion


class RecordDecision(LedgerInput):
    records: Annotated[list[RecordVersion], Field(min_length=1, max_length=50)]
    decision: Literal["eligible", "archive"]
    reason: Reason

    @field_validator("records")
    @classmethod
    def unique_records(cls, records):
        if len({record.record_id for record in records}) != len(records):
            raise ValueError("Select each record once")
        return records


class RecordReviewView(BaseModel):
    record_id: RecordId
    version: int = 1
    status: Literal["unreviewed", "eligible", "archived"] = "unreviewed"
    candidate: LedgerImportCandidate | None = None


class ExtractedEvidenceView(RecordReviewView):
    job_id: UUID
    file_id: UUID
    ordinal: int
    parser_version: str
    locator: dict
    raw: dict


class OpeningEvidenceGroup(LedgerInput):
    records: Annotated[list[RecordVersion], Field(min_length=1, max_length=50)]


class OpeningImportPreview(LedgerInput):
    expected_session_version: ExpectedVersion
    cutover_mode: Literal["opening_only"]
    cutover_business_date: BusinessDate
    source_coverage_confirmed: StrictBool
    decisions: Annotated[list[OpeningEvidenceGroup], Field(min_length=1, max_length=50)]

    @model_validator(mode="after")
    def canonical_groups(self):
        if not self.source_coverage_confirmed:
            raise ValueError("Confirm source coverage")
        ids = [record.record_id for group in self.decisions for record in group.records]
        if len(ids) > 50 or len(set(ids)) != len(ids):
            raise ValueError("Select at most 50 distinct records")
        for group in self.decisions:
            group.records.sort(key=lambda record: record.record_id)
        self.decisions.sort(key=lambda group: group.records[0].record_id)
        return self


class OpeningImportEffect(BaseModel):
    customer_id: UUID
    customer_version: int
    business_date: date
    kind: Literal["opening"] = "opening"
    amount_paisa: PositiveAmount
    record_ids: list[RecordId]


class OpeningImportException(BaseModel):
    code: Literal[
        "REPLAY_REQUIRED",
        "OPENING_DATE_MISMATCH",
        "EVIDENCE_DISAGREES",
        "INCOMPLETE_EXTRACTION",
        "DUPLICATE_CUSTOMER_OPENING",
        "CUSTOMER_HAS_LEDGER_HISTORY",
    ]
    record_ids: list[RecordId]


class OpeningImportPlanView(BaseModel):
    plan_id: UUID
    hash: str
    cutover_business_date: date
    status: Literal["ready", "blocked"]
    total_opening_paisa: int
    effects: list[OpeningImportEffect]
    exceptions: list[OpeningImportException]


class OpeningPlanApprovalRequest(LedgerInput):
    expected_hash: Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")]
    confirmed: StrictBool

    @field_validator("confirmed")
    @classmethod
    def require_confirmation(cls, value):
        if not value:
            raise ValueError("Confirm the import plan")
        return value


class OpeningPlanApprovalView(BaseModel):
    plan_id: UUID
    hash: str
    approved_at: datetime
    status: Literal["approved"] = "approved"


class OpeningImportCommit(LedgerInput):
    plan_id: UUID
    approved_hash: Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")]


class OpeningBatchView(BaseModel):
    customer_id: UUID
    status: Literal["queued", "posted", "failed", "canceled"]
    entry_id: UUID | None
    error_code: str | None


class OpeningImportExecutionView(BaseModel):
    plan_id: UUID
    batches: list[OpeningBatchView]


class ImportEvidenceRef(BaseModel):
    record_id: RecordId
    version: int
    file_id: UUID


class OpeningReconciliationRow(BaseModel):
    customer_id: UUID
    status: Literal["planned", "approved", "queued", "posted", "failed", "canceled"]
    planned_amount_paisa: int
    entry_id: UUID | None = None
    posted_amount_paisa: int | None = None
    effective_amount_paisa: int | None = None
    error_code: str | None = None
    evidence: list[ImportEvidenceRef]


class OpeningPlanReconciliation(BaseModel):
    plan_id: UUID
    hash: str
    cutover_business_date: date
    preview_status: Literal["ready", "blocked"]
    approved_at: datetime | None
    planned_total_paisa: int
    approved_total_paisa: int | None
    posted_total_paisa: int
    effective_total_paisa: int
    approved_minus_posted_paisa: int | None
    openings: list[OpeningReconciliationRow]
    exceptions: list[OpeningImportException]


class ImportReconciliationReport(Page[OpeningPlanReconciliation]):
    session_id: UUID
    canceled: bool
    unreviewed_record_count: int
    eligible_record_count: int
    archived_record_count: int
    posted_batch_count: int
    posted_total_paisa: int
    effective_total_paisa: int


AssistantIntent = Literal[
    "daily_sales",
    "new_due",
    "collections",
    "expenses",
    "outstanding",
    "customer_balance",
    "supplier_balance",
    "stock",
    "product_performance",
    "demand",
    "reorder",
    "migration_status",
]


class AssistantQuery(LedgerInput):
    question: Annotated[
        str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=300)
    ]
    customer_id: UUID | None = None
    supplier_id: UUID | None = None
    product_id: UUID | None = None
    session_id: UUID | None = None
    period: EvidencePeriod | None = None

    @model_validator(mode="after")
    def only_one_selection(self):
        if (
            sum(
                value is not None
                for value in (self.customer_id, self.supplier_id, self.product_id, self.session_id)
            )
            > 1
        ):
            raise ValueError("Select only one entity")
        return self


class AssistantMetric(BaseModel):
    key: str
    unit: Literal["paisa", "base_unit", "count", "status"]
    value: int | str | None


class AssistantSource(BaseModel):
    path: str
    params: dict[str, str] = Field(default_factory=dict)


class AssistantAnswer(BaseModel):
    kind: Literal["answer"] = "answer"
    intent: AssistantIntent
    metrics: list[AssistantMetric]
    source: AssistantSource
    as_of: datetime
    version: int | None = None
    base_unit: str | None = None


class AssistantChoice(BaseModel):
    id: UUID
    name: str
    label: str | None = None


class AssistantClarify(BaseModel):
    kind: Literal["clarify"] = "clarify"
    reason: Literal[
        "unsupported_intent",
        "ambiguous_intent",
        "period_required",
        "entity_required",
        "entity_mismatch",
    ]
    message_bn: str
    entity: Literal["customer", "supplier", "product", "session"] | None = None
    choices: list[AssistantChoice] = Field(default_factory=list)


class AccountExportRequest(LedgerInput):
    scope: Literal["own_shop"]
    confirmed: StrictBool

    @field_validator("confirmed")
    @classmethod
    def require_confirmation(cls, value):
        if not value:
            raise ValueError("Confirm the private export")
        return value


class AccountExportView(BaseModel):
    id: UUID
    status: Literal["queued", "running", "ready", "failed", "expired"]
    requested_at: datetime
    completed_at: datetime | None
    expires_at: datetime | None
    error_code: str | None
    size_bytes: int | None = None
    sha256: str | None = None


PrivacyRequestType = Literal["access", "correction", "erasure"]
PrivacyRequestDetails = Annotated[
    str,
    StringConstraints(strict=True, min_length=1, max_length=500),
    BeforeValidator(validate_display_name),
]


class PrivacyRequestInput(LedgerInput):
    request_type: PrivacyRequestType
    details: PrivacyRequestDetails | None = None


class PrivacyRequestReceipt(BaseModel):
    case_id: UUID
    request_type: PrivacyRequestType
    status: Literal["pending_review"] = "pending_review"
    submitted_at: datetime
