# CLAUDE.md

## PROJECT
Multi-restaurant QR ordering, kitchen, billing, stock and CRM platform for Indian restaurants.
- `backend/`: FastAPI server (source of truth for the API contract).
- `frontend/`: React + Vite (JavaScript) app. It is ours to change: when the API changes, update the frontend in the same step.
- `docs/BLUEPRINT.md`: product spec (roles matrix, ordering + notes flow, force-stop rules, 6-item menu/recipe dataset). **Where it differs from BUILD_STEPS.md, the blueprint wins**; see its "Implementation notes". BUILD_STEPS refers to blueprint sections 6, 14 and 18, which don't exist: use the blueprint's role/workflow text and ask about details (billing format, CRM rules) before steps 5 and 10.
- Build plan: `docs/BUILD_STEPS.md` (steps 0–11). Do one step at a time.

## STACK
Python 3.12 (pinned in `backend/.python-version`, installed and managed by **uv**), FastAPI, Pydantic v2 (strict models), SQLAlchemy 2 async + asyncpg, Alembic, PostgreSQL 16: **dev DB = a Postgres container the user starts manually in Docker Desktop** (localhost:5433, database `restaurant`, user `postgres`; no other users or databases; password only in `backend/.env`). No Dockerfile or docker-compose (user decision): the backend and frontend run on the Mac. Tests use a separate throwaway DB: `TEST_DB_HOST/PORT/USER/PASSWORD/NAME`, default `restaurant_test` on Homebrew Postgres :5432, python-socketio (namespaces `/staff`, `/track`), PyJWT in an httpOnly cookie with a `token_version` claim, ReportLab + Noto Sans, APScheduler, pytest + httpx against a REAL PostgreSQL (no mocks, no SQLite).
Frontend: React 18, Vite, React Router, Axios (`withCredentials`, no tokens in localStorage).

## HARD RULES
1. **Tenancy (application-enforced):** every tenant table has `restaurant_id NOT NULL`, and every service query on tenant data filters by `principal.restaurant_id`. The user's decision: one database (`restaurant`), one login (`postgres` superuser), **no row-level security** (Postgres bypasses RLS for superusers anyway). So a missing filter is a data leak: every new tenant endpoint gets a cross-restaurant case in `tests/test_tenant_isolation.py` (A's session + B's ids → 404, no B data in the body).
2. **Money** is integer paise internally; responses use rupees. Server sets all prices. Guests send dish ids + quantities only. No `float` for money anywhere.
3. Orders copy dish name and price at order time.
4. **Idempotency keys** on orders, bills, stock entries (unique constraint; a retry returns the original result).
5. **Bill numbers** per restaurant per financial year (April–March) from a counter row locked `SELECT … FOR UPDATE` inside the payment transaction. No gaps.
6. Stock and loyalty are **append-only ledgers** (DB trigger blocks UPDATE/DELETE). Cached totals must be rebuildable.
7. **Socket events** carry no prices and no items. Screens refetch via role-filtered REST. Publish only after commit.
8. **Sessions:** JWT in httpOnly cookie with `token_version`; deactivate or password reset bumps it and drops sockets.
9. Users link to restaurants through `memberships (user_id, restaurant_id, role)` so a group owner can have several restaurants.
10. A CRM/WhatsApp failure must never delay or fail a payment.
11. Public guest routes use unguessable tokens; unknown tokens return identical 404s. Rate limit per table token, not per IP.
12. GST undecided: bill tax fields (`gstin`, tax lines) stay nullable so GST can be enabled without a migration rewrite.

## LAYERS
routers (auth, role check, call service) → services (all business rules + transactions) → models. No business logic in routers.

## WORKFLOW
- Git: never commit secrets, dummy/demo data or its scripts (`backend/scripts/seed*.py`, `scripts/local/`, `seed_data/`, DB dumps), `yarn.lock` (npm project), caches or build output. These are covered in `.gitignore`. Test fixtures in `tests/` are not dummy data and are committed.
- Small steps; tests at HTTP level; run them. Never claim something works without test output.
- Update **Status** below at the end of each step; record exact commands under **Commands** as they are created.
- If a test fails: fix the code, never weaken the test.

