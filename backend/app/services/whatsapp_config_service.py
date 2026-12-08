"""WhatsApp API Configuration: one key per chain, entered by a manager or owner of any restaurant in the chain.

The key is checked with Meta and its business number discovered before it is saved, then stored encrypted. It is
never sent back to any browser: the page only ever shows the last 4 characters. Every change is audited (without
the key).

Health: the same handshake runs again every WHATSAPP_RECHECK_HOURS (background job) and on demand ("Check now").
Meta rejecting the key there, or during a real send (whatsapp_service.send), marks it "failing": every WhatsApp
send of the chain is paused (messages are stored as "skipped"), managers/owners see a banner and the super admin
an alert. A passing re-check or a newly saved key resumes sending. Network trouble is never a verdict.
"""
import logging
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.config import settings
from app.deps import Principal
from app.errors import AppError
from app.models import Group, Restaurant, User, WhatsAppConfig
from app.services import audit_service, whatsapp_service
from app.utils import secret_box
from app.utils.time import now_utc

log = logging.getLogger("uvicorn.error")


def _webhook_info() -> dict:
    return {
        "callback_url": f"{settings.PUBLIC_API_URL.rstrip('/')}/api/v1/webhooks/whatsapp",
        "verify_token_set": bool(settings.WHATSAPP_VERIFY_TOKEN),
        "app_secret_set": bool(settings.WHATSAPP_APP_SECRET),
    }


async def _config(p: Principal, group_id) -> WhatsAppConfig | None:
    return await p.session.scalar(select(WhatsAppConfig).where(WhatsAppConfig.group_id == group_id))


async def status(p: Principal) -> dict:
    gid = p.restaurant.group_id
    cfg = await _config(p, gid)
    out = {"configured": False, "chain_name": p.group.name, "webhook": _webhook_info()}
    if cfg:
        by = await p.session.scalar(select(User.name).where(User.id == cfg.updated_by)) if cfg.updated_by else None
        out.update(configured=True, key_hint=f"••••{cfg.token_last4}", phone_number_id=cfg.phone_number_id,
                   display_phone_number=cfg.display_phone_number, verified_name=cfg.verified_name,
                   updated_at=cfg.updated_at, updated_by=by, health=cfg.health, checked_at=cfg.checked_at,
                   failing_since=cfg.failing_since, failure_reason=cfg.failure_reason,
                   last_check_error=cfg.last_check_error)
    return out


async def sending_status(p: Principal) -> dict:
    """For the cashier's bill screen: can bills go out on WhatsApp right now? Only yes/no and a plain reason,
    nothing about the key. Drives the "Print bill" fallback, which turns on by itself when this says no."""
    cfg = await _config(p, p.restaurant.group_id)
    if not cfg:
        return {"connected": False, "reason": "WhatsApp is not set up for this restaurant."}
    if cfg.health == "failing":
        return {"connected": False,
                "reason": f"WhatsApp is paused: {cfg.failure_reason or 'the API key was rejected by Meta'}."}
    return {"connected": True, "reason": None}


async def save(p: Principal, api_key: str) -> dict:
    key = api_key.strip()
    if len(key) < 20 or any(c.isspace() for c in key):
        raise AppError(422, "KEY_FORMAT", "That does not look like a WhatsApp API key")
    gid, uid, rid = p.restaurant.group_id, p.user.id, p.restaurant_id
    number = await whatsapp_service.discover(key)  # 422 with a plain reason if Meta refuses it
    cfg = await _config(p, gid)
    action = "whatsapp.key_replaced" if cfg else "whatsapp.key_added"
    if not cfg:
        cfg = WhatsAppConfig(group_id=gid)
        p.session.add(cfg)
    cfg.token_encrypted = secret_box.encrypt(key, gid.bytes)
    cfg.token_last4 = key[-4:]
    cfg.phone_number_id = number["phone_number_id"]
    cfg.display_phone_number = number["display_phone_number"]
    cfg.verified_name = number["verified_name"]
    cfg.updated_by = uid
    _healthy(cfg)
    audit_service.record(p.session, actor_id=uid, action=action, entity="whatsapp_config", group_id=gid,
                         restaurant_id=rid, detail={"number": number["display_phone_number"]})
    await p.session.commit()
    return {**await status(p), "checks": number.get("checks") or whatsapp_service.CHECKS}


