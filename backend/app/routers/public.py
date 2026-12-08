from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.schemas.orders import GuestOrderIn, GuestOrderOut
from app.schemas.tables import PublicMenuOut, PublicTableOut
from app.services import billing_service, menu_service, order_service, public_service

# Guest routes: no login. Unknown slug/token -> identical 404; force-stopped -> 403 SERVICE_PAUSED.
router = APIRouter(prefix="/public", tags=["guest"])
# Routes with a fixed first segment (orders, bills) are declared below the slug routes; their paths have a
# different number of segments, so they never collide.
Slug = Annotated[str, Path(min_length=1, max_length=60)]
Token = Annotated[str, Path(min_length=8, max_length=32)]


@router.get("/{slug}/t/{token}", response_model=PublicTableOut)
async def table_info(slug: Slug, token: Token, db: AsyncSession = Depends(get_session)):
    return await public_service.table_info(db, slug, token)


@router.get("/{slug}/menu", response_model=PublicMenuOut)
async def menu(slug: Slug, db: AsyncSession = Depends(get_session)):
    return await public_service.menu(db, slug)


@router.post("/{slug}/t/{token}/orders", response_model=GuestOrderOut, status_code=201)
async def place_order(slug: Slug, token: Token, data: GuestOrderIn, response: Response,
                      db: AsyncSession = Depends(get_session)):
    """Guest self-order: the table comes from the QR token, never from the guest. Rate limited per table."""
    order, created = await order_service.create_guest_order(db, slug, token, data)
    if not created:
        response.status_code = 200
    return order


@router.get("/orders/{tracking}", response_model=GuestOrderOut)
async def track_order(tracking: Token, db: AsyncSession = Depends(get_session)):
    return await order_service.guest_track(db, tracking)


@router.patch("/orders/{tracking}/cancel", response_model=GuestOrderOut)
async def cancel_order(tracking: Token, db: AsyncSession = Depends(get_session)):
    return await order_service.guest_cancel(db, tracking)


@router.get("/bills/{token}")
async def bill(token: Token, db: AsyncSession = Depends(get_session)):
    """The bill page opened from WhatsApp (no login, unguessable token)."""
    out, restaurant = await billing_service.public_bill(db, token)
    return {**out, "restaurant_name": restaurant}


@router.get("/bills/{token}/pdf")
async def bill_pdf(token: Token, db: AsyncSession = Depends(get_session)):
    body, filename = await billing_service.public_bill_pdf(db, token)
    return Response(body, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{filename}"'})


@router.get("/media/{media_id}")
async def media(media_id: UUID, db: AsyncSession = Depends(get_session)):
    """Dish photos for the guest and staff menus (cached by browsers: the content of an id never changes)."""
    body, content_type = await menu_service.media_bytes(db, media_id)
    return Response(body, media_type=content_type, headers={
        "Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"})
