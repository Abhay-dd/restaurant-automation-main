from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import Principal, get_principal
from app.schemas.auth import ChangePasswordIn, LoginIn, SessionOut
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


@router.post("/change-password", status_code=204)
async def change_password(
    data: ChangePasswordIn, response: Response, principal: Principal = Depends(get_principal)
):
    token = await auth_service.change_password(principal, data.current_password, data.new_password)
    set_session_cookie(response, token)
