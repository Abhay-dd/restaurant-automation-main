"""Sessions never drop mid-shift: an active session's cookie is renewed (sliding expiry), within an absolute cap,
and never renewed for revoked, suspended or failed requests."""
import time

import jwt

from app.config import settings
from app.security import create_session_token


def _cookie(r) -> str | None:
    for v in r.headers.get_list("set-cookie"):
        if v.startswith(f"{settings.COOKIE_NAME}="):
            return v.split(";", 1)[0].split("=", 1)[1]
    return None


async def test_active_session_is_renewed(world, login, monkeypatch):
    c = await login("A", "waiter")
    first = jwt.decode(c.cookies[settings.COOKIE_NAME], options={"verify_signature": False})
    r = await c.get("/api/v1/auth/me")
    assert _cookie(r) is None  # fresh cookie: nothing to renew

    monkeypatch.setattr(settings, "SESSION_RENEW_AFTER_MINUTES", -1)  # every session is now "old"
    r = await c.get("/api/v1/menu/dishes")
    renewed = _cookie(r)
    assert r.status_code == 200 and renewed
    claims = jwt.decode(renewed, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    assert claims["sub"] == first["sub"] and claims["rid"] == first["rid"] and claims["tv"] == first["tv"]
    assert claims["lt"] == first["lt"] and claims["exp"] >= first["exp"]  # login time kept, expiry pushed out

    # no renewal on a refused request
    assert _cookie(await c.get("/api/v1/staff")) is None  # waiter -> 403
    # logout clears the cookie; the middleware never re-sets it
    r = await c.post("/api/v1/auth/logout")
    assert all("Max-Age=0" in v or 'rt_session=""' in v for v in r.headers.get_list("set-cookie"))


async def test_absolute_cap_and_revocation_still_apply(world, login, anon, monkeypatch):
    monkeypatch.setattr(settings, "SESSION_RENEW_AFTER_MINUTES", -1)
    old = create_session_token(world.users[("A", "waiter")], world.restaurants["A"], 0,
                               login_at=int(time.time()) - 8 * 86400)
    anon.cookies.set(settings.COOKIE_NAME, old)
    r = await anon.get("/api/v1/auth/me")
    assert r.status_code == 401  # 8 days after login, even though the cookie itself is unexpired

    c = await login("A", "waiter")
    m = await login("A", "manager")
    await m.patch(f"/api/v1/staff/{world.users[('A', 'waiter')]}", json={"active": False})
    r = await c.get("/api/v1/auth/me")
    assert r.status_code == 401 and _cookie(r) is None

    k = await login("A", "kitchen")
    admin = await login(None, "super_admin")
    await admin.patch(f"/api/v1/admin/restaurants/{world.restaurants['A']}", json={"active": False})
    r = await k.get("/api/v1/auth/me")
    assert r.status_code == 403 and _cookie(r) is None
