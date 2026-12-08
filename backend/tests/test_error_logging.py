"""Every failed API call is logged on the server (method, path, status, code, message), never with secrets."""
import logging

import pytest

LOGGER = "uvicorn.error"


async def test_failed_login_is_logged_without_the_password(anon, world, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    r = await anon.post("/api/v1/auth/login", json={"identifier": "nobody", "password": "Secret-Pass-123"})
    assert r.status_code == 401
    lines = [m for m in caplog.messages if m.startswith("API 401 POST /api/v1/auth/login")]
    assert lines and "INVALID_CREDENTIALS" in lines[0] and " ms)" in lines[0]
    assert "Secret-Pass-123" not in caplog.text


async def test_validation_errors_log_field_names_not_values(anon, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    r = await anon.post("/api/v1/auth/login", json={"identifier": "x", "password": "p" * 500})
    assert r.status_code == 422
    line = next(m for m in caplog.messages if m.startswith("API 422 POST /api/v1/auth/login"))
    assert "VALIDATION_ERROR" in line and "password" in line and "p" * 50 not in caplog.text


async def test_unknown_route_and_auth_errors_are_logged(anon, caplog):
    caplog.set_level(logging.WARNING, logger=LOGGER)
    assert (await anon.get("/api/v1/no-such-route")).status_code == 404
    assert (await anon.get("/api/v1/auth/me")).status_code == 401
    assert any(m.startswith("API 404 GET /api/v1/no-such-route -> ROUTE_NOT_FOUND") for m in caplog.messages)
    assert any(m.startswith("API 401 GET /api/v1/auth/me") for m in caplog.messages)


async def test_unexpected_crash_logs_traceback_and_returns_json_500(anon, caplog, monkeypatch):
    from app.routers import auth as auth_router

    async def boom(*_a, **_k):
        raise RuntimeError("kaboom for the test")

    monkeypatch.setattr(auth_router.auth_service, "login", boom)
    caplog.set_level(logging.ERROR, logger=LOGGER)
    r = await anon.post("/api/v1/auth/login", json={"identifier": "x", "password": "y"})
    assert r.status_code == 500 and r.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "kaboom" not in r.text  # no internals in the response
    rec = next(x for x in caplog.records if x.getMessage().startswith("API 500 POST /api/v1/auth/login"))
    assert rec.exc_info and "kaboom for the test" in caplog.text  # full traceback in the log


@pytest.fixture(autouse=True)
def _propagate():
    # uvicorn's logger may not propagate to the root logger that caplog listens on
    lg = logging.getLogger(LOGGER)
    old = lg.propagate
    lg.propagate = True
    yield
    lg.propagate = old
