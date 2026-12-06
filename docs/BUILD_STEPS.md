# Restaurant platform: FastAPI rebuild, prompts for the Claude CLI

How to use this file
- Paste one prompt at a time into `claude` and wait for it to finish.
- Press Shift+Tab to switch to plan mode for prompts 1, 5, 9 and 10. Read the plan, then approve.
- After every prompt: run `pytest`, then `git add -A && git commit -m "step N"`.
- Run `/clear` between steps. The CLAUDE.md file carries the memory, so nothing is lost.
- If a step fails its checks, say "fix the failing tests, do not change the tests to make them pass".

---

## Step 0. Set up the folder (type these in your normal terminal)

```bash
mkdir restaurant-app && cd restaurant-app
git init
mkdir -p docs reference-node server client deploy
# copy your blueprint text file to docs/BLUEPRINT.md
# copy the current Node server into reference-node/  (reference only, never edit)
# copy the current React app into client/
docker run -d --name rest-pg -e POSTGRES_PASSWORD=dev -p 5432:5432 postgres:16
claude
```

## Prompt 0. Project memory (paste into claude)

```
Read docs/BLUEPRINT.md fully, then skim reference-node/ and client/src/features to learn the existing API shapes.

Create CLAUDE.md in the repo root with these rules, written concisely:

PROJECT: Multi-restaurant QR ordering, kitchen, billing, stock and CRM platform for Indian restaurants. We are rebuilding ONLY the backend, from scratch, in FastAPI in /server. The React client in /client is reused unchanged, so the API contract must match reference-node exactly (URLs, JSON shapes, status codes, cookie names). /reference-node is read-only.

STACK: Python 3.12, FastAPI, Pydantic v2 strict, SQLAlchemy 2 async with asyncpg, Alembic, PostgreSQL 16, python-socketio (namespaces /staff and /track), PyJWT in an httpOnly cookie with a token_version claim, ReportLab with Noto Sans, APScheduler, pytest + httpx against a REAL PostgreSQL (no mocks, no SQLite).

HARD RULES:
1. Tenancy: every tenant table has restaurant_id NOT NULL, ENABLE and FORCE row level security, and a policy using current_setting('app.restaurant_id'). The app connects as a non-superuser role (restaurant_app). Migrations run as the owner. A request dependency opens the transaction and runs set_config('app.restaurant_id', :id, true). Tests connect as restaurant_app so RLS is really tested.
2. Money is integer paise inside; responses use rupees. The server sets all prices. Guests send dish ids and quantities only.
3. Orders copy dish name and price at order time.
4. Idempotency keys on orders, bills and stock entries (unique constraint, safe retry returns the original result).
5. Bill numbers per restaurant per financial year (April to March) from a counter row locked with SELECT FOR UPDATE inside the payment transaction. No gaps.
6. Stock and loyalty are append-only ledgers (a database trigger blocks UPDATE and DELETE). Cached totals can be rebuilt.
7. Socket events carry no prices and no items. Screens refetch through role-filtered REST. Publish only after commit.
8. Sessions: JWT in httpOnly cookie with token_version; deactivate or password reset bumps it and drops sockets.
9. Users link to restaurants through a membership table (user_id, restaurant_id, role) so a group owner can have several restaurants later.
10. A CRM or WhatsApp failure must never delay or fail a payment.
11. Public guest routes use unguessable tokens; unknown tokens return identical 404s. Rate limit per table token, not per IP (shared restaurant Wi-Fi).
12. GST is undecided: keep bill tax fields nullable (gstin, tax lines) so GST can be switched on without a migration rewrite.

LAYERS: routers (auth, role, call service) -> services (all business rules and transactions) -> models. No business logic in routers.

COMMANDS: put the exact commands for run, migrate, test and lint at the bottom of CLAUDE.md as we create them.

WORKFLOW: work in small steps, write tests at HTTP level, run them, and never claim something works without running the tests. At the end of each step, update the "Status" section in CLAUDE.md.

Do not write any application code yet. Show me CLAUDE.md when done.
```

