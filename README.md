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
| Role | Can do |
|------|--------|
| super_admin | Create chains and restaurants (with owner); force-stop or activate a restaurant or a whole chain instantly (blocks every staff and guest endpoint on the next request); subscription record; audit log |
| owner | Manage managers and floor staff; read menu, tables, inventory, bills; void bills; overhead bills, profit, customers + cohorts, campaigns (read), operational hub; consolidated view of every location they own |
| manager | Manage waiter/kitchen/cashier accounts and shifts; menu (with Half/Quarter portions), tables + QR, inventory + recipes + stock; orders and kitchen; POS billing with discount and void; overhead bills, profit, customers, CRM threshold, WhatsApp campaigns, hub |
| cashier | POS: tap a table to bill its Ready/Served orders, add extra dishes, complete payment (stock auto-deducts, customer captured, PDF bill sent on WhatsApp), today's totals |
| kitchen | Kitchen display (Pending → Cooking → Ready, no prices); mark dishes out of stock from the kitchen screen (ordering stops for guests and waiters); read inventory and recipes |
| waiter | Own shift (Online/Offline); take table orders with portions and notes; "order ready" alerts (banner + sound); mark orders served; cancel with a reason |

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
| GET/POST | `/admin/chains`, GET/PATCH `/admin/chains/{id}` (chain name + owner, outlets now or pending, settlement) | super_admin |
| POST/DELETE | `/admin/chains/{id}/outlets`, `/pending/{pid}/provision`, DELETE `/pending/{pid}` | super_admin |
| POST | `/admin/chains/{id}/relink`, `/admin/chains/{id}/merge` (versioned; nothing deleted) | super_admin |
| GET | `/admin/chains/{id}/ledger?start=&end=` (consolidated, live) | super_admin |
| GET/POST/PATCH | `/admin/independents`, `/admin/independents/{restaurant_id}` (single venue, no chain fields) | super_admin |
| PATCH | `/auth/me` (own name, phone) | signed in |
| GET | `/staff/shifts` | owner, manager |
| GET/POST/PATCH | `/menu/categories`, `/menu/dishes`, PATCH `/menu/dishes/{id}/availability`, POST `/menu/sample` | all staff read; manager writes; kitchen sold-out |
| PUT | `/menu/categories/order`, `/menu/dishes/order` (drag-and-drop), POST `/menu/images` (photo file as the body: JPG/PNG/WebP ≤ 5 MB) | manager |
| GET | `/public/media/{id}` (dish photos) | anyone |
| GET/POST/PATCH | `/tables`, POST `/tables/bulk`, `/tables/{id}/regenerate-token`, GET `/tables/{id}/qr?format=png\|svg` | all staff read; manager writes |
| GET/POST/PATCH | `/ingredients`, POST `/stock/purchase\|waste\|count`, `/stock/rebuild`, GET `/stock/movements` | manager writes; owner, kitchen read |
| GET/PUT | `/recipes`, `/recipes/{dish_id}`, POST `/recipes/sample` | manager writes; owner, kitchen read |
| POST/GET | `/bills`, GET `/bills/summary`, `/bills/{id}`, POST `/bills/{id}/void` | cashier + manager bill; owner reads; manager + owner void |
| GET/POST/PATCH/DELETE | `/expenses` | owner, manager |
| GET | `/customers`, PATCH `/customers/{id}/consent` | owner, manager (consent: manager) |
| GET | `/dashboard/summary?start=&end=`, `/dashboard/hub` | owner, manager |
| GET | `/dashboard/owner?start=&end=` (all owned locations + total) | owner |
| POST | `/orders` (table, items with portion + note, order note) | waiter, manager |
| GET | `/orders/active` (kitchen: no prices), `/orders/ready-feed?since=` | all staff / waiter, manager |
| GET | `/orders/open-tables`, `/orders/table/{table_id}` (POS pre-fill) | cashier, manager, owner |
| PATCH | `/orders/{id}/status` (cooking, ready: kitchen; served, cancelled: waiter; manager all) | see left |
| POST | `/bills` also takes `order_ids`; POST `/bills/{id}/send-whatsapp` (retry) | cashier + manager bill; owner reads |
| GET | `/bills/whatsapp-feed?day=` (today's WhatsApp bills with delivery status; bill messages only) | cashier, manager |
| GET/PUT/DELETE | `/whatsapp/config` (chain's API key: status only, never the key itself) | manager, owner |
| GET/POST/DELETE | `/whatsapp/rules` (saved recipient rules for directives) | manager |
| POST/GET | `/directives/preview`, `/directives` (manager → staff, by rule or roles / people / on duty) | manager |
| GET/PUT | `/crm/engagement` (review link + message, loyalty tiers + rewards, hygiene window / frequency) | GET manager, owner · PUT manager |
| GET | `/crm/loyalty` (customers by tier, top-decile threshold) | manager, owner |
| GET/POST | `/crm/hygiene`, `/crm/hygiene/sweep`, `/crm/hygiene/purge` (flagged profiles; cascade erase) | manager |
| GET | `/bills/{id}/receipt.pdf` (fixed 80 mm monochrome receipt) | cashier, manager |
| GET/POST | `/directives/inbox`, `/directives/{id}/ack` (only your own) | all staff |
| GET/POST | `/webhooks/whatsapp` (Meta verify handshake; signed delivery/read receipts) | Meta (no login) |
| GET/PUT | `/crm/cohorts?start=&end=&frequent_min=`, PUT `/crm/settings` | owner + manager read; manager sets |
| GET/POST | `/campaigns`, GET `/campaigns/{id}`, POST `/campaigns/{id}/send` | owner + manager read; manager creates and sends |
| GET | `/admin/audit` | super_admin |
| GET | `/public/{slug}/t/{token}`, `/public/{slug}/menu` | guests (no login) |
| POST/GET/PATCH | `/public/{slug}/t/{token}/orders`, `/public/orders/{tracking}`, `/public/orders/{tracking}/cancel` | guests (rate limited per table) |
| GET | `/public/bills/{token}`, `/public/bills/{token}/pdf` | anyone with the bill link (WhatsApp) |
| GET | `/health` | anyone |

Errors always look like `{"error": {"code": "...", "message": "..."}}`.

## Getting started

Going online (Render + Vercel + Supabase): see [docs/DEPLOY.md](docs/DEPLOY.md).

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
DB_SSL=                 # empty for local Docker; require for Supabase (Session pooler, port 5432)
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
PUBLIC_APP_URL=                        # what table QR codes open. Empty = the address you opened the app with
                                       # (use the Wi-Fi address Vite prints, e.g. http://192.168.1.5:5173, so phones can scan). Set your domain in production.
PUBLIC_API_URL=http://localhost:8000   # this API as the internet sees it: WhatsApp downloads bill PDFs from here (https in production)
GUEST_ORDER_LIMIT=10                   # guest QR orders allowed per table ...
GUEST_ORDER_WINDOW_SECONDS=600         # ... per this many seconds
# The WhatsApp API key is NOT set here: a manager or owner enters it on the "WhatsApp API" page (one key per
# chain, checked with Meta, stored encrypted). No key = nothing is sent, messages show "skipped".
WHATSAPP_REVIEW_TEMPLATE=              # optional approved templates (one body text parameter) for review requests
WHATSAPP_LOYALTY_TEMPLATE=             # and loyalty rewards; empty = plain text (only delivered inside a 24 h chat)
JOBS_ENABLED=true                      # in-process data hygiene sweeps (checked every 15 min)
DATA_ENCRYPTION_KEY=                   # optional: base64 of 32 random bytes; empty = derived from JWT_SECRET.
                                       # Changing it (or JWT_SECRET when empty) means re-entering the WhatsApp key.
WHATSAPP_API_VERSION=v21.0
WHATSAPP_RECHECK_HOURS=6               # saved WhatsApp keys are re-checked with Meta this often (sending pauses if rejected)
WHATSAPP_BILL_TEMPLATE=                # approved template name (document header; body {{1}} bill no, {{2}} total)
WHATSAPP_CAMPAIGN_TEMPLATE=            # approved template name (optional media header; body {{1}} message)
WHATSAPP_TEMPLATE_LANG=en
WHATSAPP_DIRECTIVE_TEMPLATE=           # approved template for staff directives (body {{1}} restaurant, {{2}} message)
WHATSAPP_VERIFY_TOKEN=                 # any secret string; type the same one in Meta's webhook settings
WHATSAPP_APP_SECRET=                   # Meta app secret: every webhook must be signed with it (else 401)
JWT_EXPIRE_MINUTES=720                 # idle timeout; active sessions renew themselves (no drops mid-shift)
SESSION_RENEW_AFTER_MINUTES=30
SESSION_MAX_DAYS=7                     # hard cap: sign in again after this
```
WhatsApp webhooks (delivery ✓✓ / read receipts): in the Meta app dashboard → WhatsApp → Configuration, set the callback URL to `{PUBLIC_API_URL}/api/v1/webhooks/whatsapp` (must be public https), the verify token to `WHATSAPP_VERIFY_TOKEN`, and subscribe to the `messages` field.

WhatsApp: Meta only delivers business-initiated messages through **approved templates**. Without template names the server sends plain messages, which arrive only if the customer messaged you in the last 24 hours.
The connection URL is built from these values in `app/config.py` (`settings.database_url`; Alembic uses `settings.sync_database_url`).

Demo logins (password `password123`): super admin `admin@platform.example.com`. Staff: restaurant code `spice-garden` or `curry-house`, with username `owner`, `manager`, `cashier`, `kitchen` or `waiter`.
