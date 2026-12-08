# Multi-Tenant Restaurant Automation Platform: Detailed System and Role Blueprint

Version 2 (detailed). Source: the role blueprint you pasted, expanded with screens, rules, data model, APIs and acceptance checks.

How to read this document
- Items marked **[Source]** come straight from your blueprint.
- Items marked **[Proposed]** are my additions as a forward deployed engineer. Accept, change or delete them.
- Items marked **[Decision]** need your answer before the build reaches that step.

---

## 1. Goals and scope

| Item | Detail |
| :--- | :--- |
| Product | One platform that serves many restaurants: QR self-ordering, waiter app, kitchen display, cashier POS, WhatsApp bills, inventory with recipe costing, CRM and profit dashboards |
| Customer | Restaurant owners in India |
| Backend | FastAPI, built from scratch **[Source: FastAPI only]** |
| Database | PostgreSQL with row-level security **[Source]** |
| Runtime | Docker and docker-compose for local and server **[Source]** |
| Out of scope for v1 | Online payment gateway, delivery apps, table reservations, dish photos **[Proposed]** |

---

## 2. Architecture

### 2.1 Layers **[Source + Proposed]**

```
Guest phone / Waiter app / Kitchen display / Cashier POS / Manager and Owner panels / Super admin
                              | HTTPS
                              v
                           Nginx
              (static frontend, /api, /socket.io)
                              v
                     FastAPI application
        routers -> services -> repositories -> PostgreSQL
        realtime (WebSocket) | background jobs | PDF builder
                              v
        PostgreSQL 16 (RLS)        WhatsApp Cloud API
```

### 2.2 Containers **[Source]**

| Service | Image or build | Notes |
| :--- | :--- | :--- |
| `api` | `Dockerfile` for FastAPI | Reads secrets from `.env`, runs migrations on start |
| `db` | `postgres:16` | Named volume for persistence, healthcheck |
| `nginx` | `nginx:stable` | Added for the server deploy, not needed for local dev **[Proposed]** |

Required files: `Dockerfile`, `docker-compose.yml`, `.env.example`, `.env` (never committed).

### 2.3 Identifiers **[Source]**
- Every primary key is an application-generated UUID. Use UUIDv7 where possible (time-ordered, index-friendly), UUIDv4 otherwise.
- Public URLs never expose sequential numbers. Guest pages use a separate random token **[Proposed]**.
- Human-readable numbers (table `T1`, bill number) are separate columns, never keys.

### 2.4 Multi-tenancy and RLS **[Source + Proposed detail]**
1. Every tenant table has `restaurant_id UUID NOT NULL`.
2. `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` on each tenant table.
3. Policy: `restaurant_id = current_setting('app.restaurant_id')::uuid`.
4. Two database roles:
   - `owner_role` runs migrations (can bypass nothing it should not, but owns the tables).
   - `app_role` is what the API connects as. It is **not** a superuser, so RLS really applies.
5. Each request runs inside a transaction that starts with `set_config('app.restaurant_id', <id>, true)`.
6. Owner dashboards that span several restaurants use a membership list: the service sets the tenant once per restaurant and combines results, or uses a policy based on `app.restaurant_ids` (an array) **[Decision]**.
7. A test must log in as restaurant A and try every endpoint with restaurant B's ids. Expected result: 404 or 403, never data.

---

## 3. Roles and access control

### 3.1 Role matrix **[Source]**

| Role | Scope | Responsibilities |
| :--- | :--- | :--- |
| Super Admin | Global platform | Monetization and subscription enforcement. Instant Activate or Force-Stop for one restaurant or a whole chain. |
| Owner | Tenant, multi-location | Consolidated financial dashboards across owned locations. Tracks gross revenue, COGS, overhead and utility bills to get net profit. Creates and manages Manager accounts. |
| Manager | Single restaurant | Staff control, menu and QR management, inventory and recipes, CRM and WhatsApp campaigns. |
| Cashier | Single restaurant (POS) | Processes table and QR payments, sends the WhatsApp bill, finalizing a bill triggers stock deduction. |
| Kitchen staff | Single restaurant (KDS) | Sees incoming orders with table numbers and notes, sets Preparing and Ready. |
| Waiter | Single restaurant (floor) | Sets own Online status, uses the full menu, assigns table numbers, adds custom notes, pushes orders to Kitchen and POS. |
| Guest | Table-specific, no login | Scans the table QR, sees the live menu, places a self-order with custom notes. |

