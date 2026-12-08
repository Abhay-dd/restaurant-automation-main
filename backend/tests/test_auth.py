from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import update

from app.config import settings
from app.db import SessionLocal
from app.models import Group, Membership, Restaurant, User
from tests.conftest import PASSWORD, ROLES

LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
INVALID = {"error": {"code": "INVALID_CREDENTIALS", "message": "Incorrect login details"}}


@pytest.mark.parametrize("role", ROLES)
async def test_login_by_username_every_role(world, anon, role):
    r = await anon.post(LOGIN, json={"identifier": role, "password": PASSWORD, "restaurant_slug": "rest-a"})
    assert r.status_code == 200
    body = r.json()
    assert body["role"] == role
    assert body["restaurant"]["slug"] == "rest-a"
    assert body["group"]["name"] == "Group G"
    assert "password_hash" not in r.text
    cookie = r.headers["set-cookie"]
    assert settings.COOKIE_NAME in cookie and "HttpOnly" in cookie and "samesite=lax" in cookie.lower()


async def test_login_by_phone_with_prefix(world, anon):
    phone = world.phones[("A", "waiter")]
    r = await anon.post(LOGIN, json={"identifier": f"+91 {phone}", "password": PASSWORD, "restaurant_slug": "rest-a"})
    assert r.status_code == 200 and r.json()["role"] == "waiter"


async def test_login_by_email_owner_and_super_admin(world, anon):
    r = await anon.post(LOGIN, json={"identifier": "OWNER@a.example.com", "password": PASSWORD})
    assert r.status_code == 200 and r.json()["role"] == "owner"
    r = await anon.post(LOGIN, json={"identifier": "admin@platform.example.com", "password": PASSWORD})
    assert r.status_code == 200
    assert r.json()["role"] == "super_admin" and r.json()["restaurant"] is None


async def test_same_username_logs_into_the_right_restaurant(world, anon):
    r = await anon.post(LOGIN, json={"identifier": "waiter", "password": PASSWORD, "restaurant_slug": "rest-b"})
    assert r.json()["restaurant"]["slug"] == "rest-b"
    assert r.json()["user"]["id"] == str(world.users[("B", "waiter")])


async def _deactivate_user(w):
    async with SessionLocal() as db:
        await db.execute(update(User).where(User.id == w.users[("A", "waiter")]).values(active=False))
        await db.commit()


async def _deactivate_membership(w):
    async with SessionLocal() as db:
        await db.execute(
            update(Membership).where(Membership.user_id == w.users[("A", "waiter")]).values(active=False)
        )
        await db.commit()


async def _deactivate_restaurant(w):
    async with SessionLocal() as db:
        await db.execute(update(Restaurant).where(Restaurant.id == w.restaurants["A"]).values(active=False))
        await db.commit()


async def _deactivate_group(w):
    async with SessionLocal() as db:
        await db.execute(update(Group).where(Group.id == w.group_id).values(active=False))
        await db.commit()


async def _noop(w):
    pass


@pytest.mark.parametrize(
    "setup, body",
    [
        (_noop, {"identifier": "waiter", "password": "wrong-password", "restaurant_slug": "rest-a"}),
        (_noop, {"identifier": "nobody", "password": PASSWORD, "restaurant_slug": "rest-a"}),
        (_noop, {"identifier": "waiter", "password": PASSWORD, "restaurant_slug": "no-such-place"}),
        (_noop, {"identifier": "waiter", "password": PASSWORD}),  # username without restaurant code
        (_noop, {"identifier": "ghost@nowhere.example.com", "password": PASSWORD}),
        (_noop, {"identifier": "owner@a.example.com", "password": PASSWORD, "restaurant_slug": "rest-b"}),
        (_deactivate_user, {"identifier": "waiter", "password": PASSWORD, "restaurant_slug": "rest-a"}),
        (_deactivate_membership, {"identifier": "waiter", "password": PASSWORD, "restaurant_slug": "rest-a"}),
        (_deactivate_restaurant, {"identifier": "waiter", "password": PASSWORD, "restaurant_slug": "rest-a"}),
        (_deactivate_group, {"identifier": "waiter", "password": PASSWORD, "restaurant_slug": "rest-a"}),
    ],
    ids=[
        "wrong-password", "unknown-user", "unknown-slug", "no-slug", "unknown-email", "email-other-restaurant",
        "inactive-user", "inactive-membership", "inactive-restaurant", "inactive-group",
    ],
)
async def test_login_failures_are_identical(world, anon, setup, body):
    await setup(world)
    r = await anon.post(LOGIN, json=body)
    assert r.status_code == 401
    assert r.json() == INVALID
    assert "set-cookie" not in r.headers


async def test_login_validation_error_format(world, anon):
    r = await anon.post(LOGIN, json={"identifier": "", "password": PASSWORD, "extra": 1})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


async def test_me_requires_session(world, anon):
    r = await anon.get(ME)
    assert r.status_code == 401 and r.json()["error"]["code"] == "UNAUTHENTICATED"


