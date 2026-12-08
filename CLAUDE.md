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

## FRONTEND DESIGN SYSTEM
- **Design docs live in `docs/design/`**: principles, mood, voice, tokens, patterns, IA, personas/service blueprint, heuristic evaluation and the QA checklist. Read `patterns.md` and `voice.md` before building UI.
- **Before shipping UI**, run `npm run build` and `npm run lint:design`. The lint checks token contrast (light and dark), that every form control is labelled, and that no raw colours or global palette tokens are used outside `tokens.css`.
- **Forms:** every control gets a visible top label, `<label className="field-inline"><span className="field-label">…</span>…</label>`, or an `aria-label` when its context makes it obvious. The placeholder is an example, never the label.
- **Feedback:** success uses `toast()` from `components/Toast.jsx`. Errors stay on screen as `p.error`.
- **Confirmations:** use `await confirmDialog()` / `await promptDialog()` / `await formDialog()` from `components/Dialog.jsx`. Never use `window.confirm` or `window.prompt`. If the action can be reversed, don't confirm; act and offer Undo via `toast(msg, 'ok', { action: { label: 'Undo', run } })`.
- **Loading:** use `<Loading label="…" />`, never a bare "Loading…".
- **Dates:** use `fmtWhen` / `fmtDay` from `api/services.js`.
- **Headings:** use the `--type-*` roles. Each page's `h1` matches its nav label.
- **Navigation:** roles with at most 5 nav items get a bottom tab bar on phones (`.layout.has-tabs`); everyone else gets the drawer.
  - Set-and-forget screens go under the Settings hub (`pages/Settings.jsx`); a NAV item's `match` keeps it highlighted on its sub-screens.
  - Floor (`/floor`) is the service hub. Orders and Billing accept `?table=<id>`.
- **Tables:** always use a `<thead>` and never a fixed `min-width`. Rows become labelled cards automatically on phones, or whenever the table would overflow its card (`components/stackTables.js`).
- **Responsive:** see the breakpoints in `docs/design/tokens.md`. Breakpoints are 480 / 768 / 1024: below 1024px the sidebar is a drawer (or tab bar); at 1024–1199px it is an icon rail, so wrap any new nav text in `.nav-label`. Tap targets must be at least 24px, and text never under 12px.
- **Charts:** follow the dataviz rules in `docs/design/patterns.md`, and keep a table with the same numbers.
- CSS lives in `frontend/src/styles/`, imported by `index.css` in this order: `tokens.css` → `base.css` → `components.css` → `screens.css`.
- Tokens come in two tiers. Global palettes (`--brand-*` saffron, `--gray-*` stone, `--yellow-*` warning, `--rose-*` danger, …) are referenced only by alias tokens (`--color-*`). Components use **only** alias tokens, and dark mode remaps aliases under `[data-theme='dark']`. No hex colours in JSX.
- **Surface governance** (no other backgrounds anywhere, no hex in components or JSX):
  - `--bg-canvas` is the app background: pure white `#FFFFFF`, set on both html and body.
  - `--bg-surface` is for cards, tables, forms and the sidebar.
  - `--bg-surface-elevated` is for the drawer and skip link.
  - `--bg-surface-subtle` (`#FAFAF9`) is for table headers, KDS columns, disabled controls and code.
  - `--bg-surface-hover`, `--bg-overlay` and `--bg-hero` (login panel) cover the remaining cases.
  - Surfaces are separated by `--border-hairline` (1px `#E7E5E4`) plus `--shadow-xs`, never by heavy shadows or tinted fills.
