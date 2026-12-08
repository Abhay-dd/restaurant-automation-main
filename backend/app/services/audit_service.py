from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog


def record(
    db: AsyncSession,
    *,
    actor_id: UUID | None,
    action: str,
    entity: str,
    entity_id: UUID | None = None,
    restaurant_id: UUID | None = None,
    group_id: UUID | None = None,
    detail: dict | None = None,
) -> None:
    """Add an audit row to the caller's transaction: it commits (or rolls back) with the change it describes."""
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            restaurant_id=restaurant_id,
            group_id=group_id,
            detail=detail or {},
        )
    )


async def list_entries(
    db: AsyncSession, *, restaurant_id: UUID | None = None, group_id: UUID | None = None, limit: int = 200
) -> list[AuditLog]:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    if restaurant_id:
        stmt = stmt.where(AuditLog.restaurant_id == restaurant_id)
    if group_id:
        stmt = stmt.where(AuditLog.group_id == group_id)
    return list((await db.scalars(stmt)).all())
