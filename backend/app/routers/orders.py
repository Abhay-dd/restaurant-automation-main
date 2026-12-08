from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.deps import Principal, require_roles
from app.models import Role
from app.schemas.orders import OpenTableOut, OrderOut, ReadyFeedOut, StaffOrderIn, StatusChange, TableOrdersOut
from app.services import order_service

# Waiter (and Manager) place orders; Kitchen moves pending -> cooking -> ready; Waiter serves;
# Cashier/Manager/Owner see tables to bill. Role rules per status live in order_service.TRANSITIONS.
router = APIRouter(prefix="/orders", tags=["orders"])
placers = require_roles(Role.waiter, Role.manager)
floor = require_roles(Role.waiter, Role.kitchen, Role.cashier, Role.manager, Role.owner)
status_setters = require_roles(Role.waiter, Role.kitchen, Role.manager)
waiters = require_roles(Role.waiter, Role.manager)
billers = require_roles(Role.cashier, Role.manager, Role.owner)


@router.post("", response_model=OrderOut, status_code=201)
async def create_order(data: StaffOrderIn, response: Response, p: Principal = Depends(placers)):
    """Waiter app: table, dishes with portions and notes -> straight to the kitchen. Same key -> same order."""
    order, created = await order_service.create_staff_order(p, data)
    if not created:
        response.status_code = 200
    return order


@router.get("/active", response_model=list[OrderOut])
async def active_orders(table_id: UUID | None = None, p: Principal = Depends(floor)):
    """Kitchen display (no prices) and floor views."""
    return await order_service.list_active(p, table_id)


@router.get("/ready-feed", response_model=ReadyFeedOut)
async def ready_feed(since: datetime | None = None, p: Principal = Depends(waiters)):
    """Waiter notifications: orders that turned Ready since `since` (pass back the returned `now`)."""
    return await order_service.ready_feed(p, since)


@router.get("/open-tables", response_model=list[OpenTableOut])
async def open_tables(p: Principal = Depends(billers)):
    return await order_service.open_tables(p)


@router.get("/table/{table_id}", response_model=TableOrdersOut)
async def table_orders(table_id: UUID, p: Principal = Depends(billers)):
    """POS: the table's unpaid orders; Ready/Served ones pre-fill the bill."""
    return await order_service.open_for_table(p, table_id)


@router.patch("/{order_id}/status", response_model=OrderOut)
async def set_status(order_id: UUID, data: StatusChange, p: Principal = Depends(status_setters)):
    return await order_service.set_status(p, order_id, data.status, data.reason)