### 3.2 Who creates whom **[Source + Proposed]**

```
Super Admin -> creates Owner (with the restaurant or chain)
Owner       -> creates Manager
Manager     -> creates Cashier, Kitchen, Waiter
```

Every account has: name, role, login identifier, password hash, `is_active`, `token_version`, created by, last login.

### 3.3 Permission matrix **[Proposed]**

Legend: R read, C create, U update, D deactivate or archive, X execute action, dash means no access.

| Area | Super Admin | Owner | Manager | Cashier | Kitchen | Waiter | Guest |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Restaurants and chains | R C U X(stop) | R (own) | R (own) | - | - | - | - |
| Manager accounts | - | R C U D | R (self) | - | - | - | - |
| Cashier, Kitchen, Waiter accounts | - | R | R C U D | - | - | - | - |
| Waiter Online or Offline toggle | - | - | R U (any waiter) | - | - | U (self) | - |
| Menu and prices | - | R | R C U D | R | R | R | R (live menu) |
| Dish availability (sold out) | - | R | U | - | U | R | R |
| Tables and QR codes | - | R | R C U D X(download) | R | R | R | - |
| Place order | - | - | - | - | - | C | C (own table) |
| Order notes | - | - | - | R | R | C U (before send) | C |
| Order status Preparing, Ready | - | - | - | - | U | - | - |
| Mark served | - | - | R | - | - | U | - |
| Bill and payment | - | R | R | C X | - | - | R (own bill link) |
| Void bill, discount | - | X | X | request only | - | - | - |
| Inventory and recipes | - | R | R C U | - | R | - | - |
| Expenses and utilities | - | R C U | R C U | - | - | - | - |
| CRM and campaigns | - | R | R C U X | - | - | - | - |
| Financial dashboard | - | R (all locations) | R (own) | R (shift totals) | - | - | - |

**[Decision]** Void and discount rights. Recommended: Manager and Owner only, Cashier can request, so the cash drawer is protected.

---

## 4. Subscription and access enforcement **[Source + Proposed detail]**

### 4.1 Rule
Every API request, REST and WebSocket, checks that the restaurant, its chain and its owner account are active. A Force-Stop takes effect immediately.

### 4.2 Check order on each request **[Proposed]**
1. Resolve the restaurant: from the logged-in user, or from the slug and table token for guests.
2. Load `restaurants.is_active` and `chains.is_active` (cache for a few seconds only, so a stop applies within seconds).
3. If inactive: logins return a clear "account suspended" response, existing sessions are rejected, sockets are disconnected, guest QR pages show a "service paused" message.
4. Continue to role checks.

### 4.3 Super Admin actions

| Action | Effect |
| :--- | :--- |
| Activate restaurant | `is_active = true`, logins and guest ordering resume |
| Force-Stop restaurant | `is_active = false`, bump token versions, disconnect sockets |
| Activate or Force-Stop chain | Applies to every restaurant in the chain |
| Record subscription status | Plan, paid until date, last payment note **[Proposed]** |

Every stop and activate is written to an audit log with who, when and why **[Proposed]**.

**[Decision]** Should an unpaid subscription auto-stop on the paid-until date, or only on manual Force-Stop? Recommended: manual first, auto later.

---

## 5. Data model **[Proposed, aligned with Source]**

Every table below except `restaurants`, `chains` and `users` carries `restaurant_id` with RLS.

### 5.1 Platform and accounts

| Table | Key columns |
| :--- | :--- |
| `chains` | id, name, is_active |
| `restaurants` | id, chain_id (nullable), name, slug, is_active, subscription_plan, paid_until, currency |
| `users` | id, name, email, phone, username, password_hash, is_active, token_version |
| `memberships` | id, user_id, restaurant_id (or chain_id for owners), role |
| `staff_shifts` | id, restaurant_id, user_id, status (online, offline), changed_at, changed_by |
| `audit_log` | id, restaurant_id, actor_id, action, entity, entity_id, detail, created_at |

