from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.deps import STAFF_ADMINS, Principal, require_roles
from app.models import Role
from app.schemas.staff import DutyUpdate, PasswordReset, ShiftOut, StaffCreate, StaffOut, StaffUpdate
from app.services import staff_service

router = APIRouter(prefix="/staff", tags=["staff"])
staff_admin = require_roles(*STAFF_ADMINS)  # read all; write is limited further in the service (§3.3)
any_staff = require_roles(*Role)


@router.patch("/me/duty", response_model=StaffOut)
async def set_own_duty(data: DutyUpdate, p: Principal = Depends(any_staff)):
    """Any staff member starts/ends their own shift (Online/Offline)."""
    return await staff_service.set_own_duty(p, data.on_duty)


@router.get("/shifts", response_model=list[ShiftOut])
async def list_shifts(
    user_id: UUID | None = None, limit: int = Query(100, ge=1, le=500), p: Principal = Depends(staff_admin)
):
    """Online/Offline history, newest first."""
    return await staff_service.list_shifts(p, user_id, limit)


@router.get("", response_model=list[StaffOut])
async def list_staff(on_duty: bool | None = None, p: Principal = Depends(staff_admin)):
    return await staff_service.list_staff(p, on_duty)


@router.post("", response_model=StaffOut, status_code=201)
async def create_staff(data: StaffCreate, p: Principal = Depends(staff_admin)):
    return await staff_service.create_staff(p, data)


@router.get("/{user_id}", response_model=StaffOut)
async def get_staff(user_id: UUID, p: Principal = Depends(staff_admin)):
    return await staff_service.get_staff(p, user_id)


@router.patch("/{user_id}", response_model=StaffOut)
async def update_staff(user_id: UUID, data: StaffUpdate, p: Principal = Depends(staff_admin)):
    return await staff_service.update_staff(p, user_id, data)


@router.patch("/{user_id}/duty", response_model=StaffOut)
async def set_duty(user_id: UUID, data: DutyUpdate, p: Principal = Depends(staff_admin)):
    return await staff_service.set_duty(p, user_id, data.on_duty)


@router.post("/{user_id}/reset-password", status_code=204)
async def reset_password(user_id: UUID, data: PasswordReset, p: Principal = Depends(staff_admin)):
    await staff_service.reset_password(p, user_id, data.password)