---

## Prompt 1. Foundation: settings, database, auth, tenants, staff (plan mode)

```
Step 1 of the build order. Use plan mode first and show me the plan.

Build in /server:
- Project layout: app/{config,db,models,schemas,routers,services,realtime,jobs,utils}, alembic/, tests/.
- Settings from .env via pydantic-settings (DATABASE_URL, MIGRATION_DATABASE_URL, JWT_SECRET, COOKIE settings, PORT default 5001). Provide .env.example.
- Alembic migration 001: tables groups, restaurants (slug unique, active), users, memberships (user_id, restaurant_id, role), plus the database roles: owner role for migrations and restaurant_app for runtime. Enable and FORCE RLS on tenant tables with policies.
- Roles: guest (no login), waiter, kitchen, cashier, manager, owner, super_admin.
- Auth, matching reference-node routes and cookie names: login (email, or slug + username/phone), logout, me, change password (bumps token_version). Argon2 or bcrypt hashing. Login checks password, user active, restaurant active, group active.
- Dependencies: get_current_user, require_roles(...), tenant_session (sets app.restaurant_id for the transaction).
- Staff management routes (list, add, edit, reset password, deactivate) for owner and manager.
- Super admin routes: groups and restaurants CRUD, create restaurant with its owner, reset owner password, activate or deactivate.
- Seed script: one group, two restaurants, one user of each role per restaurant, plus a super admin.

Tests (pytest, real PostgreSQL, connecting as restaurant_app):
- Login for every role and every failure path.
- Deactivated user and old token_version are rejected.
- TENANT ISOLATION: log in as restaurant A, call every staff and admin endpoint using restaurant B's ids and assert 404 or 403 and zero B rows returned. Also assert that a raw query with no tenant set returns zero rows.
- A role matrix test: each endpoint against each role.

Run the tests, fix failures, update CLAUDE.md Status and commands. Show me the test output.
```

## Prompt 2. Menu, tables, public menu

```
Step 2. Read how reference-node implements menu, tables and public menu, then build the same API contract in /server.

- Models and migration 002: categories, dishes (price_paise, veg, available, archived, sort order), tables (label, number, active, public token).
- Routers and services: menu CRUD with reorder, archive, restore, sold-out toggle (owner, manager; kitchen can toggle sold-out only); tables add one or many, rename, deactivate; limits 200 tables, 500 dishes per restaurant.
- Public routes: GET public table by slug and number, GET public menu (available dishes by category, rupees in response, no internal ids).
- QR data: endpoint returning the table URL for printing.

Tests: CRUD per role, limits, archived dishes hidden from public menu, sold-out shown as a badge, response shapes equal to reference-node (write a small script tests/contract/compare_shapes.py that hits both servers' equivalent endpoints and diffs the JSON keys and types), and tenant isolation tests for every new endpoint.

Run everything, commit-ready. Update CLAUDE.md.
```

## Prompt 3. Orders, status machine, idempotency

```
Step 3. Build orders exactly as the blueprint section 3 and 6 describe.

- Migration 003: orders, order_items (name and price copied at order time), idempotency keys.
- Guest POST public order: dish ids and quantities only, item notes, table token, Idempotency-Key header. Server computes prices. Returns the order token.
- Waiter POST order (/waiter/new flow): order is born approved.
- Status machine in one service function with one atomic UPDATE ... WHERE status = :expected ... RETURNING per change. Allowed transitions and roles:
  pending to approved or rejected (waiter, manager, owner); approved to cooking and cooking to ready (kitchen, manager, owner); ready to served (waiter, manager, owner); served to paid only through billing; pending or approved to cancelled (waiter, manager, owner; guest while pending). Rejection needs a reason.
- GET active orders per role (kitchen response never contains prices), GET public order by token.
- Stock hooks are NOT built yet: leave a clear service-level hook point called after approve and after cancel of an approved order.

Tests: every legal and illegal transition for every role, two concurrent approvals (only one wins), double submit with the same Idempotency-Key creates one order, guest cannot see another table's order, kitchen payload has no price fields, tenant isolation.

Run, fix, update CLAUDE.md.
```

