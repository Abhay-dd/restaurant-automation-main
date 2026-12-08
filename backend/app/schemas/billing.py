from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, StrictBool

from app.schemas.common import Out, Strict

SalaryRole = Literal["waiter", "kitchen", "cashier", "manager", "other"]
ExpenseCategory = Literal["salary", "electricity", "water", "rent", "other"]


# ---------- bills (sales) ----------

class BillItemIn(Strict):
    dish_id: UUID
    portion: Literal["quarter", "half", "full"] = "full"
    quantity: int = Field(gt=0, le=100)
    note: str | None = Field(default=None, max_length=200)


class BillCreate(Strict):
    """The server sets every price (hard rule 2): only order ids, dish ids, portions and quantities come in.
    `order_ids`: the table's Ready/Served orders (POS pre-fill). `items`: extra dishes billed directly."""

    order_ids: list[UUID] = Field(default_factory=list, max_length=50)
    items: list[BillItemIn] = Field(default_factory=list, max_length=100)
    payment_mode: Literal["cash", "upi", "card"]
    table_id: UUID | None = None
    discount: Decimal = Field(default=Decimal(0), ge=0, le=1_000_000, description="rupees; manager only")
    customer_phone: str | None = None
    customer_name: str | None = Field(default=None, max_length=120)
    whatsapp_consent: StrictBool = False  # never pre-ticked in the UI (§7.4)
    idempotency_key: str = Field(min_length=8, max_length=64)


class BillVoid(Strict):
    reason: str = Field(min_length=3, max_length=200)


class BillLineOut(Out):
    dish_id: UUID | None
    name: str
    portion: str = "full"
    unit_price: str
    quantity: int
    line_total: str
    note: str | None


class BillOut(Out):
    id: UUID
    number: int
    financial_year: str
    bill_no: str  # "2026-27/42"
    table_label: str | None
    subtotal: str
    discount: str
    tax: str | None
    total: str
    total_paise: int
    payment_mode: str
    customer_phone: str | None
    customer_name: str | None
    voided: bool
    void_reason: str | None
    created_at: datetime
    lines: list[BillLineOut]
    public_url: str | None = None  # the bill page the WhatsApp message links to
    pdf_url: str | None = None
    whatsapp_status: str | None = None  # sent | failed | skipped | queued; None = no phone
    whatsapp_error: str | None = None


class WhatsAppResult(Out):
    status: str
    error: str | None


class ShiftTotals(Out):
    date: date
    bills: int
    total: str
    by_mode: dict[str, str]


# ---------- CRM ----------

class CustomerOut(Out):
    id: UUID
    phone: str
    name: str | None
    first_visit: datetime | None
    last_visit: datetime | None
    visit_count: int
    visits_30d: int
    total_spend: str
    segment: str
    whatsapp_opt_in: bool


class ConsentChange(Strict):
    opt_in: StrictBool
    wording_shown: str = Field(min_length=5, max_length=300)


# ---------- expenses (overhead bills) ----------

class ExpenseCreate(Strict):
    category: ExpenseCategory
    salary_role: SalaryRole | None = Field(default=None, description="required for salary, else empty")
    amount: Decimal = Field(gt=0, le=100_000_000, description="rupees")
    expense_date: date
    period_month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
                                     description="month covered, YYYY-MM; defaults to the expense date's month")
    note: str | None = Field(default=None, max_length=200)


class ExpenseUpdate(Strict):
    amount: Decimal | None = Field(default=None, gt=0, le=100_000_000)
    expense_date: date | None = None
    period_month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    note: str | None = Field(default=None, max_length=200)


class ExpenseOut(Out):
    id: UUID
    category: str
    salary_role: str | None
    amount: str
    amount_paise: int
    expense_date: date
    period_month: str
    note: str | None
    created_at: datetime
