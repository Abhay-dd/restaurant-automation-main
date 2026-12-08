"""Overhead and utility bills (blueprint §5.5, §7.6, §11). Scoped to principal.restaurant_id."""
from datetime import date
from uuid import UUID

from sqlalchemy import select

from app.deps import Principal
from app.errors import AppError, not_found
from app.models import Expense
from app.schemas.billing import ExpenseCreate, ExpenseUpdate
from app.services import audit_service
from app.utils.money import amount_to_paise, paise_to_rupees


def expense_out(e: Expense) -> dict:
    return {
        "id": e.id, "category": e.category, "salary_role": e.salary_role, "amount": paise_to_rupees(e.amount_paise),
        "amount_paise": e.amount_paise, "expense_date": e.expense_date, "period_month": e.period_month,
        "note": e.note, "created_at": e.created_at,
    }


def _paise(value) -> int:
    try:
        return amount_to_paise(value)
    except ValueError as exc:
        raise AppError(422, "INVALID_AMOUNT", str(exc)) from None


async def _expense(p: Principal, expense_id: UUID) -> Expense:
    e = await p.session.scalar(
        select(Expense).where(Expense.id == expense_id, Expense.restaurant_id == p.restaurant_id)
    )
    if not e:
        raise not_found("Expense")
    return e


async def list_expenses(p: Principal, start: date | None, end: date | None, category: str | None) -> list[dict]:
    stmt = select(Expense).where(Expense.restaurant_id == p.restaurant_id)
    if start:
        stmt = stmt.where(Expense.expense_date >= start)
    if end:
        stmt = stmt.where(Expense.expense_date <= end)
    if category:
        stmt = stmt.where(Expense.category == category)
    rows = await p.session.scalars(stmt.order_by(Expense.expense_date.desc(), Expense.created_at.desc()).limit(1000))
    return [expense_out(e) for e in rows]


async def create_expense(p: Principal, data: ExpenseCreate) -> dict:
    if (data.category == "salary") != (data.salary_role is not None):
        raise AppError(422, "SALARY_ROLE", "Salary entries need a staff role; other bills must not have one")
    e = Expense(
        restaurant_id=p.restaurant_id, category=data.category, salary_role=data.salary_role,
        amount_paise=_paise(data.amount), expense_date=data.expense_date,
        period_month=data.period_month or data.expense_date.strftime("%Y-%m"), note=data.note,
        created_by=p.user.id,
    )
    p.session.add(e)
    await p.session.commit()
    return expense_out(e)


async def update_expense(p: Principal, expense_id: UUID, data: ExpenseUpdate) -> dict:
    e = await _expense(p, expense_id)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("amount") is not None:
        e.amount_paise = _paise(changes.pop("amount"))
    for key, value in changes.items():
        if value is not None or key == "note":
            setattr(e, key, value)
    await p.session.commit()
    return expense_out(e)


async def delete_expense(p: Principal, expense_id: UUID) -> None:
    e = await _expense(p, expense_id)
    audit_service.record(p.session, actor_id=p.user.id, action="expense.delete", entity="expense", entity_id=e.id,
                         restaurant_id=p.restaurant_id,
                         detail={"category": e.category, "amount": paise_to_rupees(e.amount_paise),
                                 "date": e.expense_date.isoformat()})
    await p.session.delete(e)
    await p.session.commit()