### 5.2 Menu and tables

| Table | Key columns |
| :--- | :--- |
| `categories` | id, restaurant_id, name, sort_order |
| `dishes` | id, restaurant_id, category_id, name, price_paise, veg, available, archived, sort_order |
| `tables` | id, restaurant_id, label (T1, T2), number, active, public_token |

### 5.3 Orders and billing

| Table | Key columns |
| :--- | :--- |
| `orders` | id, restaurant_id, table_id, source (guest, waiter), status, order_note, public_token, placed_by_user_id (nullable), idempotency_key, created_at |
| `order_items` | id, order_id, dish_id, dish_name_copy, unit_price_paise_copy, quantity, item_note |
| `bills` | id, restaurant_id, number, financial_year, table_id, subtotal_paise, discount_paise, tax_paise (nullable), total_paise, payment_mode, customer_phone, voided, void_reason, idempotency_key |
| `bill_orders` | bill_id, order_id |
| `bill_counters` | restaurant_id, financial_year, last_number |

### 5.4 Inventory and recipes

| Table | Key columns |
| :--- | :--- |
| `ingredients` | id, restaurant_id, name, base_unit (g, ml, pc), stock_cached, reorder_level, cost_per_unit_paise |
| `recipes` | id, restaurant_id, dish_id |
| `recipe_lines` | id, recipe_id, ingredient_id, quantity_base_unit |
| `stock_movements` | id, restaurant_id, ingredient_id, change_qty, reason (sale, purchase, waste, count, reversal), ref_bill_id, idempotency_key, created_at |

`stock_movements` is append-only (a trigger blocks UPDATE and DELETE). `stock_cached` can always be rebuilt from it.

### 5.5 CRM and finance

| Table | Key columns |
| :--- | :--- |
| `customers` | id, restaurant_id, phone_normalized, name, first_visit, last_visit, visit_count, total_spend_paise, segment, whatsapp_opt_in |
| `consent_events` | id, customer_id, type (granted, withdrawn), wording_shown, recorded_by, bill_id, created_at |
| `campaigns` | id, restaurant_id, name, segment_filter, template, scheduled_at, status |
| `campaign_messages` | id, campaign_id, customer_id, status (queued, sent, delivered, read, failed) |
| `expenses` | id, restaurant_id, category (electricity, water, rent, salary, other), amount_paise, period, note |

---

## 6. Core workflows

### 6.1 Order lifecycle **[Source + Proposed]**

```
Guest or Waiter creates order
        |
        v
   PENDING  (shown on Kitchen display)
        |  Kitchen taps start
        v
   COOKING (shown as Preparing)
        |  Kitchen taps ready
        v
   READY  -> push notification to the Waiter
        |  Waiter serves
        v
   SERVED
        |  Cashier bills
        v
   PAID
```

Cancel is allowed from PENDING and COOKING by Waiter or Manager, with a reason **[Proposed]**.

| Transition | Who |
| :--- | :--- |
| Created to Pending | Guest (own table) or Waiter |
| Pending to Cooking | Kitchen, Manager |
| Cooking to Ready | Kitchen, Manager |
| Ready to Served | Waiter, Manager |
| Served to Paid | Only through billing (Cashier, Manager, Owner) |
| Pending or Cooking to Cancelled | Waiter, Manager (guest only while Pending) |

**[Decision]** Waiter approval step. The first blueprint had a Waiter approve guest orders before the Kitchen saw them. This blueprint sends guest orders straight to Kitchen. Recommended for the pilot: keep the approval step as a setting per restaurant, off by default, so a prank order can be stopped when needed.

Each status change is one atomic database update (`UPDATE ... WHERE status = expected`), so two taps never create two results.

### 6.2 Table and context binding **[Source]**
- A guest order gets `table_number` automatically from the QR token.
- A waiter order uses a table picker.
- A table cannot be changed on an order after it is sent, except by a Manager **[Proposed]**.

