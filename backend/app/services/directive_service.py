"""Manager -> staff operational directives (WhatsApp + in-app inbox).

Recipients are chosen by conditions and resolved once, at send time:
    floor staff of THIS restaurant, active,
    AND (role in target_roles  OR  user in target_user_ids)
    AND (on duty now, if on_duty_only)
The manager never receives their own directive. Payloads are kept apart from the other pipelines: a directive
message never carries bill or customer data, and staff only ever see the directives addressed to them.
"""
import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal
from app.deps import Principal
from app.errors import AppError, not_found
from app.models import (
    MANAGER_MANAGEABLE,
    Directive,
    DirectiveRecipient,
    Membership,
    Restaurant,
    RoutingRule,
    User,
    WhatsAppMessage,
)
from app.services import whatsapp_service
from app.utils.time import now_utc

log = logging.getLogger("uvicorn.error")
FLOOR = {r.value for r in MANAGER_MANAGEABLE}


async def _conditions(p: Principal, data):
    """(roles, user ids, on duty only, rule, strict). A saved rule supplies the conditions; named people who
    have left since the rule was saved are skipped instead of failing the whole directive."""
    rule_id = getattr(data, "rule_id", None)
    if not rule_id:
        return set(data.target_roles), set(data.target_user_ids), data.on_duty_only, None, True
    rule = await p.session.scalar(select(RoutingRule).where(RoutingRule.id == rule_id,
                                                            RoutingRule.restaurant_id == p.restaurant_id))
    if not rule:
        raise not_found("Routing rule")
    return set(rule.target_roles), set(rule.target_user_ids), rule.on_duty_only, rule, False


async def resolve(p: Principal, data) -> list[Membership]:
    roles, users, on_duty_only, _, strict = await _conditions(p, data)
    return await _resolve(p, roles, users, on_duty_only, strict)


async def _resolve(p: Principal, roles: set, users: set, on_duty_only: bool, strict: bool = True) -> list[Membership]:
    if not roles and not users:
        raise AppError(422, "NO_TARGET", "Choose at least one role or person")
    members = list(await p.session.scalars(
        select(Membership).join(User, User.id == Membership.user_id)
        .where(Membership.restaurant_id == p.restaurant_id, Membership.active.is_(True), User.active.is_(True))
    ))
    floor = {m.user_id: m for m in members if m.role.value in FLOOR}
    unknown = users - set(floor)
    if unknown and strict:  # not floor staff of this restaurant (or another restaurant's id): never reveal which
        raise not_found("Staff member")
    chosen = [m for m in floor.values()
              if (m.role.value in roles or m.user_id in users) and (m.on_duty or not on_duty_only)
              and m.user_id != p.user.id]
    return sorted(chosen, key=lambda m: (m.role.value, m.user.name))


def _recipient_out(m: Membership) -> dict:
    return {"user_id": m.user_id, "name": m.user.name, "role": m.role.value, "on_duty": m.on_duty,
            "has_phone": bool(m.user.phone)}


async def preview(p: Principal, data) -> dict:
    rs = await resolve(p, data)
    return {"recipients": [_recipient_out(m) for m in rs],
            "whatsapp": sum(1 for m in rs if m.user.phone) if data.send_whatsapp else 0}


async def create(p: Principal, data) -> tuple[dict, list[UUID]]:
    roles, users, on_duty_only, rule, strict = await _conditions(p, data)
    rs = await _resolve(p, roles, users, on_duty_only, strict)
    if not rs:
        raise AppError(422, "NO_RECIPIENTS", "Nobody matches these conditions right now")
    d = Directive(restaurant_id=p.restaurant_id, message=data.message.strip(), priority=data.priority,
                  target_roles=sorted(roles), target_user_ids=sorted(users), on_duty_only=on_duty_only,
                  send_whatsapp=data.send_whatsapp, rule_id=rule.id if rule else None, created_by=p.user.id)
    p.session.add(d)
    await p.session.flush()
    p.session.add_all([DirectiveRecipient(restaurant_id=p.restaurant_id, directive_id=d.id, user_id=m.user_id,
                                          role=m.role.value) for m in rs])
    msgs = []
    if data.send_whatsapp:
        for m in rs:
            if m.user.phone:
                msgs.append(WhatsAppMessage(restaurant_id=p.restaurant_id, kind="directive", directive_id=d.id,
                                            recipient_user_id=m.user_id, phone=m.user.phone))
        p.session.add_all(msgs)
    await p.session.commit()
    return await _manager_out(p, d), [x.id for x in msgs]


