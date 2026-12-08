import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import settings
from app.db import engine
from app.db_check import DatabaseUnavailable, check_database
from app.errors import AppError, register_crash_logging, register_error_handlers
from app.routers import (
    admin,
    auth,
    bills,
    engagement,
    finance,
    inventory,
    marketing,
    menu,
    orders,
    public,
    staff,
    tables,
    whatsapp,
)
from app.security import create_session_token, set_session_cookie
from app.services import engagement_service
from app.utils.urls import base_from_headers, reset_request_base, set_request_base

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
    jobs = asyncio.create_task(engagement_service.scheduler()) if settings.JOBS_ENABLED else None
    yield
    if jobs:
        jobs.cancel()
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
    @app.middleware("http")
    async def remember_public_base(request, call_next):
        """QR codes and bill links use the address the browser used, unless PUBLIC_APP_URL is set."""
        token = set_request_base(base_from_headers(
            request.headers.get("host"), request.headers.get("x-forwarded-proto"), request.url.scheme,
            request.headers.get("x-forwarded-host")))
        try:
            return await call_next(request)
        finally:
            reset_request_base(token)

    @app.middleware("http")
    async def sliding_session(request, call_next):
        """Re-issue the session cookie for an active, fully checked session (see deps.get_principal). Never on
        errors, and never when the route set or cleared the cookie itself (login, logout, change password)."""
        response = await call_next(request)
        renew = getattr(request.state, "renew_session", None)
        already = any(k == b"set-cookie" and v.startswith(settings.COOKIE_NAME.encode() + b"=")
                      for k, v in response.raw_headers)
        if renew and response.status_code < 400 and not already:
            user_id, restaurant_id, token_version, login_at = renew
            set_session_cookie(response, create_session_token(user_id, restaurant_id, token_version, login_at))
        return response

    for router in (
        auth.router, staff.router, admin.router, menu.router, tables.router, public.router,
        inventory.router, bills.router, finance.router, orders.router, marketing.router, whatsapp.router,
        engagement.router,
    ):
        app.include_router(router, prefix=settings.API_PREFIX)

    @app.get("/health", tags=["health"])
    async def health():
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        except Exception as exc:
            raise AppError(503, "DB_UNAVAILABLE", "Database is not reachable") from exc
        return {"status": "ok", "database": "ok"}

    register_crash_logging(app)  # added last = outermost: times every request and logs unexpected crashes
    return app


app = create_app()