### 6.3 Custom notes **[Source + Proposed]**
- Two levels: item note (for example "extra mayonnaise" on the burger) and order note.
- Plain text, maximum 200 characters each, stripped of markup.
- Displayed prominently on the Kitchen display and on the Cashier POS.
- Notes never change the price. If an extra is chargeable, the waiter adds it as a priced item **[Decision]**: extras with price, or notes only? The sample dataset mentions "+extra if billed", so extras may need a price list.

### 6.4 Kitchen to waiter notification **[Source]**
When the Kitchen marks an order Ready, the system pushes an event to the Waiter who owns the table, or to all Online waiters if no one is assigned **[Proposed]**. The Waiter app shows a sound and a banner, with the table number and the items.

Implementation: WebSocket event first. Browser push notifications are a later upgrade.

### 6.5 Billing and WhatsApp **[Source + Proposed detail]**
1. Cashier opens the POS and taps a table. Served orders are listed and the bill is pre-filled.
2. Cashier enters the customer phone number and optional discount (if allowed).
3. Cashier picks cash, UPI or card and taps Complete payment.
4. One database transaction: check orders are served and unpaid, take the next bill number, save bill and lines, mark orders paid, write stock deductions.
5. After commit, in background: generate the PDF, send it on WhatsApp, update the CRM, publish socket events.
6. A failure in step 5 never undoes the payment. The cashier sees a retry button for WhatsApp.

Bill numbers are per restaurant per financial year (April to March), from a locked counter row, with no gaps.

### 6.6 Stock deduction timing **[Decision]**

| Option | When stock is deducted | Good | Risk |
| :--- | :--- | :--- | :--- |
| A (your blueprint) | When the cashier finalizes the bill | Matches what was really sold, easy reversal on void | Stock looks higher than reality while food is being cooked |
| B (first blueprint) | When the order is accepted | Live stock, early low-stock warnings | Cancelled orders need reversals |

Default in this document: **A**, because it is your stated rule. If you choose B, only the trigger changes, not the tables.

---

## 7. Screens by role

### 7.1 Guest (no login)
- **Menu page:** restaurant name, table label, categories, dishes with price and veg mark, sold-out badge, search.
- **Cart:** quantities, item notes, order note, place order.
- **Order tracking:** status steps (Placed, Preparing, Ready, Served), live updates, cancel while Pending, order more.
- **Bill page:** opened from the WhatsApp link, shows the bill and a download button.

### 7.2 Waiter app
- Online or Offline toggle at the top.
- Table picker, full menu card, cart with item notes and order note.
- Send to Kitchen and POS.
- "My tables" list with order status per table and a Ready banner with sound.

### 7.3 Kitchen display (KDS)
- Columns: Pending, Preparing, Ready.
- Each card: table number, items with quantity, notes in bold, minutes waiting, late flag after a configurable time.
- Never shows prices **[Proposed]**.
- Sold-out toggle per dish.

### 7.4 Cashier POS
- Open tables list with total per table.
- Bill sheet: lines, notes, subtotal, discount, total, payment mode, phone field, WhatsApp consent checkbox (never pre-ticked) **[Proposed]**.
- Today's bills with a reprint or resend button.
- Shift totals by payment mode.

### 7.5 Manager panel
Three dashboards **[Source]**, plus management views:

1. **Staff operations:** list of waiters with Online or Offline status, last change time, toggle for each.
2. **Inventory and recipes:** stock levels, low-stock flags, recipes per dish, depletion against completed sales.
3. **Financial and overhead:** daily and monthly revenue, minus COGS, overhead and utilities, equals net operating profit.
4. **Table management:** grid of T1, T2, T3 and so on. Clicking a table shows its unique URL and a **Download Table QR Code** button (PNG and SVG).
5. **Menu management:** categories, dishes, prices, availability, with the 5-dish sample dataset loadable in one click.
6. **Staff management:** create, edit, deactivate, reset password for Cashier, Kitchen and Waiter.
7. **CRM and campaigns:** see section 10.

