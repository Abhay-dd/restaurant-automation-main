"""Database engine and sessions: one database, one login.

Tenant isolation is enforced in the application: every query on restaurant data filters by the
caller's restaurant_id (see services/*), and tests/test_tenant_isolation.py checks every endpoint.
"""
from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

engine = create_async_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
