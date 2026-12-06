# Restaurant Platform

Multi-restaurant QR ordering, kitchen, billing, stock and CRM platform for Indian restaurants.

| Layer    | Tech |
|----------|------|
| Frontend | React 18 + Vite (JavaScript), React Router, Axios (cookie sessions) |
| Backend  | Python 3.12 + uv, FastAPI, SQLAlchemy 2 async (asyncpg), Pydantic v2, Alembic, PyJWT in an httpOnly cookie |
| Database | PostgreSQL 16 in Docker Desktop: one database `restaurant`, user `postgres` |

- **Spec:** `docs/BLUEPRINT.md`
- **Build plan:** `docs/BUILD_STEPS.md`
- **Rules, status and every command:** `CLAUDE.md`

## Architecture

```
React (Vite) ──/api/v1, cookie rt_session──▶ FastAPI ──▶ PostgreSQL "restaurant" (user postgres)
                                                     routers → services → models
```

### Tenancy
Isolation between restaurants is enforced in the backend. Every restaurant table carries `restaurant_id`, and every service query filters by the signed-in user's restaurant. There is no database-level row security: you chose a single superuser login, and Postgres ignores row-level security for superusers. `tests/test_tenant_isolation.py` checks that restaurant A can never read or change B's data through any endpoint.

### Roles
| Role | Can do (so far) |
|------|-----------------|
| super_admin | Create chains and restaurants (with owner); force-stop or activate a restaurant or a whole chain instantly; reset an owner's password |
| owner | Manage all staff, including managers and other owners |
| manager | Manage waiter, kitchen and cashier accounts; switch staff online/offline |
| cashier, kitchen, waiter | Sign in, start/end their own shift (Online/Offline); their screens arrive in later steps |

## Folder structure
```
backend/
  app/
    main.py config.py db.py deps.py errors.py security.py
    models/  schemas/  services/  routers/   (auth, staff, admin)
    realtime/ jobs/ utils/
  alembic/versions/001_foundation.py
  scripts/seed.py                    (local demo data only, git-ignored)
  pyproject.toml  uv.lock  .python-version   # dependencies + exact versions + Python 3.12 (managed by uv)
  tests/  (real Postgres, separate restaurant_test database)
frontend/
  src/api  src/context/AuthContext.jsx  src/components  src/pages (Login, Dashboard, Staff, Account, admin/Restaurants)
docs/  BLUEPRINT.md  BUILD_STEPS.md
```

## API (`/api/v1`)
| Method | Path | Who |
|--------|------|-----|
| POST | `/auth/login`, `/auth/logout` | anyone |
| GET | `/auth/me` | signed in |
| POST | `/auth/change-password` | signed in |
| GET/POST | `/staff` (`?on_duty=true`) | owner, manager |
| GET/PATCH | `/staff/{user_id}` | owner, manager |
| PATCH | `/staff/me/duty` | any staff (own shift) |
| PATCH | `/staff/{user_id}/duty` | owner, manager |
| POST | `/staff/{user_id}/reset-password` | owner, manager |
| GET/POST | `/admin/groups`, PATCH `/admin/groups/{id}` | super_admin |
| GET/POST | `/admin/restaurants`, GET/PATCH `/admin/restaurants/{id}` | super_admin |
| POST | `/admin/restaurants/{id}/owner/reset-password` | super_admin |
| GET | `/health` | anyone |

Errors always look like `{"error": {"code": "...", "message": "..."}}`.

## Getting started

### 1. Database: Postgres in Docker Desktop
You run Postgres yourself in Docker Desktop. The app needs one database, `restaurant`, with the `postgres` user. To create the container from a terminal (once):
```bash
docker run -d --name restaurant-db --restart unless-stopped \
  -e POSTGRES_PASSWORD=<choose-a-password> -e POSTGRES_DB=restaurant \
  -p 127.0.0.1:5433:5432 -v restaurant-pgdata:/var/lib/postgresql/data postgres:16-alpine
```
After that, start and stop it from Docker Desktop. The data stays in the `restaurant-pgdata` volume. The current container on this Mac is named `restaurant-platform-db-1` and listens on `localhost:5433`.

### 2. Backend and frontend
```bash
cd backend && uv sync                                    # installs Python 3.12 + all deps into .venv (needs uv: brew install uv)
# create backend/.env first (see below)
uv run alembic upgrade head && uv run python -m scripts.seed   # seed = local demo data, not in git
uv run python -m app                                      # http://localhost:8000 (HOST/PORT/RELOAD from .env)
createdb restaurant_test && uv run pytest -q              # tests use their own database (TEST_DB_* env vars)
cd ../frontend && npm install && npm run dev               # http://localhost:5173
```
`backend/.env` (the only env file; git-ignored, never committed):
```ini
DB_HOST=localhost
DB_PORT=5433
DB_USER=postgres
DB_PASSWORD=<your postgres password>
DB_NAME=restaurant
DB_STARTUP_TIMEOUT=5
JWT_SECRET=<openssl rand -hex 32>
JWT_EXPIRE_MINUTES=720
COOKIE_NAME=rt_session
COOKIE_SECURE=false
COOKIE_SAMESITE=lax
COOKIE_DOMAIN=
HOST=127.0.0.1
PORT=8000
RELOAD=true
CORS_ORIGINS=["http://localhost:5173"]
```
The connection URL is built from these values in `app/config.py` (`settings.database_url`; Alembic uses `settings.sync_database_url`).

Demo logins (password `password123`): super admin `admin@platform.example.com`. Staff: restaurant code `spice-garden` or `curry-house`, with username `owner`, `manager`, `cashier`, `kitchen` or `waiter`.