### 7.6 Owner panel
- Location switcher and an "all locations" view.
- Gross revenue, COGS, overhead, utility bills, net profit, with date range.
- Manager accounts: create, deactivate, reset password.
- Expense entry for utilities and overhead (electricity, water, rent, salary, other).

### 7.7 Super Admin panel
- Restaurants and chains list with status.
- Create restaurant plus its owner, Activate or Force-Stop switch, subscription fields, audit log.

---

## 8. Table QR codes **[Source + Proposed detail]**

- URL format: `https://<domain>/r/<restaurant-slug>/t/<table-token>`.
- The token is random and unguessable, so a guest cannot visit another table by changing a number.
- Download formats: PNG (print) and SVG (scalable).
- Each QR image shows the table label (T1) printed under the code.
- A bulk print sheet puts several QR codes on one A4 page.
- Regenerating a token invalidates the old printed QR. Use it if a QR is abused.
- Rate limits are per table token, not per IP, because all guests share the restaurant Wi-Fi.

---

## 9. Sample dataset: menu, recipes and stock deduction **[Source + Proposed seed data]**

### 9.1 Menu and recipes

| # | Dish | Category | Price | Recipe per serving | Custom note example |
| :-- | :--- | :--- | :--- | :--- | :--- |
| 1 | Classic Chicken Burger | Burgers | ₹180 | Burger Bun 1 pc, Chicken Patty 150 g, Mayonnaise 20 g, Lettuce 15 g | "Extra mayonnaise, cut in half" |
| 2 | Hyderabadi Chicken Biryani | Mains | ₹240 | Basmati Rice 200 g, Chicken 250 g, Biryani Masala 15 g, Ghee 20 ml | "Extra raita and extra spoon" |
| 3 | Grilled Chicken Shawarma Plate | Platters | ₹210 | Pita Bread 2 pcs, Grilled Chicken 180 g, Garlic Toum or Mayo 30 g, Pickles 20 g | "Extra lime and extra garlic mayo" |
| 4 | Masala Fries | Sides | ₹110 | Frozen French Fries 150 g, Peri-Peri or Masala Mix 10 g, Cooking Oil 25 ml | "Less spicy, extra ketchup sachets" |
| 5 | Fresh Lime Soda | Beverages | ₹70 | Fresh Lime 1 pc, Soda Water 250 ml, Sugar Syrup 30 ml | "Sweet and salt mix, extra lime wedge" |

### 9.2 Ingredient master (base units)

| Ingredient | Base unit | Used by dishes |
| :--- | :---: | :--- |
| Burger Bun | pc | 1 |
| Chicken Patty | g | 1 |
| Mayonnaise | g | 1 |
| Lettuce | g | 1 |
| Basmati Rice | g | 2 |
| Chicken (raw) | g | 2 |
| Biryani Masala | g | 2 |
| Ghee | ml | 2 |
| Pita Bread | pc | 3 |
| Grilled Chicken | g | 3 |
| Garlic Toum or Mayo | g | 3 |
| Pickles | g | 3 |
| Frozen French Fries | g | 4 |
| Peri-Peri or Masala Mix | g | 4 |
| Cooking Oil | ml | 4 |
| Fresh Lime | pc | 5 |
| Soda Water | ml | 5 |
| Sugar Syrup | ml | 5 |

Cost per unit is left blank on purpose. Costs must come from the restaurant's real purchase prices, not from guesses. A dish with a missing ingredient cost shows "cost incomplete" on the dashboard **[Proposed]**.

### 9.3 Worked example: deduction on bill finalization

Order: 2 x Classic Chicken Burger, 1 x Fresh Lime Soda.

| Ingredient | Calculation | Deducted |
| :--- | :--- | :--- |
| Burger Bun | 2 x 1 pc | 2 pc |
| Chicken Patty | 2 x 150 g | 300 g |
| Mayonnaise | 2 x 20 g | 40 g |
| Lettuce | 2 x 15 g | 30 g |
| Fresh Lime | 1 x 1 pc | 1 pc |
| Soda Water | 1 x 250 ml | 250 ml |
| Sugar Syrup | 1 x 30 ml | 30 ml |