async def remove(p: Principal) -> None:
    gid = p.restaurant.group_id
    cfg = await _config(p, gid)
    if cfg:
        await p.session.delete(cfg)
        audit_service.record(p.session, actor_id=p.user.id, action="whatsapp.key_removed", entity="whatsapp_config",
                             group_id=gid, restaurant_id=p.restaurant_id)
        await p.session.commit()


# ---------- health: re-check, pause, alert ----------

def _healthy(cfg: WhatsAppConfig) -> None:
    cfg.health, cfg.checked_at = "ok", now_utc()
    cfg.failing_since = cfg.failure_reason = cfg.last_check_error = None


async def recheck(db: AsyncSession, cfg: WhatsAppConfig) -> str:
    """Run the handshake again with the stored key. Returns "ok", "failing" or "unreachable" and commits."""
    token = secret_box.decrypt(cfg.token_encrypted, cfg.group_id.bytes)
    try:
        if not token:
            raise AppError(422, "KEY_REJECTED", "The stored key could not be read: enter it again")
        number = await whatsapp_service.discover(token)
    except AppError as e:
        if e.code == "KEY_CHECK_FAILED":  # Meta unreachable: keep the current verdict
            cfg.checked_at, cfg.last_check_error = now_utc(), e.message[:300]
            await db.commit()
            return "unreachable"
        was_ok = cfg.health == "ok"
        cfg.checked_at, cfg.last_check_error = now_utc(), None
        if was_ok:
            cfg.health, cfg.failing_since = "failing", now_utc()
            audit_service.record(db, actor_id=None, action="whatsapp.key_failing", entity="whatsapp_config",
                                 entity_id=cfg.id, group_id=cfg.group_id, detail={"reason": e.message[:300]})
            log.warning("WhatsApp key of group %s failed its re-check: %s. Sending paused.", cfg.group_id, e.message)
        cfg.failure_reason = e.message[:300]
        await db.commit()
        return "failing"
    if cfg.health == "failing":
        audit_service.record(db, actor_id=None, action="whatsapp.key_recovered", entity="whatsapp_config",
                             entity_id=cfg.id, group_id=cfg.group_id)
    cfg.phone_number_id = number["phone_number_id"]
    cfg.display_phone_number, cfg.verified_name = number["display_phone_number"], number["verified_name"]
    _healthy(cfg)
    await db.commit()
    return "ok"


async def check_now(p: Principal) -> dict:
    """Manager / owner: run the handshake now for this chain's key."""
    cfg = await p.session.scalar(select(WhatsAppConfig).where(WhatsAppConfig.group_id == p.restaurant.group_id)
                                 .options(undefer(WhatsAppConfig.token_encrypted)))
    if not cfg:
        raise AppError(404, "NOT_CONFIGURED", "WhatsApp is not set up for this chain yet")
    await recheck(p.session, cfg)
    return await status(p)


async def recheck_due() -> int:
    """Background: re-check every key not checked within WHATSAPP_RECHECK_HOURS. Returns how many were checked."""
    from app.db import SessionLocal

    cutoff = now_utc() - timedelta(hours=settings.WHATSAPP_RECHECK_HOURS)
    done = 0
    async with SessionLocal() as db:
        due = (await db.scalars(select(WhatsAppConfig).options(undefer(WhatsAppConfig.token_encrypted))
                                .where(or_(WhatsAppConfig.checked_at.is_(None), WhatsAppConfig.checked_at < cutoff))
                                )).all()
        for cfg in due:
            try:
                await recheck(db, cfg)
                done += 1
            except Exception:  # noqa: BLE001 - one bad key never stops the others
                await db.rollback()
                log.exception("WhatsApp key re-check failed for group %s", cfg.group_id)
    return done


async def failing_alerts(db: AsyncSession) -> list[dict]:
    """Super admin: every chain / venue whose WhatsApp key is failing (sending paused)."""
    rows = (await db.execute(
        select(WhatsAppConfig, Group).join(Group, Group.id == WhatsAppConfig.group_id)
        .where(WhatsAppConfig.health == "failing").order_by(WhatsAppConfig.failing_since)
    )).all()
    out = []
    for cfg, g in rows:
        names = (await db.scalars(select(Restaurant.name).where(Restaurant.group_id == g.id)
                                  .order_by(Restaurant.name))).all()
        out.append({"group_id": g.id, "name": g.name, "kind": g.kind, "restaurants": list(names),
                    "failing_since": cfg.failing_since, "reason": cfg.failure_reason,
                    "checked_at": cfg.checked_at})
    return out