- **Contrast:** every text/background token pair is WCAG AA in light and dark: text 4.5:1, input borders and focus 3:1. Re-check after changing a colour token.
- **Responsive:** data tables (with `<thead>`) become labelled cards on phones and whenever they would overflow. Grid and flex children get `min-width: 0`. No page may scroll sideways at any width from 320px up, portrait or landscape.
- Spacing runs on a 4px scale (`--space-*`) with a type scale from `--text-xs` to `--text-4xl`. Touch targets are `--target-min`: 40px, or 44px on coarse pointers.
- Theme is `useTheme()` (white/light by default; dark is optional) in localStorage key `theme`. An inline script in `index.html` sets it before first paint.
- Buttons are primary by default. Use `.secondary` (row and table buttons get it automatically), `.danger` and `.link-btn`. For navigation, use `<Link className="button-link">` rather than a button inside a link.
- Icons come from `components/Icon.jsx` (one stroke set). The nav is grouped in `Layout.jsx` `NAV`; add a new page to the right group with an icon.
- Feedback uses `p.error` / `p.ok` / `p.notice` (alert banners with icons) and `.skeleton` for loading. KPIs use `.kpi-grid > .kpi`, and page headers use `.page-head` + `.page-sub`.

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
- **Blueprint v2 (detailed) adopted** as `docs/BLUEPRINT.md` (2026-12-07); its "Implementation notes" list the user's overrides. Done so far (migrations 002 + 003, 483 tests, live smoke test passed):
  - Permissions: Owner manages managers AND floor staff (user decision 2026-12-07, wider than the blueprint's §3.3); Manager manages cashier/kitchen/waiter; Owner + Manager toggle floor staff shifts; nobody but the super admin creates owners. Self checks (own role / deactivate self) answer 400 before any 403.
  - `audit_log` (force-stop/activate, subscription, staff changes, bill voids, expense deletes; `GET /admin/audit`), `staff_shifts` history, `last_login_at`, restaurant subscription record (recorded only, never auto-stops).
  - Menu, tables + QR (segno + Pillow, imported lazily), guest menu routes, `PUBLIC_APP_URL` setting for QR links.
  - Inventory + food: `ingredients` (whole base units g/ml/pc; cost stored as paise per base unit, Numeric), `recipe_lines`, append-only `stock_movements` (trigger blocks UPDATE/DELETE; `stock_cached` rebuildable via `POST /stock/rebuild`). Purchase / waste / count entries, idempotent.
  - POS bills (`/bills`): one transaction = bill number from `bill_counters` (upsert-increment, row stays locked) + copied lines + recipe stock deduction (§6.6 option A); same idempotency key returns the original bill (200). CRM runs after commit in its own transaction and never fails a payment. Void (manager/owner) writes reversal rows and takes back the CRM visit. Discount: manager/owner only.
  - CRM `customers` + `consent_events`, segments computed on read (§10.2). Expenses ("Overhead bills": salary by role, electricity, water, rent, other). `GET /dashboard/summary` (net = revenue − COGS − overhead − utilities; COGS from cost snapshots on sale rows; `cogs_incomplete` flag) and `GET /dashboard/hub` (manager operational hub).
  - Frontend pages: Dashboard (hub), POS / Bills, Menu, Tables & QR, Inventory, Overhead bills, Profit, Customers, Staff (optimistic switches, edit, shift log), Account (profile + password), admin (subscription + audit), guest `/r/:slug/t/:token`.
  - `Principal.restaurant_id` is a plain copy taken at request start (do not use `session.expire_all()` in services: it would expire the principal's ORM objects).
  - Blueprint v3 (migration 004, 595 tests): Full/Half/Quarter portions with recipe scaling; guest QR + waiter orders with item/order notes, idempotent, guest rate limit per table token; kitchen display (no prices) `pending → cooking → ready`, waiter serves, atomic status UPDATEs; waiter ready-feed (polled); POS bills a table's Ready/Served orders (`order_ids`) plus extras; WhatsApp PDF bill (ReportLab, httpx to Meta Cloud API) sent in a BackgroundTask after commit, outcome stored in `whatsapp_messages`; public bill page/PDF by unguessable token; CRM cohorts + `crm_frequent_min`; WhatsApp campaigns (consent, quiet hours, 7-day cap); `GET /dashboard/owner`. Frontend: Orders (waiter), Kitchen, POS table pre-fill, Marketing, cohorts on Customers, owner locations table, guest cart + tracking, `/b/:token`.
  - QR/bill links: `app/utils/urls.public_app_url()` = `PUBLIC_APP_URL` if set, else the request's Host (validated) via a middleware ContextVar; Vite listens on the LAN (`host: true`). Screens are wrapped in an `ErrorBoundary` (no more blank pages).
  - Migration 005 (623 tests): dish photos: upload (`POST /menu/images`, raw body, Pillow decode + re-encode, max 1200 px, stored in the `media` table, served at `/public/media/{id}`) or an external http(s) link in `dishes.image_url`; uploaded photos must belong to the same restaurant. Drag-and-drop order (`PUT /menu/categories/order`, `/menu/dishes/order`, which can move a dish to another category) with ↑/↓ buttons for touch. Kitchen out-of-stock panel on the KDS; guest and waiter menus refresh every 30/10 s.
  - Migration 006 (626 tests): per-portion out of stock (`dishes.sold_out_portions`; `PATCH /menu/dishes/{id}/availability` takes an optional `portion`; dishes expose `orderable_portions`); orders refuse an out-of-stock portion (DISH_SOLD_OUT). Sliding sessions: `get_principal` flags a fully checked session older than `SESSION_RENEW_AFTER_MINUTES` and a middleware re-issues the cookie (keeps the `lt` login time; `SESSION_MAX_DAYS` hard cap; never on 4xx/5xx or when the route set the cookie). Floor roles land on their screen (`homeFor`: waiter /orders, kitchen /kitchen, cashier /pos) and return to the page they were on after re-login.
  - Vite proxy is the object form with `changeOrigin: false, xfwd: true` (the string shorthand rewrites Host and breaks QR links); backend prefers `X-Forwarded-Host`. `VITE_API_PROXY` overrides the proxy target (used for spare-port smoke tests).
  - Migration 007 (669 tests): WhatsApp routing, three pipelines kept apart (DB check constraint: a `whatsapp_messages` row is exactly one of bill / campaign / directive). Meta webhooks `GET/POST /webhooks/whatsapp` (verify token handshake; HMAC-SHA256 `X-Hub-Signature-256` with `WHATSAPP_APP_SECRET` checked on the raw body; statuses move forward only, matched by Meta message id; other phone_number_ids ignored). Cashier interface `GET /bills/whatsapp-feed` (kind = bill only; cashier + manager). Manager directives `directives` + `directive_recipients`: recipients = floor staff of this restaurant AND (role in roles OR named) AND (on duty if asked); in-app inbox (own items only) + ack; WhatsApp sent in a BackgroundTask.
  - Migration 008 (697 tests): "WhatsApp API Configuration" page (`/whatsapp`, manager + owner) replaces the separate Staff directives page. One API key per chain (`whatsapp_configs`, AES-GCM via `utils/secret_box.py`, bound to group id; key = `DATA_ENCRYPTION_KEY` or HKDF(JWT_SECRET)); saving checks it with Meta (`debug_token` → WABA → phone number, `whatsapp_service._get`, replaced in tests) and stores the discovered `phone_number_id`; the key is never returned (last 4 only) nor audited. Every sender calls `whatsapp_service.credentials(db, restaurant_id)`; `WHATSAPP_TOKEN` / `WHATSAPP_PHONE_NUMBER_ID` env settings are gone. Webhook receipts must come from the number configured for the message's chain. `routing_rules` = saved directive conditions (`rule_id` on a directive replaces its inline conditions; departed named staff are skipped). Receipt engine `pdf_service.bill_pdf`: 80 mm page, 10 mm margins, Helvetica only, header 16 pt bold centred, items 10 pt on a 70/30 grid, TOTAL 14 pt bold in the lower third, black only, page height fits content; `GET /bills/{id}/receipt.pdf` for POS printing. Tests: `conftest.configure_whatsapp(group_id)`.
  - Migration 009 (741 tests): `crm_settings` (one row per restaurant, defaults when absent) + customer columns `loyalty_tier`, `tier_changed_at`, `loyalty_reward_at`, `review_requested_at`, `flagged_at`; `whatsapp_messages.kind` adds `review` / `loyalty` (no bill/campaign/directive ids). `engagement_service.after_sale(bill_id)` runs as a BackgroundTask after the bill WhatsApp: review request (Google links only, same message to everyone, once per `review_every_days`, skipped after consent withdrawn) then loyalty (visits in `loyalty_window_days`; elite = top decile via `percentile_disc(0.9)` AND ≥ `elite_min_visits`; regular ≥ `regular_min_visits`; advance / maintain rewards only to opted-in customers). Hygiene: sweep flags `visit_count <= hygiene_max_visits` AND last visit older than `hygiene_window_months` (3–5), un-flags returners; in-process scheduler (`JOBS_ENABLED`, 15 min loop, advisory lock) runs sweeps every 1/7/30 days; purge deletes customer + consent + campaign/review/loyalty messages, blanks phone/name on bills and bill messages, audits without phone. Pages `/engagement`, `/hygiene`.
  - Migration 010 (777 tests): `groups.kind` = chain | independent (existing single-restaurant groups named after their restaurant became independent), `owner_user_id` (chain owner, gets an owner membership in every provisioned / linked / merged outlet), `version` + `chain_versions` (snapshot of outlets + pending after each structural change), `merged_into_id` (archived, never deleted), settlement fields (`legal_name`, `gstin`, `billing_email`, `settlement_upi`). `pending_outlets` reserve their slug (`admin_service.check_slug`). `chain_service`: chains (create with outlets now/later, add, provision, drop pending, relink restaurant, merge chain, ledger via `dashboard_service.summary` per outlet) and independents (flat API; `POST /admin/restaurants` into an independent group → 409 INDEPENDENT_VENUE; without group_id it creates an independent venue). Admin UI: tabs "Enterprise Chains" / "Independent Venues" (`pages/admin/Chains.jsx`, `Independents.jsx`, `shared.jsx`).
  - Tests never call Meta: `whatsapp_service._post` is the only network call and is monkeypatched.
  - Migration 011 (811 tests): role scopes, WhatsApp key health and guarded purge.
    - **Role scopes:** super admin = governance only (provisioning, subscriptions, force-stop, purge). `GET /dashboard/owner` is scoped to the entity of the restaurant the owner is logged in to (`scope` chain | independent, `expense` = COGS + overhead + utilities); the Dashboard shows per-outlet cards for a chain, nothing extra for an independent venue.
    - **Key health:** `whatsapp_configs.health` ok | failing. Meta rejecting the key (HTTP 401 or error codes 190 / 10 / 200–299) during any send, or in a re-check (`discover()`), flips it to failing once (atomic UPDATE + one audit row) and `credentials().paused` makes every later send of the chain `skipped` without calling Meta. Re-checks run every `WHATSAPP_RECHECK_HOURS` (6) from the jobs loop and on `POST /whatsapp/config/check`; a pass or a newly saved key resumes. Network errors are never a verdict (`last_check_error`). Alerts: banner on Dashboard + WhatsApp page (manager/owner), `GET /admin/alerts` panel (super admin).
    - **Purge:** `services/purge_service.py`. Refuses unless stopped (409 NOT_STOPPED), bills exported within 24 h via `GET /admin/{restaurants|chains}/{id}/export.zip` (409 EXPORT_REQUIRED, `restaurants.last_export_at`), and the restaurant code / exact chain name typed (422 CONFIRM_MISMATCH). Deletes `TENANT_TABLES` in FK order in one transaction (`SET LOCAL app.purge = 'on'` lets the stock-ledger trigger allow DELETE only; UPDATE stays blocked), clears audit links, removes logins that belong nowhere else, writes one `tenant.purged` row (name + code). A new tenant table must be added to `TENANT_TABLES` (`tests/test_purge.py` fails otherwise).
  - Migration 012 (818 tests): owner of record. Every group links to its owner (`groups.owner_user_id`, indexed; older groups adopted their earliest active owner membership; the first outlet created into an ownerless group sets it).
    - `GET /dashboard/owner`: the owner of record sees EVERY outlet of the chain (stopped and pending included, membership or not); any other owner sees only the chain outlets where they hold an active owner membership; never another entity. Figures for all outlets come from one grouped pass (`dashboard_service.figures`, same rules as `summary`, checked equal in `tests/test_owner_dashboard.py`). Zero-state: every outlet gets explicit zeros (revenue, expense, net, `footfall` = paid bills, since party size is not recorded), never omitted or null.
    - Super admin is governance only: `GET /admin/chains/{id}/governance` (status, subscription, staff logins, last sale time; no money). The old `/admin/chains/{id}/ledger` is gone; the consolidated ledger is the chain owner's dashboard.
  - Migration 013 (845 tests): hierarchical chain ownership (`services/ownership_service.py`).
    - Master owner = `groups.owner_user_id` (every outlet). Regional / sub-owners = `chain_sub_owners` (region label, one sign-in name for all their outlets); `outlet_scopes` assigns each outlet to at most one sub-owner (restaurant_id is the key). Composite FKs `(group_id, restaurant_id)` and `(group_id, sub_owner_id)` make the DB refuse a cross-chain scope; a scoped outlet cannot change group until its scope is removed (`detach` first). `pending_outlets.sub_owner_id` = allocation before opening, applied on provision.
    - Access follows the allocation: `sync_owners` keeps each outlet's owner memberships exactly {master, its sub-owner}; anyone else's owner membership is deactivated, ending their session there at the next request. Tenant data never moves.
    - Super admin: `ChainCreate.sub_owners` (allocation at creation, by outlet code), `GET /admin/chains/{id}/ownership`, `POST/PATCH/DELETE .../sub-owners[/{sid}]`, `PUT .../scopes` (matrix save, one transaction). Re-link: the venue's previous owner becomes its sub-owner (region = old name). Merge: source sub-owners keep their outlets, the source master gets the rest. Every change is audited (`chain.sub_owner_*`, `chain.outlets_reassigned`).
    - `GET /dashboard/owner` adds `role` (master | sub_owner | outlet_owner | independent), `region`, and for the master `regions` (subtotal per sub-owner + "Run by the master owner"; they add up to the total).
  - Migration 014 (849 tests): unified master owner, enforced by the database.
    - `groups.owner_user_id` is never NULL (`ck_group_has_owner`) and the owner user cannot be deleted while the group exists (FK RESTRICT). Create the owner user and flush BEFORE the group (chain_service.create_chain / create_independent, admin_service.create_group / create_restaurant, the demo loader).
    - Deferred constraint triggers (`check_outlet_owners`, checked at commit): at a chain outlet an active owner membership belongs only to the master or the outlet's assigned sub-owner, and the master must hold one at every outlet. `POST /admin/restaurants` with a `group_id` is refused (409 `USE_CHAIN_OUTLETS`): chain outlets come from the chain. `POST /admin/groups` needs an `owner`.
    - No context switching: `GET /auth/outlets` + `POST /auth/switch` move a session to another outlet of the SAME group where the user holds an active membership (keeps the login time; never another entity, never a stopped outlet). Sidebar "Working in" picker; outlet cards have "Work in <outlet>".
    - `GET /dashboard/owner` also rolls up stock (`low_stock` per outlet and in the total) and `recent_bills` (latest 12 across the outlets in scope).
    - Test fixture: Group G has master `master` (username at both outlets, `world.master_id`); A's and B's `owner` are each their outlet's sub-owner.
  - Migration 015 (862 tests): master owner credentials (`chain_service.new_master` / `reset_master_password`).
    - Never typed in: `ChainCreate.owner` / `GroupCreate.owner` take only an optional display name (`MasterIn`). The master's ID is `users.login_id` = `<chain name sanitized>_master` (`master_login_id`; a taken ID gets 2, 3…), username `owner` at every outlet, password 14 random letters+digits. Returned once as `master_credentials` in the create response; never stored in clear or audited. `POST /admin/chains/{id}/master/password` generates a new one (ends open sessions, audits `chain.master_password_reset` without the password).
    - Sign-in: the master ID alone (no restaurant code) lands at the first open outlet; master ID + code, or `owner` + code, also work.
    - `owner` is reserved for the master at every chain outlet (`claim_master_username`, called by `_grant_owner` and `sync_owners`). A sub-owner may not use it (409 `USERNAME_RESERVED`); a re-linked venue's owner gets a name from their own (`mill.keeper`). The migration renamed existing holders (sub-owner → their sub-owner name, others → `owner-old`).
    - Demo loader: master `demo_hospitality_master` / `owner` (password123 there); Curry House sub-owner `chowner`.
    - Migration: an existing non-master outlet owner in a chain became that outlet's sub-owner (earliest per outlet; further ones deactivated). Purge deletes scopes (tenant table) and sub-owner rows.
  - Not built yet: websockets (polling is used), GST, owner restaurant switcher (owners log in per restaurant code).
- **Hosted database (Supabase)**: optional `DB_SSL` in `backend/.env` (empty/`disable` = off for local Docker; `require` for Supabase; `verify-ca`/`verify-full` also accepted). `config._db_url` adds `?ssl=` (asyncpg, app) or `?sslmode=` (psycopg, Alembic). Use Supabase's **Session pooler** (port 5432, IPv4, prepared statements OK); not the transaction pooler (6543). Tests force `DB_SSL` off (`TEST_DB_SSL`), so they never touch the hosted DB. Local Docker settings are kept in `backend/.env.local-docker` (git-ignored). `scripts/create_super_admin.py` (committed) creates the first super admin only; `scripts/set_db_password.py` writes DB_PASSWORD into .env from a hidden prompt. 869 tests.
- **Deploy (docs/DEPLOY.md)**: backend on Render (root `backend`, start runs `alembic upgrade head` then `python -m app`), frontend on Vercel (root `frontend`; `frontend/vercel.json` rewrites `/api/*` to the Render URL, everything else to index.html), DB on Supabase. Server: `proxy_headers` + `FORWARDED_ALLOW_IPS` (`*` on Render); HOST becomes 0.0.0.0 when `RENDER` is set; settings refuse the dev `JWT_SECRET` when `COOKIE_SECURE=true`. 872 tests.
- **Error logging + no session check on public pages**: every failed API call logs one line on the `uvicorn.error` logger (`API <status> <METHOD> <path> -> <CODE>: <message> (<ms>)`; 4xx warning, 5xx error; field names only for 422; never bodies, query strings, cookies or headers). `errors.register_crash_logging` (outermost middleware) logs unexpected exceptions with traceback and returns a JSON 500 `INTERNAL_ERROR`. Frontend `AuthContext` skips `/auth/me` on `/login`, `/r/…` and `/b/…`; the login response carries the session. 876 tests.
- Decided (blueprint): stock is deducted when the cashier finalizes the bill, not on order approval. Kitchen statuses are `pending`/`cooking`/`ready`/`served` (v3). Notes are item- and order-level, never priced. Force-stop also blocks guest QR routes. Step 2 seeds blueprint §4's 6-item menu.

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
uv run python -m scripts.create_super_admin      # first super admin on the DB in .env (asks email + hidden password; no-op if one exists)
cp .env.local-docker .env                        # switch to local Docker Postgres (keep a Supabase copy, e.g. .env.supabase, both git-ignored)
uv run python -m scripts.seed                    # demo data (LOCAL ONLY: scripts/seed*.py is git-ignored, never commit dummy data)
uv run python -m scripts.seed_demo_month generate   # 30-day demo dataset -> seed_data/demo_month.json (LOCAL ONLY, git-ignored)
uv run python -m scripts.seed_demo_month load [--replace]   # replay it through the API into the DB in .env (asks first)
uv run python -m app                             # run on HOST:PORT from .env (8000), RELOAD=true for dev; exits if the DB is unreachable
uv run pytest -q                                 # test (rebuilds restaurant_test from migrations)
uv run ruff check .                              # lint

# Frontend (from frontend/)
npm install && npm run dev                # http://localhost:5173, proxies /api -> :8000
npm run build
```

Demo logins (password `password123`): super admin `admin@platform.example.com`. Staff: restaurant code `spice-garden` or `curry-house`, with username `waiter|kitchen|cashier|manager|owner`.
