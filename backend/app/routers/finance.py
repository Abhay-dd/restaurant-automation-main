from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends

from app.deps import Principal, require_roles
from app.models import Role
from app.schemas.billing import ConsentChange, CustomerOut, ExpenseCreate, ExpenseOut, ExpenseUpdate
from app.services import crm_service, dashboard_service, expense_service
from app.utils.time import today_ist

router = APIRouter(tags=["finance"])
admins = require_roles(Role.owner, Role.manager)
manager = require_roles(Role.manager)


# ---------- expenses: overhead and utility bills (Owner and Manager R C U D) ----------

@router.get("/expenses", response_model=list[ExpenseOut])
async def list_expenses(
    start: date | None = None, end: date | None = None, category: str | None = None,
    p: Principal = Depends(admins),
):
    return await expense_service.list_expenses(p, start, end, category)


@router.post("/expenses", response_model=ExpenseOut, status_code=201)
async def create_expense(data: ExpenseCreate, p: Principal = Depends(admins)):
    return await expense_service.create_expense(p, data)


@router.patch("/expenses/{expense_id}", response_model=ExpenseOut)
async def update_expense(expense_id: UUID, data: ExpenseUpdate, p: Principal = Depends(admins)):
    return await expense_service.update_expense(p, expense_id, data)


@router.delete("/expenses/{expense_id}", status_code=204)
async def delete_expense(expense_id: UUID, p: Principal = Depends(admins)):
    await expense_service.delete_expense(p, expense_id)


# ---------- CRM (Manager R C U, Owner R) ----------

@router.get("/customers", response_model=list[CustomerOut])
async def list_customers(search: str | None = None, segment: str | None = None, p: Principal = Depends(admins)):
    return await crm_service.list_customers(p, search, segment)


@router.patch("/customers/{customer_id}/consent", status_code=204)
async def set_consent(customer_id: UUID, data: ConsentChange, p: Principal = Depends(manager)):
    await crm_service.set_consent(p, customer_id, data.opt_in, data.wording_shown)


# ---------- dashboards ----------

@router.get("/dashboard/summary")
async def dashboard_summary(start: date | None = None, end: date | None = None, p: Principal = Depends(admins)):
    """Revenue - COGS - overhead - utilities = net operating profit, for start..end (IST dates, inclusive)."""
    today = today_ist()
    return await dashboard_service.summary(p, start or today.replace(day=1), end or today)


@router.get("/dashboard/hub")
async def dashboard_hub(p: Principal = Depends(admins)):
    return await dashboard_service.hub(p)


@router.get("/dashboard/owner")
async def owner_overview(start: date | None = None, end: date | None = None,
                         p: Principal = Depends(require_roles(Role.owner))):
    """All the owner's locations side by side with a consolidated total (default: this month)."""
    today = today_ist()
    return await dashboard_service.owner_overview(p, start or today.replace(day=1), end or today)
