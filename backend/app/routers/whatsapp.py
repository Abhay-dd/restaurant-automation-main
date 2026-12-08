"""WhatsApp routing. Three pipelines, never mixed:
  bills       -> cashier interface   GET  /bills/whatsapp-feed           (in routers/bills.py)
  directives  -> manager dispatches  POST /directives; staff read only their own: GET /directives/inbox
  webhooks    <- Meta receipts        GET/POST /webhooks/whatsapp       (no login: signed by Meta)
"""
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import get_session
from app.deps import Principal, require_roles
from app.errors import AppError
from app.models import Role
from app.schemas.whatsapp import (
    AckOut,
    ApiKeyIn,
    DirectiveIn,
    DirectiveOut,
    DirectivePreviewOut,
    InboxItemOut,
    RoutingRuleIn,
    RoutingRuleOut,
    WhatsAppConfigOut,
)
from app.services import directive_service, webhook_service, whatsapp_config_service, whatsapp_service

router = APIRouter(tags=["whatsapp"])
manager = require_roles(Role.manager)
key_admins = require_roles(Role.manager, Role.owner)
any_staff = require_roles(*Role)


# ---------- WhatsApp API Configuration (one key per chain) ----------

@router.get("/whatsapp/config", response_model=WhatsAppConfigOut)
async def get_config(p: Principal = Depends(key_admins)):
    """Status only: the key itself is never returned (last 4 characters at most)."""
    return await whatsapp_config_service.status(p)


@router.put("/whatsapp/config", response_model=WhatsAppConfigOut)
async def set_key(data: ApiKeyIn, p: Principal = Depends(key_admins)):
    """Checks the key with Meta, finds its business number, stores it encrypted for the whole chain."""
    return await whatsapp_config_service.save(p, data.api_key)


@router.post("/whatsapp/config/check", response_model=WhatsAppConfigOut)
async def check_key(p: Principal = Depends(key_admins)):
    """Run the key handshake with Meta now. A pass resumes paused sending; a rejection pauses it."""
    return await whatsapp_config_service.check_now(p)


@router.delete("/whatsapp/config", status_code=204)
async def remove_key(p: Principal = Depends(key_admins)):
    await whatsapp_config_service.remove(p)


# ---------- saved routing rules ----------

@router.get("/whatsapp/rules", response_model=list[RoutingRuleOut])
async def list_rules(p: Principal = Depends(manager)):
    return await directive_service.list_rules(p)


@router.post("/whatsapp/rules", response_model=RoutingRuleOut, status_code=201)
async def create_rule(data: RoutingRuleIn, p: Principal = Depends(manager)):
    return await directive_service.create_rule(p, data)


@router.delete("/whatsapp/rules/{rule_id}", status_code=204)
async def delete_rule(rule_id: UUID, p: Principal = Depends(manager)):
    await directive_service.delete_rule(p, rule_id)


# ---------- Meta webhooks ----------

@router.get("/webhooks/whatsapp", response_class=PlainTextResponse)
async def verify_webhook(mode: str = Query(alias="hub.mode", default=""),
                         token: str = Query(alias="hub.verify_token", default=""),
                         challenge: str = Query(alias="hub.challenge", default="")):
    """Meta's one-time subscription check: echo the challenge only for our verify token."""
    if not settings.WHATSAPP_VERIFY_TOKEN or mode != "subscribe" or token != settings.WHATSAPP_VERIFY_TOKEN:
        raise AppError(403, "FORBIDDEN", "Webhook verification failed")
    return challenge


@router.post("/webhooks/whatsapp")
async def receive_webhook(request: Request, db: AsyncSession = Depends(get_session)):
    """Delivery/read receipts. The raw body must carry Meta's HMAC signature, else nothing is read."""
    body = await request.body()
    if not whatsapp_service.valid_signature(body, request.headers.get("x-hub-signature-256")):
        raise AppError(401, "BAD_SIGNATURE", "Invalid webhook signature")
    try:
        payload = await request.json()
    except ValueError:
        raise AppError(400, "BAD_PAYLOAD", "Body is not JSON") from None
    return await webhook_service.apply(db, payload)


# ---------- manager -> staff directives ----------

@router.post("/directives/preview", response_model=DirectivePreviewOut)
async def preview_directive(data: DirectiveIn, p: Principal = Depends(manager)):
    """Who these conditions reach right now (nothing is sent)."""
    return await directive_service.preview(p, data)


@router.post("/directives", response_model=DirectiveOut, status_code=201)
async def send_directive(data: DirectiveIn, background: BackgroundTasks, p: Principal = Depends(manager)):
    out, message_ids = await directive_service.create(p, data)
    background.add_task(directive_service.dispatch, out["id"], message_ids)
    return out


@router.get("/directives", response_model=list[DirectiveOut])
async def list_directives(p: Principal = Depends(manager)):
    return await directive_service.list_sent(p)


@router.get("/directives/inbox", response_model=list[InboxItemOut])
async def inbox(p: Principal = Depends(any_staff)):
    return await directive_service.inbox(p)


@router.post("/directives/{directive_id}/ack", response_model=AckOut)
async def acknowledge(directive_id: UUID, p: Principal = Depends(any_staff)):
    return await directive_service.acknowledge(p, directive_id)
