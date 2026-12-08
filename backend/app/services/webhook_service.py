"""WhatsApp Cloud API webhooks (Meta -> us): delivery and read receipts for every message we sent.

Statuses only move forward (sent -> delivered -> read). A failure after delivery is ignored (the customer has the
message). Messages are matched by Meta's message id, which is globally unique, so a callback can only ever touch
the one row that sent it, whichever restaurant or pipeline (bill, campaign, directive) it belongs to.
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Restaurant, WhatsAppConfig, WhatsAppMessage
from app.utils.time import now_utc

RANK = {"queued": 0, "sent": 1, "delivered": 2, "read": 3}


def _statuses(payload: dict):
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            number = str((value.get("metadata") or {}).get("phone_number_id") or "")
            for st in value.get("statuses") or []:
                yield number, st


async def apply(db: AsyncSession, payload: dict) -> dict:
    updated = ignored = 0
    for number, st in _statuses(payload):
        new, mid = st.get("status"), st.get("id")
        if new not in ("sent", "delivered", "read", "failed") or not mid:
            ignored += 1
            continue
        # The receipt must come from the number configured for the chain that sent the message.
        msg = await db.scalar(
            select(WhatsAppMessage)
            .join(Restaurant, Restaurant.id == WhatsAppMessage.restaurant_id)
            .join(WhatsAppConfig, WhatsAppConfig.group_id == Restaurant.group_id)
            .where(WhatsAppMessage.provider_message_id == mid, WhatsAppConfig.phone_number_id == number)
            .with_for_update(of=WhatsAppMessage)
        )
        if not msg:
            ignored += 1
            continue
        if new == "failed":
            if msg.status in ("delivered", "read"):
                ignored += 1
                continue
            err = (st.get("errors") or [{}])[0]
            msg.error = f"WhatsApp: {err.get('title') or err.get('message') or 'delivery failed'}"[:300]
        elif RANK.get(new, 0) <= RANK.get(msg.status, -1):
            ignored += 1  # out of order or repeated callback
            continue
        msg.status, msg.status_updated_at = new, now_utc()
        updated += 1
    await db.commit()
    return {"updated": updated, "ignored": ignored}
