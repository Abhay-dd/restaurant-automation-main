from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import Principal, get_principal
from app.schemas.auth import ChangePasswordIn, LoginIn, OutletChoice, ProfileUpdate, SessionOut, SwitchOutletIn
from app.security import clear_session_cookie, set_session_cookie
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=SessionOut)
async def login(data: LoginIn, response: Response, db: AsyncSession = Depends(get_session)):
    payload, token = await auth_service.login(db, data)
    set_session_cookie(response, token)
    return payload


@router.post("/logout", status_code=204)
async def logout(response: Response):
    clear_session_cookie(response)


@router.get("/me", response_model=SessionOut)
async def me(principal: Principal = Depends(get_principal)):
    return auth_service.session_payload(principal.user, principal.role, principal.restaurant, principal.membership)


@router.get("/outlets", response_model=list[OutletChoice])
async def outlets(principal: Principal = Depends(get_principal)):
    """Outlets of your own chain you can switch to (one entry for a single-outlet login)."""
    return await auth_service.outlets(principal)


@router.post("/switch", response_model=SessionOut)
async def switch_outlet(data: SwitchOutletIn, response: Response, principal: Principal = Depends(get_principal)):
    """Continue at another outlet of the same chain without signing in again."""
    payload, token = await auth_service.switch_outlet(principal, data.restaurant_id)
    set_session_cookie(response, token)
    return payload


@router.patch("/me", response_model=SessionOut)
async def update_me(data: ProfileUpdate, principal: Principal = Depends(get_principal)):
    """Edit your own name and phone (Account page)."""
    await auth_service.update_profile(principal, data.name, data.phone, "phone" in data.model_fields_set)
    user = await principal.session.merge(principal.user)
    return auth_service.session_payload(user, principal.role, principal.restaurant, principal.membership)


@router.post("/change-password", status_code=204)
async def change_password(
    data: ChangePasswordIn, response: Response, principal: Principal = Depends(get_principal)
):
    token = await auth_service.change_password(principal, data.current_password, data.new_password)
    set_session_cookie(response, token)
