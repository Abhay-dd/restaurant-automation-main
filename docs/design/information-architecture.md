# Information architecture

## Navigation model
Navigation is grouped by job, in the order a service day runs: **Service → Menu & stock → Money → Guests → Platform → Setup**. The source is `NAV` in `frontend/src/components/Layout.jsx`. Each role sees only what it can use.

| Group | Destination | Waiter | Kitchen | Cashier | Manager | Owner | Super admin |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|
| Service | Dashboard | | | | ● | ● | ● |
| | Floor | ● | | ● | ● | ● | |
| | Orders | ● | | | ● | | |
| | Kitchen | | ● | | ● | | |
| | Billing (POS) | | | ● | ● | ● | |
| | Tables & QR | ● | ● | ● | ● | ● | |
| Menu & stock | Menu | ● | ● | ● | ● | ● | |
| | Inventory | | ● | | ● | ● | |
| Money | Expenses, Profit | | | | ● | ● | |
| Guests | Customers, Campaigns, Reviews & loyalty | | | | ● | ● | |
| Platform | Restaurants (chains / independents) | | | | | | ● |
| Setup | Staff | | | | ● | ● | |
| | Settings (WhatsApp API, Data hygiene, Tables, Staff) | | | | ● | ● | |
| | My account | ● | ● | ● | ● | ● | ● |

- **Line staff** (four or five destinations) get a bottom tab bar on phones. Their home is their working screen: waiter → Floor, kitchen → Kitchen, cashier → Billing.
- **Managers and owners** (13–16 destinations, in six groups of at most five) get the grouped sidebar, or a drawer on phones. Their home is the Dashboard.
- **Depth:** every screen is one level deep. Sub-views are tabs (Restaurants: Enterprise chains / Independent venues) or expanding sections (audit log).
- **Utility:** shift toggle, theme, account and logout sit at the bottom of the sidebar (desktop) or the top bar (phones), away from primary navigation.

## Guest surfaces (no login)
- `/r/:slug/t/:token` is the table QR menu. It has search, categories, cart, live order status and a confirmation after ordering.
- `/b/:token` is the bill a customer opens from WhatsApp. It looks like the printed receipt and has a PDF download.

## Labels
Labels use the restaurant's vocabulary (see voice.md). Renamed during the redesign:
- "POS / Bills" → **Billing (POS)**
- "Marketing" → **Campaigns** (what you actually make there)
- "Overhead bills" → **Expenses**

## Floor is the hub of service
Floor shows every table with its state and running bill, and links into Orders (`/orders?table=…`) and Billing (`/pos?table=…`) with the table already chosen. Orders and Billing remain as the working screens for taking an order and taking payment.

## Known IA debt
- Validate the grouping with a card sort with real managers before adding more destinations.
