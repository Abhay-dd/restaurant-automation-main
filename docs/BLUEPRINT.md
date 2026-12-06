# Multi-Tenant Restaurant Automation Platform: System Architecture & Role Blueprint

## 1. Core Database & Multi-Tenancy Architecture
* **Database Engine:** PostgreSQL with **Row-Level Security (RLS)** enforced at the database layer to guarantee strict data isolation across single and multi-restaurant tenants.
* **Primary Key Strategy:** Application-generated **UUIDv4/UUIDv7** across all tables (`tenants`, `restaurants`, `users`, `menu_items`, `orders`, `inventory_items`, `recipes`, `customers`) for unguessable identifiers and seamless distributed scaling.
* **Environment & Containerization:** Containerized backend services orchestrated alongside PostgreSQL via Docker Desktop (`Dockerfile` + `docker-compose.yml`) with persistent database volumes and `.env`-mapped secrets.

---

## 2. Role Hierarchy & Access Control Matrix

| Role | Scope | Primary Responsibilities & Permissions |
| :--- | :--- | :--- |
| **Super Admin** | Global Platform | • Full monetization & subscription enforcement.<br>• Instant global **Activate / Force-Stop (Deactivate)** toggles for individual restaurants or entire multi-restaurant chains. |
| **Owner** | Tenant / Multi-Location | • Consolidated financial dashboards across all owned locations.<br>• Tracks gross revenue, COGS, operational overhead, and utility bills to calculate net profit.<br>• Provisions and manages **Manager** accounts. |
| **Manager** | Single Restaurant | • **Staff Control:** Provisions Cashier, Kitchen, and Waiter accounts; toggles staff `Online / Offline` shift status.<br>• **Menu & QR Management:** Configures menu items, pricing, availability, and QR code self-ordering tables.<br>• **Inventory & Recipes:** Manages raw stock levels, links ingredients to dishes (recipe costing), and tracks auto-depletion.<br>• **CRM & Marketing:** Segments customer visit frequency from order history and runs targeted WhatsApp campaigns. |
| **Cashier** | Single Restaurant (POS) | • Processes table and QR payments.<br>• Auto-generates and dispatches digital bills via **WhatsApp**.<br>• Finalizing a bill triggers real-time ingredient stock deduction. |
| **Kitchen Staff** | Single Restaurant (KDS) | • Views incoming orders (from QR self-ordering and Waiter apps) with table numbers and custom preparation notes.<br>• Updates order preparation statuses (`Preparing`, `Ready`). |
| **Waiter** | Single Restaurant (Floor) | • Toggles `Online` shift status.<br>• Accesses full digital menu card via Waiter App, assigns **Table Numbers**, adds **Custom Order Notes** (e.g., *extra mayonnaise, extra spoon, extra lime*), and pushes orders to Kitchen/POS. |
| **Guest (Customer)** | Table-Specific (No Login) | • Scans table-specific QR code to view live menu.<br>• Places self-orders with **Custom Order Notes** (e.g., *extra mayonnaise, no spice*) tied automatically to their table number. |

---

## 3. Operational Workflows & System Rules

### A. Ordering & Custom Notes Flow (QR Guest & Waiter App)
1. **Table & Context Binding:** Every order originates either from a scanned table QR code (auto-binding `table_number`) or the Waiter App (manual `table_number` selection).
2. **Custom Order Notes:** Both Guests and Waiters can attach item-level or order-level text notes (e.g., *"Extra mayonnaise, extra spoon, extra lime"*) that display prominently on the Kitchen Display System (KDS) and Cashier POS.
3. **Fulfillment & Billing:** Kitchen prepares and marks the order ready; Cashier settles the bill, sends the WhatsApp receipt, and commits inventory deductions.

### B. Subscription & Access Enforcement
* Every API request validates the restaurant's `is_active` status enforced by the **Super Admin**.
* If a restaurant or multi-restaurant tenant is **Force-Stopped**, all logins (Owner, Manager, Staff) and Guest QR ordering endpoints immediately suspend operations until reactivated.

---

## 4. Sample Menu, Recipe Linking & Stock Deduction Dataset (6 Items)

