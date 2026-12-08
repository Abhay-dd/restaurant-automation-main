"""Test setup: a REAL PostgreSQL database (restaurant_test).

- Kept apart from the dev database: TEST_DB_* environment variables, default restaurant_test on the
  local Homebrew Postgres (port 5432), so the Docker database only ever holds "restaurant".
- The schema is rebuilt once per run by running the Alembic migrations, so they are under test too.
- Every test starts from the same world: group G with restaurants A and B, one member per role
  in each, plus a super admin.
"""
import os

# Set every DB_* explicitly: environment variables override backend/.env, so tests never touch the dev DB.
os.environ.update(
    JOBS_ENABLED="false",
    DB_HOST=os.environ.get("TEST_DB_HOST", "localhost"),
    DB_PORT=os.environ.get("TEST_DB_PORT", "5432"),
    DB_USER=os.environ.get("TEST_DB_USER", os.environ.get("USER", "postgres")),
    DB_PASSWORD=os.environ.get("TEST_DB_PASSWORD", ""),
    DB_NAME=os.environ.get("TEST_DB_NAME", "restaurant_test"),
    DB_SSL=os.environ.get("TEST_DB_SSL", ""),  # never inherit DB_SSL=require from a hosted-database .env
    JWT_SECRET="test-secret-test-secret-test-secret-123",
    COOKIE_SECURE="false",
    BCRYPT_ROUNDS="4",
)

from dataclasses import dataclass, field  # noqa: E402
from uuid import UUID  # noqa: E402

import httpx  # noqa: E402
import psycopg  # noqa: E402
import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ChainSubOwner, Group, Membership, OutletScope, Restaurant, Role, User  # noqa: E402
from app.security import hash_password  # noqa: E402

PASSWORD = "password123"
SYNC_DSN = settings.sync_database_url.replace("postgresql+psycopg://", "postgresql://", 1)
ROLES = [r.value for r in Role]


@pytest.fixture(scope="session", autouse=True)
def database():
    with psycopg.connect(SYNC_DSN, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS public CASCADE")
        conn.execute("CREATE SCHEMA public")
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    cfg.attributes["url"] = settings.sync_database_url
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    yield


def configure_whatsapp(group_id: UUID, token: str = "test-token-0000000000001234", number: str = "123") -> None:
    """Store the chain's WhatsApp key the way the configuration page does (encrypted), straight in the DB."""
    from app.utils import secret_box

    with psycopg.connect(SYNC_DSN, autocommit=True) as conn:
        conn.execute("DELETE FROM whatsapp_configs WHERE group_id = %s", (group_id,))
        conn.execute(
            "INSERT INTO whatsapp_configs (id, group_id, token_encrypted, token_last4, phone_number_id)"
            " VALUES (gen_random_uuid(), %s, %s, %s, %s)",
            (group_id, secret_box.encrypt(token, group_id.bytes), token[-4:], number))


@dataclass
class World:
    group_id: UUID
    restaurants: dict[str, UUID] = field(default_factory=dict)  # "A" / "B" -> id
    slugs: dict[str, str] = field(default_factory=dict)
    users: dict[tuple[str, str], UUID] = field(default_factory=dict)  # ("A", "waiter") -> user id
    phones: dict[tuple[str, str], str] = field(default_factory=dict)
    super_admin_id: UUID | None = None
    master_id: UUID | None = None  # Group G's master owner (username `master` at both outlets)


@pytest.fixture
async def world() -> World:
    with psycopg.connect(SYNC_DSN, autocommit=True) as conn:
        conn.execute(
            "TRUNCATE crm_settings, whatsapp_configs, routing_rules, directive_recipients, directives, media,"
            " whatsapp_messages, campaigns, order_items, orders,"
            " stock_movements, consent_events, bill_lines, bills, bill_counters, customers, expenses,"
            " recipe_lines, ingredients, audit_log, staff_shifts, dining_tables, dishes, categories,"
            " outlet_scopes, chain_sub_owners, pending_outlets, chain_versions,"
            " memberships, users, restaurants, groups CASCADE"
        )

    pw = hash_password(PASSWORD)
    async with SessionLocal() as db:
        # Group G: one master owner with access to both outlets; each outlet's own owner is its sub-owner
        master = User(name="G master", email="master@g.example.com", password_hash=pw)
        admin = User(name="Super Admin", email="admin@platform.example.com", password_hash=pw, is_super_admin=True)
        db.add_all([master, admin])
        await db.flush()
        group = Group(name="Group G", kind="chain", owner_user_id=master.id)
        db.add(group)
        created: dict = {}
        for key, prefix in (("A", "98"), ("B", "97")):
            restaurant = Restaurant(group=group, name=f"Restaurant {key}", slug=f"rest-{key.lower()}")
            db.add(restaurant)
            created[key] = restaurant
            for i, role in enumerate(Role):
                phone = f"{prefix}0000000{i}"
                user = User(
                    name=f"{key} {role.value}",
                    email=f"{role.value}@{key.lower()}.example.com" if role == Role.owner else None,
                    phone=phone,
                    password_hash=pw,
                )
                db.add_all([user, Membership(user=user, restaurant=restaurant, role=role, username=role.value)])
                created[(key, role.value)] = (user, phone)
            db.add(Membership(user=master, restaurant=restaurant, role=Role.owner, username="master"))
        await db.flush()
        for key in ("A", "B"):
            sub = ChainSubOwner(group_id=group.id, user_id=created[(key, "owner")][0].id, username="owner",
                                region=f"Region {key}")
            db.add(sub)
            await db.flush()
            db.add(OutletScope(restaurant_id=created[key].id, group_id=group.id, sub_owner_id=sub.id))
        await db.commit()  # ids are assigned at flush time; the outlet-owner rules are checked here

        w = World(group_id=group.id, super_admin_id=admin.id, master_id=master.id)
        for key in ("A", "B"):
            w.restaurants[key] = created[key].id
            w.slugs[key] = created[key].slug
            for role in Role:
                user, phone = created[(key, role.value)]
                w.users[(key, role.value)] = user.id
                w.phones[(key, role.value)] = phone
    return w


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.fixture
async def anon():
    async with _client() as c:
        yield c


@pytest.fixture
async def login(world):
    """login("A", "manager") -> client holding that user's session cookie. login(None, "super_admin")."""
    clients: list[httpx.AsyncClient] = []

    async def _login(key: str | None, role: str) -> httpx.AsyncClient:
        c = _client()
        clients.append(c)
        if role == "super_admin":
            body = {"identifier": "admin@platform.example.com", "password": PASSWORD}
        else:
            body = {"identifier": role, "password": PASSWORD, "restaurant_slug": world.slugs[key]}
        r = await c.post("/api/v1/auth/login", json=body)
        assert r.status_code == 200, r.text
        return c

    yield _login
    for c in clients:
        await c.aclose()


@pytest.fixture(scope="session", autouse=True)
async def dispose_engines():
    yield
    await engine.dispose()
