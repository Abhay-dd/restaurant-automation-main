"""The server must refuse to start when the database is not reachable."""
import asyncio
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings
from app.db_check import DatabaseUnavailable, check_database

BACKEND_DIR = Path(__file__).resolve().parent.parent


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def test_check_passes_when_database_is_up():
    engine = create_async_engine(settings.database_url)
    try:
        await check_database(engine, max_wait=5)
    finally:
        await engine.dispose()


async def test_check_fails_when_nothing_listens():
    engine = create_async_engine(f"postgresql+asyncpg://postgres:secret-pw@127.0.0.1:{free_port()}/restaurant")
    try:
        with pytest.raises(DatabaseUnavailable, match="not running or not reachable") as err:
            await check_database(engine, max_wait=5)
        assert "secret-pw" not in str(err.value)  # password never printed
        assert "***" in str(err.value)
    finally:
        await engine.dispose()


async def test_check_fails_on_wrong_credentials():
    url = settings.database_url.replace("/restaurant_test", "/no_such_database_xyz")
    engine = create_async_engine(url)
    try:
        with pytest.raises(DatabaseUnavailable, match="no_such_database_xyz"):
            await check_database(engine, max_wait=5)
    finally:
        await engine.dispose()


async def test_check_times_out_when_database_hangs():
    """A port that accepts connections but never speaks Postgres: give up after the timeout."""
    held = []  # keep the connections open (and silent) so the client has to wait

    async def hang(reader, writer):
        held.append(writer)

    server = await asyncio.start_server(hang, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    engine = create_async_engine(f"postgresql+asyncpg://postgres:x@127.0.0.1:{port}/restaurant")
    try:
        started = time.monotonic()
        with pytest.raises(DatabaseUnavailable, match="no answer within 0.5s"):
            await check_database(engine, max_wait=0.5)
        assert time.monotonic() - started < 3
    finally:
        await engine.dispose()
        for w in held:
            w.close()
        server.close()


def test_uvicorn_exits_when_database_is_down():
    env = {**os.environ, "DB_HOST": "127.0.0.1", "DB_PORT": str(free_port()), "DB_PASSWORD": "x"}
    proc = subprocess.run(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(free_port())],
        cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode != 0
    assert "Database is not running or not reachable" in proc.stderr
    assert "Application startup failed. Exiting." in proc.stderr
    assert "Uvicorn running on" not in proc.stderr  # never started serving


def test_url_is_built_from_parts_and_escapes_password():
    from app.config import Settings

    s = Settings(DB_HOST="db.local", DB_PORT=6543, DB_USER="postgres", DB_PASSWORD="p@ss:w/rd", DB_NAME="restaurant")
    assert s.database_url == "postgresql+asyncpg://postgres:p%40ss%3Aw%2Frd@db.local:6543/restaurant"
    assert s.sync_database_url.startswith("postgresql+psycopg://postgres:p%40ss%3Aw%2Frd@db.local:6543/")


def test_ssl_setting_adds_the_right_parameter_for_each_driver():
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    parts = dict(DB_HOST="db.example", DB_PORT=5432, DB_USER="u", DB_PASSWORD="pw", DB_NAME="postgres")
    s = Settings(**parts, DB_SSL="require")
    assert s.database_url.endswith("@db.example:5432/postgres?ssl=require")  # asyncpg (app)
    assert s.sync_database_url.endswith("@db.example:5432/postgres?sslmode=require")  # psycopg (Alembic)
    for off in ("", "disable", " Disable "):
        s = Settings(**parts, DB_SSL=off)
        assert "?" not in s.database_url and "?" not in s.sync_database_url  # local Docker: no SSL
    with pytest.raises(ValidationError):
        Settings(**parts, DB_SSL="yes")


def test_refuses_dev_jwt_secret_with_secure_cookies():
    import pytest
    from pydantic import ValidationError

    from app.config import DEV_JWT_SECRET, Settings

    with pytest.raises(ValidationError, match="JWT_SECRET is still the development default"):
        Settings(COOKIE_SECURE=True, JWT_SECRET=DEV_JWT_SECRET)
    assert Settings(COOKIE_SECURE=True, JWT_SECRET="a-real-secret-" * 4).COOKIE_SECURE
    assert Settings(COOKIE_SECURE=False, JWT_SECRET=DEV_JWT_SECRET)  # local development is fine


def test_render_listens_on_all_interfaces_and_its_port(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("PORT", "10000")
    s = Settings(HOST="127.0.0.1")
    assert (s.HOST, s.PORT) == ("0.0.0.0", 10000)
    monkeypatch.delenv("RENDER")
    assert Settings(HOST="127.0.0.1").HOST == "127.0.0.1"  # locally: this machine only


def test_server_trusts_forwarded_headers_from_configured_proxies(monkeypatch):
    import app.__main__ as entry
    from app.config import Settings

    monkeypatch.setattr(entry, "settings", Settings(FORWARDED_ALLOW_IPS="*"))
    opts = entry.server_options()
    assert opts["proxy_headers"] is True and opts["forwarded_allow_ips"] == "*"
