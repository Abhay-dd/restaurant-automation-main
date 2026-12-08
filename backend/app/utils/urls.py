"""Public address of the frontend, used in table QR codes and bill links.

PUBLIC_APP_URL in .env wins (set it in production). When it is empty, the address the staff browser used is
taken from the request (Host header; the Vite dev proxy and nginx both pass it through). So opening the app as
http://192.168.1.5:5173 on the restaurant Wi-Fi gives QR codes that phones on that Wi-Fi can open.
"""
import re
from contextvars import ContextVar

from app.config import settings

FALLBACK = "http://localhost:5173"
_HOST = re.compile(r"^[A-Za-z0-9.\-]+(:\d{1,5})?$|^\[[0-9A-Fa-f:.]+\](:\d{1,5})?$")
_request_base: ContextVar[str | None] = ContextVar("request_base", default=None)


def base_from_headers(host: str | None, forwarded_proto: str | None, scheme: str,
                      forwarded_host: str | None = None) -> str | None:
    """X-Forwarded-Host (set by the Vite dev proxy and nginx) wins over Host."""
    host = (forwarded_host or "").split(",")[0].strip() or host
    if not host or not _HOST.match(host):
        return None  # never trust a malformed Host header
    proto = (forwarded_proto or scheme or "http").split(",")[0].strip().lower()
    return f"{'https' if proto == 'https' else 'http'}://{host}"


def set_request_base(base: str | None):
    return _request_base.set(base)


def reset_request_base(token) -> None:
    _request_base.reset(token)


def public_app_url() -> str:
    return (settings.PUBLIC_APP_URL or _request_base.get() or FALLBACK).rstrip("/")


def is_local(url: str) -> bool:
    return bool(re.match(r"^https?://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(/|$)", url))