Revenue: 2 x 180 + 70 = ₹430. The bill commits and seven ledger rows are written in the same transaction.

### 9.4 Rules for stock **[Proposed]**
- Quantities are stored in base units (g, ml, pc), shown in friendly units (kg, litre) in the screen.
- A voided bill writes reversal rows, never deletes rows.
- Stock can go negative; the screen flags it in red so staff can fix counts, rather than blocking the cashier.
- Purchase, waste and manual count each create their own ledger row with a reason.
- "Extra if billed" notes only deduct stock when the extra is added as a priced item **[Decision, see 6.3]**.

---

## 10. CRM and WhatsApp marketing **[Source + Proposed detail]**

### 10.1 How customers enter
1. At billing the cashier types the phone number.
2. After the bill commits, the CRM creates or updates the customer by restaurant and normalized phone.
3. The order history is linked through the bill, and the same bill is never counted twice.
4. Consent for marketing is a separate checkbox, never pre-ticked, and stored as an event with time, wording shown and who recorded it **[Proposed]**.

### 10.2 Visit-frequency segments **[Source: segments by visit frequency]**

| Segment | Default rule (editable by Manager) |
| :--- | :--- |
| New | 1 visit |
| Occasional | 2 to 3 visits in 30 days |
| Frequent | 4 to 7 visits in 30 days |
| Loyal | 8 or more visits in 30 days |
| Lapsed | No visit for 45 days |

A nightly job recalculates segments from order history.

### 10.3 Campaigns
- Pick a segment, pick an approved WhatsApp template, set the schedule, preview the audience count and cost, start.
- Only customers with recorded consent receive marketing messages.
- Quiet hours 9 pm to 9 am. At most one marketing message per customer per 7 days **[Proposed]**.
- A STOP reply sets opt-out at once.
- Results per campaign: sent, delivered, read, redeemed, revenue.

### 10.4 Rules
- Bills are service messages and are sent to any guest who gave a number, separately from marketing.
- Delete a customer's data on request.
- India's data protection law applies. A lawyer should review the consent wording and retention period before the pilot **[Proposed]**.

---

## 11. Financial and overhead dashboard **[Source + Proposed formulas]**

| Metric | Formula |
| :--- | :--- |
| Gross revenue | Sum of non-voided bill totals in the period |
| COGS | Sum of sale stock movements multiplied by ingredient cost per unit |
| Gross profit | Gross revenue minus COGS |
| Operational overhead | Sum of expenses in categories rent, salary, other |
| Utility bills | Sum of expenses in categories electricity and water |
| Net operating profit | Gross profit minus overhead minus utilities |
| Average bill | Gross revenue divided by number of bills |
| Top dishes | Quantity sold per dish |

- Daily and monthly views, with a drill-down into one day.
- Owner sees the same view per location and combined.
- If any ingredient cost is missing, COGS shows a warning that profit is overstated.
- Bills are in rupees in screens, integer paise in the database, so no rounding errors.

---

## 12. Realtime events **[Proposed]**

| Event | Sent to | Contains |
| :--- | :--- | :--- |
| order.created | Kitchen, Waiter, Cashier | order id, table label, status |
| order.status_changed | Kitchen, Waiter, Cashier, that guest | order id, new status |
| order.ready | The Waiter (or all Online waiters) | order id, table label |
| dish.availability_changed | Guests, Waiter, Manager | dish id, available |
| bill.paid | Cashier, that guest | bill id, order ids |
| restaurant.stopped | Everyone in that restaurant | reason code only |

Events contain no prices and no item lists. Screens refetch through the normal role-filtered API.

---

## 13. API outline **[Proposed]**

