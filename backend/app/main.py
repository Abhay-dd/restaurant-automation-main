import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import settings
from app.db import engine
from app.db_check import DatabaseUnavailable, check_database
from app.errors import AppError, register_error_handlers
from app.routers import admin, auth, staff

# uvicorn configures this logger, so the message shows up formatted like the server's own lines
log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Refuse to start without a database: exit instead of serving requests that can only fail.
    try:
        await check_database(engine, settings.DB_STARTUP_TIMEOUT)
    except DatabaseUnavailable as exc:
        log.critical("%s", exc)
        raise
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(title=settings.PROJECT_NAME, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,  # cookie sessions
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)
    for router in (auth.router, staff.router, admin.router):
        app.include_router(router, prefix=settings.API_PREFIX)

    @app.get("/health", tags=["health"])
    async def health():
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        except Exception as exc:
            raise AppError(503, "DB_UNAVAILABLE", "Database is not reachable") from exc
        return {"status": "ok", "database": "ok"}

    return app


app = create_app()
