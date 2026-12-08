"""scripts/create_super_admin.py: creates the first super admin only, and that account can sign in."""
import pytest
from sqlalchemy import update

from app.db import SessionLocal
from app.models import User
from scripts.create_super_admin import AlreadyExists, check_input, create_super_admin


async def test_refuses_when_a_super_admin_already_exists(world):
    async with SessionLocal() as db:
        with pytest.raises(AlreadyExists):
            await create_super_admin(db, "second@platform.example.com", "another-pass-1")


async def test_creates_the_first_super_admin_who_can_sign_in(world, anon):
    async with SessionLocal() as db:  # a fresh platform: no super admin yet
        await db.execute(update(User).where(User.is_super_admin.is_(True)).values(is_super_admin=False))
        await db.commit()
        with pytest.raises(AlreadyExists):  # an email already in use is refused too
            await create_super_admin(db, "ADMIN@platform.example.com", "first-admin-pass")
        user = await create_super_admin(db, " Boss@Platform.Example.com ", "first-admin-pass")
        assert user.is_super_admin and user.email == "boss@platform.example.com"
        assert "first-admin-pass" not in user.password_hash
    body = {"identifier": "boss@platform.example.com", "password": "first-admin-pass"}
    r = await anon.post("/api/v1/auth/login", json=body)
    assert r.status_code == 200, r.text
    async with SessionLocal() as db:
        with pytest.raises(AlreadyExists):  # only the first one
            await create_super_admin(db, "third@platform.example.com", "third-admin-pass")


def test_input_checks():
    assert check_input("boss@platform.example.com", "long-enough") is None
    assert check_input("not-an-email", "long-enough")
    assert check_input("boss@platform.example.com", "short")
