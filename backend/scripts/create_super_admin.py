"""Create the platform's first super admin, on whichever database backend/.env points to.

Run from backend/:  uv run python -m scripts.create_super_admin

Asks for an email and a password (typed twice, hidden). It does nothing if a super admin already exists,
and it never prints the password.
"""
import asyncio
import getpass
import re
import sys

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal, engine
from app.models import User
from app.security import hash_password

MIN_PASSWORD, MAX_PASSWORD = 8, 128  # same limits as the app's password fields
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AlreadyExists(Exception):
    pass


def check_input(email: str, password: str) -> str | None:
    """Return a plain-words problem with the input, or None if it is fine."""
    if not EMAIL.match(email) or len(email) > 255:
        return "That does not look like an email address."
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        return f"The password must be {MIN_PASSWORD} to {MAX_PASSWORD} characters."
    return None


async def create_super_admin(db: AsyncSession, email: str, password: str, name: str = "Super admin") -> User:
    """Create the first super admin. Raises AlreadyExists if any super admin (or this email) is already there."""
    email = email.strip().lower()
    if await db.scalar(select(User.id).where(User.is_super_admin.is_(True)).limit(1)):
        raise AlreadyExists("A super admin already exists, so nothing was created.")
    if await db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise AlreadyExists("A user with that email already exists, so nothing was created.")
    user = User(name=name, email=email, password_hash=hash_password(password), is_super_admin=True)
    db.add(user)
    await db.commit()
    return user


async def _exists() -> bool:
    async with SessionLocal() as db:
        found = await db.scalar(select(User.id).where(User.is_super_admin.is_(True)).limit(1))
    await engine.dispose()
    return found is not None


async def _create(email: str, password: str) -> None:
    try:
        async with SessionLocal() as db:
            await create_super_admin(db, email, password)
    finally:
        await engine.dispose()


def main() -> int:
    if asyncio.run(_exists()):
        print("A super admin already exists, so nothing was created.")
        return 0
    email = input("Super admin email: ").strip().lower()
    password = getpass.getpass("Password (hidden): ")
    if problem := check_input(email, password):
        print(problem)
        return 1
    if getpass.getpass("Password again (hidden): ") != password:
        print("The two passwords do not match. Nothing was created.")
        return 1
    try:
        asyncio.run(_create(email, password))
    except AlreadyExists as exc:
        print(exc)
        return 0
    print(f"Super admin created: {email}. Sign in with this email and the password you typed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