| Area | Endpoints |
| :--- | :--- |
| Auth | POST /auth/login, POST /auth/logout, GET /auth/me, POST /auth/change-password |
| Platform | GET/POST /admin/restaurants, POST /admin/restaurants/{id}/activate, POST /admin/restaurants/{id}/stop, same for /admin/chains |
| Accounts | GET/POST/PATCH /users, POST /users/{id}/reset-password, PATCH /users/{id}/deactivate |
| Shifts | PATCH /shifts/me, PATCH /shifts/{user_id}, GET /shifts |
| Menu | GET/POST/PATCH /menu/categories, /menu/dishes, PATCH /menu/dishes/{id}/availability |
| Tables and QR | GET/POST/PATCH /tables, GET /tables/{id}/qr?format=png or svg |
| Guest | GET /public/{slug}/t/{token}, GET /public/{slug}/menu, POST /public/orders, GET /public/orders/{token}, PATCH /public/orders/{token}/cancel |
| Orders | GET /orders/active, POST /orders, PATCH /orders/{id}/status |
| Billing | GET /bills/open, POST /bills, POST /bills/{id}/void, POST /bills/{id}/send-whatsapp, GET /bills/summary, GET /public/bills/{token}, GET /public/bills/{token}/pdf |
| Inventory | GET/POST/PATCH /ingredients, POST /stock/purchase, /stock/waste, /stock/count, GET /stock/movements, GET/PUT /recipes/{dish_id} |
| CRM | GET /customers, GET /segments, GET/POST /campaigns, POST /campaigns/{id}/start, webhook POST /webhooks/whatsapp |
| Finance | GET/POST /expenses, GET /dashboard/summary?from=&to=, GET /dashboard/day/{date} |

---

## 14. Non-functional requirements **[Proposed]**

| Area | Requirement |
| :--- | :--- |
| Security | Password hashing (Argon2 or bcrypt), httpOnly Secure cookie, token_version for instant logout, secrets only in `.env`, rotate any secret that was pasted into a chat |
| Reliability | Idempotency keys on orders, bills and stock entries, so a retry on bad Wi-Fi never doubles anything |
| Performance | Order screens refresh in under 2 seconds on restaurant Wi-Fi. Load-test one server before promising a restaurant count. |
| Backups | Nightly database dump to a second location, restore tested before the pilot |
| Observability | Request log with restaurant id, error log, health endpoint |
| Offline fallback | Paper notepad plus mobile hotspot, orders re-entered afterward |
| Time zone | Store UTC, show Asia/Kolkata, financial year April to March |

---

## 15. Acceptance checks

A feature is done only when these pass, on a real PostgreSQL.

1. Restaurant A cannot read or change anything of restaurant B, on any endpoint.
2. Force-Stop blocks logins, API calls, sockets and guest ordering within seconds, and Activate restores them.
3. A guest order from table T1 shows on the Kitchen display with T1 and the custom note.
4. Marking Ready sends a banner to the correct Waiter.
5. Completing a bill creates one bill number in sequence, marks orders paid, writes stock rows, and sends the WhatsApp PDF.
6. A WhatsApp failure does not stop or undo a payment.
7. A voided bill reverses its stock rows and its CRM visit.
8. The worked example in 9.3 produces exactly the seven deductions shown.
9. Segments recompute from order history and a campaign reaches only consented customers.
10. The dashboard net profit equals revenue minus COGS minus overhead minus utilities on a seeded day.

---

## 16. Build order **[Proposed]**

1. Docker, settings, database, UUID keys, auth, roles, tenants and RLS, super admin Activate and Force-Stop.
2. Staff accounts and shift toggle.
3. Menu, tables, QR download, sample dataset.
4. Guest and waiter orders with notes, status flow.
5. Realtime, Kitchen display, Ready notification.
6. Billing, PDF, WhatsApp, deploy to a server and test from a phone on mobile data (pilot gate).
7. Inventory, recipes, stock ledger and deduction.
8. CRM, segments, campaigns.
9. Financial dashboard, expenses, owner multi-location view.

---

## 17. Open decisions summary

| # | Decision | Recommended |
| :-- | :--- | :--- |
| 1 | Stock deducted at bill (your rule) or at order acceptance | Bill, as you wrote it |
| 2 | Waiter approval of guest orders | Setting per restaurant, off by default |
| 3 | Chargeable extras (priced items) or notes only | Priced extras if the restaurant charges for them |
| 4 | Void and discount rights | Manager and Owner only |
| 5 | Owner multi-location RLS approach | Set tenant per restaurant and combine in the service |
| 6 | Auto-stop on unpaid subscription | Manual first |
| 7 | GST on bills | Ask the first client. Keep tax fields ready but empty. |
| 8 | Who builds the rest: you with an AI tool, or a developer | Affects pace, not design |