| Menu Item | Category | Price | Linked Recipe Ingredients (Per Serving) | Custom Note Example | Stock Deduction on Sale |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Classic Chicken Burger** | Burgers | ₹180 | • Burger Bun: `1 pc`<br>• Chicken Patty: `150 g`<br>• Mayonnaise: `20 g`<br>• Lettuce: `15 g` | *"Extra mayonnaise, cut in half"* | Deducts `1 pc` Bun, `150 g` Patty, `20 g` Mayo (+extra if billed), `15 g` Lettuce |
| **2. Hyderabadi Chicken Biryani** | Mains | ₹240 | • Basmati Rice: `200 g`<br>• Chicken: `250 g`<br>• Biryani Masala: `15 g`<br>• Ghee: `20 ml` | *"Extra raita and extra spoon"* | Deducts `200 g` Rice, `250 g` Chicken, `15 g` Masala, `20 ml` Ghee |
| **3. Grilled Chicken Shawarma Plate** | Platters | ₹210 | • Pita Bread: `2 pcs`<br>• Grilled Chicken: `180 g`<br>• Garlic Toum/Mayo: `30 g`<br>• Pickles: `20 g` | *"Extra lime and extra garlic mayo"* | Deducts `2 pcs` Pita, `180 g` Chicken, `30 g` Garlic Mayo, `20 g` Pickles |
| **4. Masala Fries** | Sides | ₹110 | • Frozen French Fries: `150 g`<br>• Peri-Peri/Masala Mix: `10 g`<br>• Cooking Oil: `25 ml` | *"Less spicy, extra ketchup sachets"* | Deducts `150 g` Fries, `10 g` Masala Mix, `25 ml` Oil |
| **5. Fresh Lime Soda** | Beverages | ₹70 | • Fresh Lime: `1 pc`<br>• Soda Water: `250 ml`<br>• Sugar Syrup: `30 ml` | *"Sweet and salt mix, extra lime wedge"* | Deducts `1 pc` Lime, `250 ml` Soda, `30 ml` Syrup |
| **6. Chocolate Brownie Sundae** | Desserts | ₹160 | • Chocolate Brownie: `1 pc`<br>• Vanilla Ice Cream: `100 g`<br>• Chocolate Sauce: `20 ml` | *"Serve with two spoons"* | Deducts `1 pc` Brownie, `100 g` Ice Cream, `20 ml` Sauce |

---

## Implementation notes (added by Claude; how this blueprint maps onto the code and build steps)
- **No Dockerfile / docker-compose (user decision):** only PostgreSQL runs in Docker Desktop, started manually by the user. The backend (uv) and frontend (Vite) run directly on the machine. §1's containerized backend is dropped.
- **No row-level security (user decision, after the trade-off was explained):** one database `restaurant` with a single `postgres` login. Postgres doesn't apply RLS to superusers, so §1's RLS is replaced by application-enforced isolation: every query filters by `restaurant_id`, covered by HTTP-level isolation tests.
- **`tenants` = `groups`** in the code (a chain; a single outlet is a group of one). UUIDv4, generated in the app.
- **The blueprint overrides `docs/BUILD_STEPS.md` where they differ:**
  - **Stock deduction happens when the cashier finalizes the bill** (§2 Cashier, §3A.3), not when the order is approved as build step 9 says. The step-3 hook moves to the billing transaction (step 5), and the real deduction is built in step 9.
  - **Kitchen statuses** are `preparing` and `ready`; the guide's `cooking` is renamed `preparing`.
  - **Staff toggle their own Online status** (§2 Waiter). Managers and owners can also toggle anyone they manage.
- **Notes:** both item-level and order-level notes, written by guests and waiters (step 3). They are free text with a length limit, shown on the kitchen screen and at the cashier, and **never change the price**. "+extra if billed" (burger mayo) needs priced add-ons; that's deferred until asked for.
- **Force-stop also blocks guest QR menu and ordering** (§3B). Every public route from step 2 on checks restaurant and group active.
- **§4 dataset:** step 2 seeds this menu (prices stored in paise), and step 9 seeds these recipes and ingredients.
