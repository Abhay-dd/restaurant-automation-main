"""Startup guard: the server must not run without its database."""
import asyncio
import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

log = logging.getLogger("uvicorn.error")


class DatabaseUnavailable(RuntimeError):
    pass


async def check_database(engine: AsyncEngine, max_wait: float) -> None:
    """Run SELECT 1 within `max_wait` seconds, or raise DatabaseUnavailable with a readable reason."""
    where = engine.url.render_as_string(hide_password=True)
    try:
        async with asyncio.timeout(max_wait):
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
    except TimeoutError:
        reason = f"no answer within {max_wait:g}s"
    except Exception as exc:  # connection refused, bad password, unknown database, ...
        reason = f"{type(exc).__name__}: {exc}".splitlines()[0]
    else:
        log.info("Database reachable at %s", where)
        return
    raise DatabaseUnavailable(
        f"Database is not running or not reachable at {where} ({reason}). "
        "Start Postgres (Docker Desktop) and check DB_HOST / DB_PORT / DB_USER / DB_PASSWORD / DB_NAME / DB_SSL "
        "in .env. Server not started."
    )