async def dispatch(directive_id: UUID, message_ids: list[UUID]) -> None:
    """Background, after the response: send each queued WhatsApp message and store the outcome."""
    try:
        async with SessionLocal() as db:
            d = await db.get(Directive, directive_id)
            restaurant = await db.get(Restaurant, d.restaurant_id)
            creds = await whatsapp_service.credentials(db, d.restaurant_id)
            for mid in message_ids:
                msg = await db.get(WhatsAppMessage, mid)
                if not msg or msg.status != "queued":
                    continue
                payload = whatsapp_service.directive_payload(msg.phone, restaurant.name, d.message, d.priority)
                msg.status, msg.provider_message_id, msg.error = await whatsapp_service.send(payload, creds)
                msg.status_updated_at = now_utc()
                await db.commit()
    except Exception:  # noqa: BLE001 - never surfaces to anyone's request
        log.exception("Directive %s dispatch failed", directive_id)


async def _manager_out(p: Principal, d: Directive) -> dict:
    rows = (await p.session.execute(
        select(DirectiveRecipient, User.name).join(User, User.id == DirectiveRecipient.user_id)
        .where(DirectiveRecipient.directive_id == d.id).order_by(DirectiveRecipient.role, User.name)
    )).all()
    wa = {m.recipient_user_id: m for m in await p.session.scalars(
        select(WhatsAppMessage).where(WhatsAppMessage.directive_id == d.id))}
    return {
        "id": d.id, "message": d.message, "priority": d.priority, "created_at": d.created_at,
        "target_roles": d.target_roles, "target_user_ids": d.target_user_ids, "on_duty_only": d.on_duty_only,
        "send_whatsapp": d.send_whatsapp, "rule_id": d.rule_id,
        "recipients": [{
            "user_id": r.user_id, "name": name, "role": r.role, "acknowledged_at": r.acknowledged_at,
            "whatsapp_status": wa[r.user_id].status if r.user_id in wa else None,
            "whatsapp_error": wa[r.user_id].error if r.user_id in wa else None,
        } for r, name in rows],
    }


async def list_sent(p: Principal) -> list[dict]:
    rows = await p.session.scalars(select(Directive).where(Directive.restaurant_id == p.restaurant_id)
                                   .order_by(Directive.created_at.desc()).limit(50))
    return [await _manager_out(p, d) for d in rows]


async def inbox(p: Principal) -> list[dict]:
    """Only the directives addressed to the caller: no other recipients, no delivery data of others."""
    rows = (await p.session.execute(
        select(Directive, DirectiveRecipient.acknowledged_at, User.name)
        .join(DirectiveRecipient, DirectiveRecipient.directive_id == Directive.id)
        .outerjoin(User, User.id == Directive.created_by)
        .where(DirectiveRecipient.restaurant_id == p.restaurant_id, DirectiveRecipient.user_id == p.user.id)
        .order_by(Directive.created_at.desc()).limit(30)
    )).all()
    return [{"id": d.id, "message": d.message, "priority": d.priority, "created_at": d.created_at,
             "from_name": name, "acknowledged_at": ack} for d, ack, name in rows]


async def acknowledge(p: Principal, directive_id: UUID) -> dict:
    r = await p.session.scalar(select(DirectiveRecipient).where(
        DirectiveRecipient.directive_id == directive_id, DirectiveRecipient.user_id == p.user.id,
        DirectiveRecipient.restaurant_id == p.restaurant_id))
    if not r:
        raise not_found("Directive")
    if not r.acknowledged_at:
        r.acknowledged_at = now_utc()
        await p.session.commit()
    return {"id": directive_id, "acknowledged_at": r.acknowledged_at}


# ---------- saved routing rules ----------

def _rule_out(r: RoutingRule) -> dict:
    return {"id": r.id, "name": r.name, "target_roles": r.target_roles, "target_user_ids": r.target_user_ids,
            "on_duty_only": r.on_duty_only, "created_at": r.created_at}


async def list_rules(p: Principal) -> list[dict]:
    rows = await p.session.scalars(select(RoutingRule).where(RoutingRule.restaurant_id == p.restaurant_id)
                                   .order_by(RoutingRule.name))
    return [_rule_out(r) for r in rows]


async def create_rule(p: Principal, data) -> dict:
    roles, users = set(data.target_roles), set(data.target_user_ids)
    if not roles and not users:
        raise AppError(422, "NO_TARGET", "Choose at least one role or person")
    await _resolve(p, roles, users, data.on_duty_only)  # named people must be this restaurant's floor staff
    r = RoutingRule(restaurant_id=p.restaurant_id, name=data.name.strip(), target_roles=sorted(roles),
                    target_user_ids=sorted(users), on_duty_only=data.on_duty_only, created_by=p.user.id)
    p.session.add(r)
    try:
        await p.session.commit()
    except IntegrityError:
        await p.session.rollback()
        raise AppError(409, "RULE_NAME_TAKEN", "A rule with this name already exists") from None
    return _rule_out(r)


async def delete_rule(p: Principal, rule_id: UUID) -> None:
    r = await p.session.scalar(select(RoutingRule).where(RoutingRule.id == rule_id,
                                                         RoutingRule.restaurant_id == p.restaurant_id))
    if not r:
        raise not_found("Routing rule")
    await p.session.delete(r)
    await p.session.commit()