## Prompt 4. Realtime

```
Step 4. Add python-socketio mounted on the FastAPI ASGI app.

- Namespace /staff: authenticate from the httpOnly cookie on connect, join rooms floor (waiter, manager, owner), kitchen, cashier, scoped per restaurant id.
- Namespace /track: guest joins the room for their order token only.
- After a successful COMMIT (use an after-commit hook, never before), publish a small event on status change, new order, sold-out change, bill paid. Events carry ids and status only: no prices, no item lists.
- When a user is deactivated or their password is reset, disconnect their sockets.
- Keep an adapter interface so a Redis manager can be added later; one worker for now.

Tests: with python-socketio's async client, assert that a waiter in restaurant A receives events for A and never for B, the guest receives only their own order's events, event payloads contain no price or item keys, a deactivated user is disconnected, and no event is sent when the transaction rolls back.

Run, fix, update CLAUDE.md.
```

## Prompt 5. Billing (plan mode)

```
Step 5. Use plan mode first. Build billing per blueprint 14.3.

- Migration 005: bills, bill_lines, bill_counters (restaurant_id, financial_year, last_number), unique (restaurant_id, financial_year, number). Add nullable gstin, tax_total_paise, tax lines JSON so GST can be enabled later. Title field defaults to "Bill".
- POST bill (cashier, manager, owner): pick served orders of the table, payment mode cash, upi or card, optional discount (manager and owner only), optional phone and whatsapp_consent boolean, Idempotency-Key. ONE transaction: check all orders are served and unpaid, lock the counter row, take the next number, insert bill and lines, mark orders paid. Any failed check rolls back with no gap in numbers.
- Void bill (manager, owner) with reason: marks VOID, keeps the number, reverts orders as the reference-node does.
- GET open bills, GET bills for today, GET shift summary, POST share (returns public bill token and link), GET public bill by token.
- After commit: emit socket events, then call a post-commit hook for CRM (leave a stub that only logs; it must be wrapped in try/except so it never fails a payment).

Tests: sequential numbers with no gaps under 20 concurrent bill requests, rollback leaves the counter unchanged, double submit with the same key returns the same bill, discount rights, void rights, financial year rollover on April 1, paise math (no float anywhere: grep the code and fail the test if float is used for money), tenant isolation.

Run, fix, update CLAUDE.md.
```

## Prompt 6. PDF and sharing

```
Step 6. Build the bill PDF with ReportLab and the Noto Sans font (put the font in app/assets/fonts so the rupee sign renders). Endpoints: GET public bill pdf by token. Add VOID stamp for voided bills. Add WhatsApp link mode: build a wa.me link with the bill URL and a short message; no Meta API calls yet. Put a WhatsAppSender interface with LinkModeSender now and a CloudApiSender stub for later.

Tests: PDF returns 200 with application/pdf, text contains the bill number and the rupee amounts, VOID stamp appears when voided, unknown token returns the same 404 as an invalid token.

Run, fix, update CLAUDE.md.
```

## Prompt 7. Contract check with the real React client

```
Run the React client from /client against the new FastAPI server on port 5001 (set the Vite proxy accordingly). Walk the full loop with Playwright or by scripting API calls in the same order the client uses: guest order, waiter approve, kitchen cooking and ready, waiter serve, cashier bill, public bill PDF, void.

For every mismatch with reference-node (field names, status codes, cookie name, error format), fix the SERVER, not the client. Produce docs/CONTRACT_DIFF.md listing every difference you found and how it was resolved. Add the loop as an automated end-to-end test.

Run all tests and show me the summary.
```

## Prompt 8. Deploy early (this is the pilot gate)

