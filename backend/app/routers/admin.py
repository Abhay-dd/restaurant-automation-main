from uuid import UUID

from fastapi import APIRouter, Depends

from app.deps import SUPER_ADMIN, Principal, require_roles
from app.schemas.admin import (
    GroupCreate,
    GroupOut,
    OwnerPasswordReset,
    RestaurantCreate,
    RestaurantDetail,
    RestaurantOut,
    RestaurantUpdate,
    StatusChange,
)
from app.services import admin_service

router = APIRouter(prefix="/admin", tags=["super admin"])
super_admin = require_roles(SUPER_ADMIN)


@router.post("/groups", response_model=GroupOut, status_code=201)
async def create_group(data: GroupCreate, p: Principal = Depends(super_admin)):
    return await admin_service.create_group(p.session, data)


@router.get("/groups", response_model=list[GroupOut])
async def list_groups(p: Principal = Depends(super_admin)):
    return await admin_service.list_groups(p.session)


@router.patch("/groups/{group_id}", response_model=GroupOut)
async def update_group(group_id: UUID, data: StatusChange, p: Principal = Depends(super_admin)):
    return await admin_service.update_group(p.session, group_id, data)


@router.post("/restaurants", response_model=RestaurantDetail, status_code=201)
async def create_restaurant(data: RestaurantCreate, p: Principal = Depends(super_admin)):
    return await admin_service.create_restaurant(p.session, data)


@router.get("/restaurants", response_model=list[RestaurantOut])
async def list_restaurants(group_id: UUID | None = None, p: Principal = Depends(super_admin)):
    return await admin_service.list_restaurants(p.session, group_id)


@router.get("/restaurants/{restaurant_id}", response_model=RestaurantDetail)
async def get_restaurant(restaurant_id: UUID, p: Principal = Depends(super_admin)):
    return await admin_service.restaurant_detail(p.session, restaurant_id)


@router.patch("/restaurants/{restaurant_id}", response_model=RestaurantDetail)
async def update_restaurant(restaurant_id: UUID, data: RestaurantUpdate, p: Principal = Depends(super_admin)):
    return await admin_service.update_restaurant(p.session, restaurant_id, data)


@router.post("/restaurants/{restaurant_id}/owner/reset-password", status_code=204)
async def reset_owner_password(
    restaurant_id: UUID, data: OwnerPasswordReset, p: Principal = Depends(super_admin)
):
    await admin_service.reset_owner_password(p.session, restaurant_id, data.password, data.user_id)