async def test_me_and_logout(world, login):
    c = await login("A", "cashier")
    r = await c.get(ME)
    assert r.status_code == 200 and r.json()["role"] == "cashier"
    r = await c.post("/api/v1/auth/logout")
    assert r.status_code == 204
    assert (await c.get(ME)).status_code == 401


async def test_change_password_invalidates_old_sessions(world, login, anon):
    c = await login("A", "waiter")
    other_device = await login("A", "waiter")
    r = await c.post(
        "/api/v1/auth/change-password", json={"current_password": PASSWORD, "new_password": "new-password-1"}
    )
    assert r.status_code == 204
    assert (await c.get(ME)).status_code == 200  # caller got a fresh cookie
    assert (await other_device.get(ME)).status_code == 401  # token_version bumped
    old = await anon.post(LOGIN, json={"identifier": "waiter", "password": PASSWORD, "restaurant_slug": "rest-a"})
    assert old.status_code == 401
    new = await anon.post(
        LOGIN, json={"identifier": "waiter", "password": "new-password-1", "restaurant_slug": "rest-a"}
    )
    assert new.status_code == 200


async def test_change_password_wrong_current(world, login):
    c = await login("A", "waiter")
    r = await c.post(
        "/api/v1/auth/change-password", json={"current_password": "nope-nope", "new_password": "new-password-1"}
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "WRONG_PASSWORD"


async def test_super_admin_change_password(world, login):
    c = await login(None, "super_admin")
    r = await c.post(
        "/api/v1/auth/change-password", json={"current_password": PASSWORD, "new_password": "new-password-1"}
    )
    assert r.status_code == 204
    assert (await c.get(ME)).json()["role"] == "super_admin"


def _token(world, **overrides):
    claims = {
        "sub": str(world.users[("A", "owner")]),
        "rid": str(world.restaurants["A"]),
        "tv": 0,
        "exp": datetime.now(UTC) + timedelta(hours=1),
    }
    claims.update(overrides)
    return jwt.encode(claims, settings.JWT_SECRET, algorithm="HS256")


async def test_handmade_valid_token_works(world, anon):
    anon.cookies.set(settings.COOKIE_NAME, _token(world))
    assert (await anon.get(ME)).status_code == 200


@pytest.mark.parametrize("case", ["expired", "tampered", "wrong-secret", "old-version", "garbage", "other-rid"])
async def test_bad_tokens_rejected(world, anon, case):
    token = {
        "expired": lambda: _token(world, exp=datetime.now(UTC) - timedelta(seconds=1)),
        "tampered": lambda: _token(world)[:-3] + "abc",
        "wrong-secret": lambda: jwt.encode(
            {"sub": str(world.users[("A", "owner")]), "rid": str(world.restaurants["A"]), "tv": 0,
             "exp": datetime.now(UTC) + timedelta(hours=1)}, "x" * 40, algorithm="HS256"),
        "old-version": lambda: _token(world, tv=-1),
        "garbage": lambda: "not-a-jwt",
        # A's owner claiming restaurant B: no membership visible under B's RLS context.
        "other-rid": lambda: _token(world, rid=str(world.restaurants["B"])),
    }[case]()
    anon.cookies.set(settings.COOKIE_NAME, token)
    r = await anon.get(ME)
    assert r.status_code == 401


async def test_staff_token_cannot_claim_super_admin(world, anon):
    anon.cookies.set(settings.COOKIE_NAME, _token(world, rid=None))
    assert (await anon.get(ME)).status_code == 401


async def test_deactivated_user_session_dropped(world, login):
    c = await login("A", "waiter")
    await _deactivate_user(world)
    assert (await c.get(ME)).status_code == 401


async def test_password_reset_by_manager_drops_session(world, login):
    waiter = await login("A", "waiter")
    manager = await login("A", "manager")
    uid = world.users[("A", "waiter")]
    r = await manager.post(f"/api/v1/staff/{uid}/reset-password", json={"password": "reset-pass-1"})
    assert r.status_code == 204
    assert (await waiter.get(ME)).status_code == 401


async def test_edit_own_profile(world, login, anon):
    c = await login("A", "waiter")
    r = await c.patch("/api/v1/auth/me", json={"name": "Waiter Raju", "phone": "99999 88888"})
    assert r.status_code == 200 and r.json()["user"]["name"] == "Waiter Raju"
    assert (await c.get("/api/v1/auth/me")).json()["user"]["phone"] == "9999988888"
    r = await anon.post("/api/v1/auth/login", json={"identifier": "9999988888", "password": "password123",
                                                    "restaurant_slug": "rest-a"})
    assert r.status_code == 200
    r = await c.patch("/api/v1/auth/me", json={"phone": world.phones[("A", "kitchen")]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "PHONE_TAKEN"
    assert (await c.patch("/api/v1/auth/me", json={"role": "owner"})).status_code == 422


async def test_unknown_route_says_restart(anon):
    r = await anon.get("/api/v1/no-such-feature")
    assert r.status_code == 404 and r.json()["error"]["code"] == "ROUTE_NOT_FOUND"
    assert "restart the backend" in r.json()["error"]["message"]
