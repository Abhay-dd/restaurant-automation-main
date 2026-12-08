"""Bills (blueprint §5.3, §6.5), CRM customers (§5.5, §10) and expenses (§5.5, §11)."""
import secrets
import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Timestamps, UUIDPk, utcnow

PAYMENT_MODES = ("cash", "upi", "card")
EXPENSE_CATEGORIES = ("salary", "electricity", "water", "rent", "other")
UTILITY_CATEGORIES = ("electricity", "water")
SALARY_ROLES = ("waiter", "kitchen", "cashier", "manager", "other")


class BillCounter(Base):
    """Next bill number per restaurant per financial year; locked FOR UPDATE while billing (hard rule 5)."""

    __tablename__ = "bill_counters"

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"), primary_key=True)
    financial_year: Mapped[str] = mapped_column(String(7), primary_key=True)  # "2026-27"
    last_number: Mapped[int] = mapped_column(default=0)


class Customer(UUIDPk, Timestamps, Base):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("restaurant_id", "phone", name="uq_customer_restaurant_phone"),)

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"), index=True)
    phone: Mapped[str] = mapped_column(String(10))
    name: Mapped[str | None] = mapped_column(String(120))
    first_visit: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_visit: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    visit_count: Mapped[int] = mapped_column(default=0)
    total_spend_paise: Mapped[int] = mapped_column(BigInteger, default=0)
    whatsapp_opt_in: Mapped[bool] = mapped_column(default=False)
    # loyalty (Module 4): stored tier, used to detect advancement; reward throttle
    loyalty_tier: Mapped[str] = mapped_column(String(10), default="member")
    tier_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    loyalty_reward_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    flagged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # data hygiene sweep


class ConsentEvent(UUIDPk, Base):
    __tablename__ = "consent_events"

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"), index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(10))  # granted | withdrawn
    wording_shown: Mapped[str] = mapped_column(String(300))
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    bill_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("bills.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Bill(UUIDPk, Base):
    __tablename__ = "bills"
    __table_args__ = (
        UniqueConstraint("restaurant_id", "financial_year", "number", name="uq_bill_number"),
        UniqueConstraint("restaurant_id", "idempotency_key", name="uq_bill_idempotency"),
        Index("ix_bills_restaurant_created", "restaurant_id", "created_at"),
    )

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"))
    financial_year: Mapped[str] = mapped_column(String(7))
    number: Mapped[int]
    table_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("dining_tables.id"))
    subtotal_paise: Mapped[int]
    discount_paise: Mapped[int] = mapped_column(default=0)
    tax_paise: Mapped[int | None]  # GST undecided (hard rule 12)
    gstin: Mapped[str | None] = mapped_column(String(15))
    total_paise: Mapped[int]
    payment_mode: Mapped[str] = mapped_column(String(10))
    customer_phone: Mapped[str | None] = mapped_column(String(10))
    customer_name: Mapped[str | None] = mapped_column(String(120))
    customer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"))
    crm_applied: Mapped[bool] = mapped_column(default=False)
    voided: Mapped[bool] = mapped_column(default=False)
    void_reason: Mapped[str | None] = mapped_column(String(200))
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    voided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    idempotency_key: Mapped[str] = mapped_column(String(64))
    public_token: Mapped[str] = mapped_column(String(32), unique=True, default=lambda: secrets.token_urlsafe(16))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    lines: Mapped[list["BillLine"]] = relationship(lazy="selectin", order_by="BillLine.position")


class BillLine(UUIDPk, Base):
    """Dish name and price are COPIED at billing time (hard rule 3)."""

    __tablename__ = "bill_lines"

    bill_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("bills.id", ondelete="CASCADE"), index=True)
    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"))
    dish_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("dishes.id", ondelete="SET NULL"))
    position: Mapped[int] = mapped_column(default=0)
    name: Mapped[str] = mapped_column(String(120))
    portion: Mapped[str] = mapped_column(String(8), default="full")
    unit_price_paise: Mapped[int]
    quantity: Mapped[int]
    line_total_paise: Mapped[int]
    note: Mapped[str | None] = mapped_column(String(200))


class Expense(UUIDPk, Timestamps, Base):
    """Overhead and utilities (blueprint §11). Salary entries carry the staff role they pay for."""

    __tablename__ = "expenses"
    __table_args__ = (Index("ix_expenses_restaurant_date", "restaurant_id", "expense_date"),)

    restaurant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurants.id"))
    category: Mapped[str] = mapped_column(String(12))
    salary_role: Mapped[str | None] = mapped_column(String(10))
    amount_paise: Mapped[int]
    expense_date: Mapped[date] = mapped_column(Date)
    period_month: Mapped[str] = mapped_column(String(7))  # "2026-12": the month this bill or salary covers
    note: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
