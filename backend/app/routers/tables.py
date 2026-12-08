from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from app.deps import Principal, require_roles
from app.models import Role
from app.schemas.tables import TableBulkCreate, TableCreate, TableOut, TableUpdate
from app.services import table_service

# Blueprint §3.3: all staff read tables; only the Manager creates, edits and downloads QR codes.
router = APIRouter(prefix="/tables", tags=["tables"])
any_staff = require_roles(*Role)
manager = require_roles(Role.manager)


@router.get("", response_model=list[TableOut])
async def list_tables(p: Principal = Depends(any_staff)):
    return await table_service.list_tables(p)


@router.post("", response_model=TableOut, status_code=201)
async def create_table(data: TableCreate, p: Principal = Depends(manager)):
    return await table_service.create_table(p, data)


@router.post("/bulk", response_model=list[TableOut], status_code=201)
async def create_tables_bulk(data: TableBulkCreate, p: Principal = Depends(manager)):
    return await table_service.create_tables_bulk(p, data)


@router.patch("/{table_id}", response_model=TableOut)
async def update_table(table_id: UUID, data: TableUpdate, p: Principal = Depends(manager)):
    return await table_service.update_table(p, table_id, data)


@router.post("/{table_id}/regenerate-token", response_model=TableOut)
async def regenerate_token(table_id: UUID, p: Principal = Depends(manager)):
    """New QR link for this table; the old printed QR stops working."""
    return await table_service.regenerate_token(p, table_id)


@router.get("/{table_id}/qr")
async def table_qr(table_id: UUID, format: Literal["png", "svg"] = "png", p: Principal = Depends(manager)):
    body, media_type, filename = await table_service.qr_image(p, table_id, format)
    return Response(
        body, media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )
