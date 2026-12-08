"""WhatsApp Cloud API sender (blueprint v3 §3B.3 bills, §4B campaigns).

Never raises into a payment: callers run it after commit and every outcome is stored on the message row
(queued -> sent | failed | skipped). Without the chain's API key nothing leaves the server ("skipped").
"""
import hashlib
import hmac
import logging
from dataclasses import dataclass
from uuid import UUID

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.config import settings
from app.errors import AppError
from app.models import Restaurant, WhatsAppConfig
from app.utils import secret_box

log = logging.getLogger("uvicorn.error")


async def _post(url: str, headers: dict, payload: dict) -> httpx.Response:
    """The only network call. Tests replace this function."""
    async with httpx.AsyncClient(timeout=15) as client:
        return await client.post(url, headers=headers, json=payload)


def _media(kind: str, url: str, filename: str | None = None) -> dict:
    media = {"link": url}
    if kind == "document" and filename:
        media["filename"] = filename
    return {"type": kind, kind: media}


def bill_payload(phone: str, pdf_url: str, filename: str, bill_no: str, total: str, restaurant: str) -> dict:
    to = f"91{phone}"
    if settings.WHATSAPP_BILL_TEMPLATE:
        return {"messaging_product": "whatsapp", "to": to, "type": "template", "template": {
            "name": settings.WHATSAPP_BILL_TEMPLATE, "language": {"code": settings.WHATSAPP_TEMPLATE_LANG},
            "components": [
                {"type": "header", "parameters": [_media("document", pdf_url, filename)]},
                {"type": "body", "parameters": [{"type": "text", "text": bill_no}, {"type": "text", "text": total}]},
            ]}}
    caption = f"{restaurant}: bill {bill_no}, total Rs. {total}. Thank you!"
    return {"messaging_product": "whatsapp", "to": to, "type": "document",
            "document": {"link": pdf_url, "filename": filename, "caption": caption}}


def campaign_payload(phone: str, message: str, media_url: str | None, media_type: str | None) -> dict:
    to = f"91{phone}"
    if settings.WHATSAPP_CAMPAIGN_TEMPLATE:
        components = [{"type": "body", "parameters": [{"type": "text", "text": message}]}]
        if media_url and media_type:
            components.insert(0, {"type": "header", "parameters": [_media(media_type, media_url, "offer.pdf")]})
        return {"messaging_product": "whatsapp", "to": to, "type": "template", "template": {
            "name": settings.WHATSAPP_CAMPAIGN_TEMPLATE, "language": {"code": settings.WHATSAPP_TEMPLATE_LANG},
            "components": components}}
    if media_url and media_type:
        payload = {"messaging_product": "whatsapp", "to": to, **_media(media_type, media_url, "offer.pdf")}
        payload[media_type]["caption"] = message
        return payload
    return {"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": message}}


def customer_text_payload(phone: str, text: str, kind: str) -> dict:
    """Review request / loyalty reward: plain text to one customer. No bill, campaign or staff data."""
    to = f"91{phone}"
    template = {"review": settings.WHATSAPP_REVIEW_TEMPLATE, "loyalty": settings.WHATSAPP_LOYALTY_TEMPLATE}[kind]
    if template:
        return {"messaging_product": "whatsapp", "to": to, "type": "template", "template": {
            "name": template, "language": {"code": settings.WHATSAPP_TEMPLATE_LANG},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": text}]}]}}
    return {"messaging_product": "whatsapp", "to": to, "type": "text",
            "text": {"body": text, "preview_url": kind == "review"}}


@dataclass
class Credentials:
    token: str
    phone_number_id: str
    group_id: UUID | None = None
    paused: str | None = None  # set when the chain's key is failing: nothing is sent, Meta is not called


PAUSED = ("WhatsApp is paused: the chain's API key stopped working ({reason}). "
          "A manager or owner must re-enter a working key")
AUTH_ERROR_CODES = {190, 10}  # 190 = invalid / expired token, 10 = permission denied; 200-299 = permission errors


def _auth_failure(r: httpx.Response) -> str | None:
    """A Meta answer that means the KEY is broken (not the message): returns a short reason, else None."""
    try:
        err = r.json().get("error", {}) or {}
    except ValueError:
        err = {}
    code = err.get("code")
    if r.status_code == 401 or code in AUTH_ERROR_CODES or (isinstance(code, int) and 200 <= code <= 299):
        return f"Meta {r.status_code}: {err.get('message') or 'key not authorised'}"[:300]
    return None


GRAPH = "https://graph.facebook.com"


async def _get(url: str, token: str, params: dict | None = None) -> httpx.Response:
    """Read-only Graph API call (key check). Tests replace this function."""
    async with httpx.AsyncClient(timeout=15) as client:
        return await client.get(url, params=params, headers={"Authorization": f"Bearer {token}"})


async def credentials(db: AsyncSession, restaurant_id: UUID) -> Credentials | None:
    """The chain's key: the single source of truth for every WhatsApp message of this restaurant."""
    cfg = await db.scalar(
        select(WhatsAppConfig).join(Restaurant, Restaurant.group_id == WhatsAppConfig.group_id)
        .where(Restaurant.id == restaurant_id).options(undefer(WhatsAppConfig.token_encrypted))
    )
    if not cfg:
        return None
    token = secret_box.decrypt(cfg.token_encrypted, cfg.group_id.bytes)
    if not token:
        return None
    paused = PAUSED.format(reason=cfg.failure_reason or "rejected by Meta") if cfg.health == "failing" else None
    return Credentials(token, cfg.phone_number_id, cfg.group_id, paused)


async def mark_failing(group_id: UUID, reason: str) -> bool:
    """ok -> failing, in its own short transaction (the caller's message row is unaffected). Atomic: only the
    request that flips the state writes the audit row and the alert. Returns True if this call flipped it."""
    from app.db import SessionLocal
    from app.services import audit_service
    from app.utils.time import now_utc

    async with SessionLocal() as db:
        flipped = await db.scalar(
            update(WhatsAppConfig).where(WhatsAppConfig.group_id == group_id, WhatsAppConfig.health == "ok")
            .values(health="failing", failing_since=now_utc(), failure_reason=reason).returning(WhatsAppConfig.id))
        if flipped:
            audit_service.record(db, actor_id=None, action="whatsapp.key_failing", entity="whatsapp_config",
                                 entity_id=flipped, group_id=group_id, detail={"reason": reason})
            log.warning("WhatsApp key of group %s is failing: %s. Sending paused.", group_id, reason)
        await db.commit()
        return bool(flipped)


# The handshake every key goes through before it is trusted (on save, every re-check):
CHECKS = ["Reached Meta (route connectivity)", "Key is valid (authorisation)",
          "WhatsApp messaging permission granted (scope)", "Business number read (response parsed)"]


async def discover(token: str) -> dict:
    """From the key alone, find the WhatsApp business number it can send from (one input field, nothing else).
    Raises AppError(422) with a plain reason when Meta refuses the key or it has no number."""
    base = f"{GRAPH}/{settings.WHATSAPP_API_VERSION}"
    try:
        r = await _get(f"{base}/debug_token", token, {"input_token": token})
        if r.status_code >= 400 or not r.json().get("data", {}).get("is_valid", True):
            raise AppError(422, "KEY_REJECTED", "Meta rejected this API key. Check it was copied completely.")
        scopes = r.json().get("data", {}).get("granular_scopes") or []
        wabas = [t for s in scopes if s.get("scope") in ("whatsapp_business_messaging",
                                                           "whatsapp_business_management")
                 for t in s.get("target_ids") or []]
        for waba in dict.fromkeys(wabas):
            p = await _get(f"{base}/{waba}/phone_numbers", token,
                           {"fields": "id,display_phone_number,verified_name"})
            numbers = p.json().get("data") or [] if p.status_code < 400 else []
            if numbers:
                n = numbers[0]
                return {"phone_number_id": str(n["id"]), "display_phone_number": n.get("display_phone_number"),
                        "verified_name": n.get("verified_name"), "checks": CHECKS}
    except AppError:
        raise
    except Exception:  # noqa: BLE001 - network problems become a plain message
        raise AppError(422, "KEY_CHECK_FAILED", "Could not reach Meta to check the key. Try again.") from None
    raise AppError(422, "NO_NUMBER", "This key has no WhatsApp business number. Use a permanent system-user "
                                     "token with the whatsapp_business_messaging permission.")


async def send(payload: dict, creds: Credentials | None) -> tuple[str, str | None, str | None]:
    """Returns (status, provider_message_id, error)."""
    if not creds:
        return "skipped", None, "WhatsApp is not set up: add the API key on the WhatsApp API Configuration page"
    if creds.paused:
        return "skipped", None, creds.paused[:300]
    url = f"{GRAPH}/{settings.WHATSAPP_API_VERSION}/{creds.phone_number_id}/messages"
    try:
        r = await _post(url, {"Authorization": f"Bearer {creds.token}"}, payload)
    except Exception as exc:  # noqa: BLE001 - network errors are recorded, never raised
        return "failed", None, f"Network error: {exc}"[:300]
    if r.status_code >= 400:
        broken = _auth_failure(r)
        if broken and creds.group_id:
            await mark_failing(creds.group_id, broken)
            creds.paused = PAUSED.format(reason=broken)  # the rest of this batch is skipped without calling Meta
        try:
            detail = r.json().get("error", {}).get("message", r.text)
        except ValueError:
            detail = r.text
        return "failed", None, f"WhatsApp API {r.status_code}: {detail}"[:300]
    try:
        msg_id = r.json()["messages"][0]["id"]
    except (ValueError, KeyError, IndexError):
        msg_id = None
    return "sent", msg_id, None


def directive_payload(phone: str, restaurant: str, message: str, priority: str) -> dict:
    """Staff directive. Kept apart from bill and campaign payloads: it never carries bill or customer data."""
    to = f"91{phone}"
    text = f"{'URGENT: ' if priority == 'urgent' else ''}{message}"
    if settings.WHATSAPP_DIRECTIVE_TEMPLATE:
        return {"messaging_product": "whatsapp", "to": to, "type": "template", "template": {
            "name": settings.WHATSAPP_DIRECTIVE_TEMPLATE, "language": {"code": settings.WHATSAPP_TEMPLATE_LANG},
            "components": [{"type": "body", "parameters": [{"type": "text", "text": restaurant},
                                                           {"type": "text", "text": text}]}]}}
    return {"messaging_product": "whatsapp", "to": to, "type": "text",
            "text": {"body": f"{restaurant} (manager): {text}"}}


def valid_signature(body: bytes, header: str | None) -> bool:
    """Meta signs each webhook: X-Hub-Signature-256: sha256=<hex HMAC of the raw body with the app secret>."""
    if not settings.WHATSAPP_APP_SECRET or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(settings.WHATSAPP_APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))