## Status
- Step 0: CLAUDE.md, docs/BUILD_STEPS.md, docs/BLUEPRINT.md.
- Containerization removed at the user's request (Dockerfiles, compose, nginx). Postgres is run manually in Docker Desktop. Build step 8 (deploy) uses systemd + nginx on the server, not Docker.
- **Step 1 done**:
  - Async SQLAlchemy; one engine and one login. `backend/.env` holds `DB_HOST/DB_PORT/DB_USER/DB_PASSWORD/DB_NAME`. `app/config.py` builds the URL (`settings.database_url` for asyncpg, `settings.sync_database_url` for Alembic) with `URL.create`, which escapes special characters in the password. Never store a full URL in .env.
  - Env files: only `backend/.env` (user decision): no `.env.example` anywhere. The frontend needs no env file: it calls `/api` through the Vite proxy (optional `VITE_API_URL` overrides the API origin). Its keys are documented in the README.
  - Migration 001: groups, restaurants, users, memberships; UUID primary keys. (RLS and the 3-role setup were removed at the user's request.)
  - Cookie sessions (`rt_session`, token_version), staff management including the online/offline toggle, and super admin force-stop/activate for restaurants and chains.
  - Frontend: Login, Dashboard, Staff, Admin (Restaurants) and Account pages.
- Startup guard: `app/db_check.py`, called from the FastAPI lifespan in `main.py`, runs `SELECT 1` within `DB_STARTUP_TIMEOUT` (default 5s). If it fails, one CRITICAL line is logged and uvicorn exits with code 3 ("Application startup failed. Exiting."). Covered by `tests/test_startup.py`; 196 tests.
- How tenancy works: `deps.get_principal` resolves the membership for (user, restaurant from the token); services filter every query by `principal.restaurant_id`. Super admin services are deliberately cross-restaurant.
- Old menu/tables/orders/kitchen/billing modules were removed; they get rebuilt in steps 2, 3 and 5.
- After Step 1: own Online/Offline toggle (`PATCH /staff/me/duty`, any staff role; `on_duty` added to the session payload) plus a sidebar shift button. Now 191 tests (raw-RLS tests removed along with RLS).
- Decided (blueprint): stock is deducted when the cashier finalizes the bill, not on order approval. Kitchen statuses are `preparing`/`ready`. Notes are item- and order-level, never priced. Force-stop also blocks guest QR routes. Step 2 seeds blueprint §4's 6-item menu.

## Commands
```bash
# DB: the user runs Postgres in Docker Desktop (container restaurant-platform-db-1, localhost:5433). To create one from scratch:
docker run -d --name restaurant-db --restart unless-stopped \
  -e POSTGRES_PASSWORD=<choose-a-password> -e POSTGRES_DB=restaurant \
  -p 127.0.0.1:5433:5432 -v restaurant-pgdata:/var/lib/postgresql/data postgres:16-alpine
# backend/.env: create by hand (keys listed in README); it is the only env file
createdb restaurant_test                                  # once, on Homebrew Postgres: test database (wiped by pytest)

# Backend (from backend/). Dependencies live in pyproject.toml, exact versions in uv.lock. No requirements.txt.
uv sync                                          # create/update .venv (Python 3.12, incl. dev tools)
uv add <pkg>   /   uv add --dev <pkg>            # add a dependency (updates pyproject.toml + uv.lock)
uv run alembic upgrade head                      # migrate
uv run alembic revision -m "002 ..."             # new migration (tenant tables: restaurant_id NOT NULL + index)
uv run python -m scripts.seed                    # demo data (LOCAL ONLY: scripts/seed*.py is git-ignored, never commit dummy data)
uv run python -m app                             # run on HOST:PORT from .env (8000), RELOAD=true for dev; exits if the DB is unreachable
uv run pytest -q                                 # test (rebuilds restaurant_test from migrations)
uv run ruff check .                              # lint

# Frontend (from frontend/)
npm install && npm run dev                # http://localhost:5173, proxies /api -> :8000
npm run build
```

Demo logins (password `password123`): super admin `admin@platform.example.com`. Staff: restaurant code `spice-garden` or `curry-house`, with username `waiter|kitchen|cashier|manager|owner`.