```
Step 8. Create /deploy for a 2 GB Ubuntu droplet:
- Nginx config: one domain, static React build, /api and /socket.io proxied with WebSocket upgrade headers, HTTPS via certbot, gzip.
- systemd unit for uvicorn (one worker), environment file, restart on failure.
- PostgreSQL 16 install notes, the two roles, pg_dump nightly cron to a second location, and a tested restore script.
- scripts/deploy.sh: pull, install, alembic upgrade head, restart, health check.
- GET /health endpoint (checks database).
- docs/RUNBOOK.md: first deploy, update, rollback, restore, what to do when Wi-Fi drops, and how to check logs.
- Test checklist to run from a phone on mobile data: cookie is Secure and httpOnly, WebSocket stays connected, order placed and seen on the staff tablet.

Do not run anything against a real server. Write the files and explain the commands.
```

---

## Phase 2 (only after the pilot is running)

## Prompt 9. Stock and recipes (plan mode)

```
Step 9. Use plan mode first. Build stock per blueprint 14.4.

- Migration: ingredients (unit kg, litre or piece, reorder level), stock_movements (append-only, trigger blocks UPDATE and DELETE, idempotency key), recipes and recipe_lines, cached stock_total on ingredients that can be rebuilt.
- Fill the order hooks from step 3: on approve, one ledger row per ingredient from the dish recipes in the same transaction; on cancel of an approved order, reversing rows. On failure mark the order stock_failed and let an APScheduler job retry every 5 minutes. Service is never blocked.
- Routes: ingredients CRUD, purchase, waste, count adjustment, history, recipe CRUD, cost per portion with missing cost flags.
- Test: ledger rebuild equals the cached total, trigger blocks edits, concurrent approvals keep totals right, retry job clears failed rows, tenant isolation.

Run, fix, update CLAUDE.md.
```

## Prompt 10. CRM and loyalty (plan mode)

```
Step 10. Use plan mode first. Implement docs/BLUEPRINT.md section 18 exactly.

Phase A (data capture):
- Tables customers, consent_events, loyalty_ledger, segments, offers, campaigns, campaign_messages, redemptions, all with restaurant_id and RLS.
- Post-commit CRM update keyed by bill id (idempotent): normalize phone, upsert customer, store consent as an event (time, wording shown, recorded by, bill number), add points. A voided bill reverses visit, spend and points. Failure is logged and retried by a job, never raised to the cashier.

Phase B (segments and loyalty):
- Nightly APScheduler segment refresh with owner-editable bands. Redemption at the cashier needs a WhatsApp one-time code. Limits: minimum balance, maximum share of bill, expiry.

Phase C (campaigns):
- Offers, audience by segment (consented only), 10 percent holdout, quiet hours 9 pm to 9 am, one marketing message per customer per 7 days, budget cap, batch sender with retries, delivery webhook, STOP reply sets opt-out immediately, redemption by code at billing.
- Results endpoint: sent, delivered, read, redeemed, revenue, lift against holdout, cost per message. Health: repeat rate, 30-day return rate.

Build and commit phase A first, then stop and ask me before B and C.
```

## Prompt 11. Dashboard, payroll, group owner

```
Step 11. Build:
- Payroll: monthly salary per staff member, mark paid.
- Dashboard endpoints (owner, manager): sales, orders, average bill, top dishes, ingredient cost from the stock ledger, salaries, daily profit, repeat-customer share, low stock. Date range and a drill-down for one day. Use SQL aggregates, no loops over rows in Python.
- Group owner: login once, list their restaurants through memberships, switch restaurant (re-issues the cookie with the chosen restaurant), combined report across restaurants in the group.
Tests: numbers reconcile with bills, stock ledger and payroll on a seeded day; group owner never sees a restaurant outside their group.
```

---

## Habits that save you in the field

- Ask for a code review before each deploy: "Review the diff since the last commit like a security reviewer. Focus on tenant isolation, money math and anything that could fail a payment."
- If Claude says "done", reply: "Show me the test output."
- Keep secrets only in .env, never paste them into the chat, and rotate any that were shared.
- Decide GST with the client before step 5 goes live. The fields are ready, the bill format is not.