---

## Implementation notes (kept in sync by Claude)
These are the user's explicit decisions made after this blueprint was written. They override the matching sections above.
- **No row-level security and no extra DB roles (overrides §2.4):** one database `restaurant` with a single `postgres` login. Isolation is enforced in the services (every query filters by `restaurant_id`), with HTTP-level cross-restaurant tests for every endpoint (acceptance check 1).
- **No Dockerfile / docker-compose / nginx container (overrides §2.2):** the user runs Postgres in Docker Desktop. The backend runs with uv on port 8000, the frontend with Vite.
- **Env files:** only `backend/.env`. No `.env.example`.
- **`chains` = `groups`** in the code and database (same concept). UUIDv4 keys (Python 3.12 has no stdlib UUIDv7).
- **Demo/dummy data is never committed.** The §9 sample menu is a product feature (Manager: "Load sample menu"), not a seed script.
- **Owner can also manage floor staff** (cashier, kitchen, waiter) and their shifts, not only managers (overrides §3.3 "Owner R"). Only the super admin creates owners.
- **POS + orders:** tapping a table in the POS pre-fills the bill with its Ready/Served orders (prices copied at order time); the cashier can add extra dishes. Stock is deducted when the bill is paid.
- **Blueprint v3 ("Comprehensive System Architecture", 2026-12-07) adopted, except RLS and Docker files** (the two decisions above stand). Built from it: Full/Half/Quarter portions (recipes are per Full portion; Half uses 1/2 and Quarter 1/4 of each ingredient, summed per ingredient and rounded half-up to whole base units); kitchen statuses `pending → cooking → ready → served` (`cooking` replaces v2's `preparing`); waiter "ready" alerts by 5-second polling (no websockets yet); WhatsApp PDF bill sent after the payment commits; CRM cohorts (one-time, repeat, frequent ≥ threshold, lapsed) per period with revenue; WhatsApp campaigns (consent only, no sends 21:00–09:00 IST, max one per customer per 7 days); owner consolidated multi-location dashboard.
- **Guest orders go straight to the kitchen** (no waiter approval step); notes are free text and never priced.
- **Role matrix (2026-12-08):** the super admin is the governance plane only (onboarding chains and independent venues, subscriptions, force-stop / reactivate, hard deletion); it gets no financial dashboard beyond the chain ledger's subscription view. A chain owner sees per-outlet Revenue / Expense / Net cards and a consolidated total for their own chain only. Independent owners and managers see only their single venue.
- **Owner of record and zero-state (2026-12-08):** every chain or venue has one owner of record; the chain's owner sees all its outlets (stopped and not-yet-open included) with explicit zero figures for an outlet without activity. The super admin sees no sales, costs or profit anywhere (governance table only).
- **Hierarchical ownership (2026-12-08):** a chain has one master owner (sees every outlet) and any number of regional / sub-owners, each seeing only the outlets the super admin assigned (one sub-owner per outlet). The super admin allocates them at chain creation and re-assigns outlets any time; access moves at once, tenant data never moves. The master dashboard shows a subtotal per region. Outlet managers are unchanged.
- **WhatsApp key failure (2026-12-08):** a key Meta rejects (re-check every 6 h, "Check now", or during a send) pauses all WhatsApp sending of that chain and alerts its managers / owners and the super admin; a passing re-check or a new key resumes. Payments are never affected.
- **Hard deletion (2026-12-08):** guarded purge only: the tenant must be force-stopped, its bills exported (ZIP of CSVs) within the last 24 h, and its code (or the chain's exact name) typed to confirm. The audit trail is kept. GST invoice retention (about 6 years) is the operator's responsibility: keep the export.
- Ingredient quantities are whole base units (g, ml, pc). Costs are entered as ₹ per kg / litre / piece and stored as paise per base unit.
