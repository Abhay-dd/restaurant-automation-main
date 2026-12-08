# People, jobs and the service

> **Status: proto-personas.** These come from the product's roles and the blueprint, not from interviews. Before they drive a big decision, validate them with two or three staff per role using `design-research/interview-script` and `usability-test-plan`.

## Roles and their jobs to be done
| Role | Context | Main job ("When … I want to … so I can …") | Fears | Design response |
|---|---|---|---|---|
| **Waiter** | On their feet, phone in one hand, many tables | When a table orders, I want to send it to the kitchen in seconds, so I can get to the next table | Wrong order, forgetting a ready dish | Bottom tabs; dish tiles; ready alerts with the table name; notes per dish |
| **Kitchen** | Tablet on the pass, wet or greasy hands, noise | When tickets arrive, I want to see what's new, cooking and waiting, so nothing goes out late | Missing a ticket, late orders | Three-column board; 48px full-width buttons; red "late" border after 20 min; toast confirms each move |
| **Cashier** | Counter, queue, cash drawer | When a guest pays, I want the right total and a receipt on WhatsApp, so the queue keeps moving | Wrong amount, failed WhatsApp | Table chips with running totals; server-set totals; one primary "Complete payment" button; WhatsApp status column with Retry |
| **Manager** | Floor and back office, interrupted constantly | When I glance at the system, I want to know what needs me now, so I can fix it before guests notice | Stock-outs, staff no-shows, unhappy reviews | Dashboard hub cards (orders, floor, low stock), each with a link to act |
| **Owner** | Off-site, one or many outlets | When I check in, I want to know if I made money and where, so I can decide on costs | Losses hidden by incomplete costs | KPI tiles with net profit; a warning when food cost is incomplete; all-locations table |
| **Guest** | At the table, own phone, first visit | When I'm hungry, I want to order without waiting for a waiter, so I eat sooner | Order lost or wrong | Search, veg marks, portions, a clear "Your order is with the kitchen" confirmation and live status |

## Service blueprint: dine-in order to bill
| | Order | Cook | Serve | Pay | After |
|---|---|---|---|---|---|
| **Evidence** | QR on the table, menu on the phone | Ticket on the KDS | Dish at the table | Bill, WhatsApp message, PDF | Review request, loyalty reward |
| **Guest** | Scans, chooses, places the order | Watches status | Eats | Pays at the counter | Opens the bill, maybe reviews |
| **Frontstage** | Waiter takes the order (or the guest self-orders) | — | Waiter serves on the ready alert | Cashier completes payment | — |
| *line of visibility* | | | | | |
| **Backstage** | Order is created and the kitchen notified | Kitchen moves New → Cooking → Ready | Waiter marks served | Stock deducted by recipe; customer visit recorded | Engagement job sends review/loyalty messages |
| **Support** | Menu, availability, table token | Out-of-stock toggles | Ready-alert polling | Billing service, WhatsApp API, PDF | Engagement scheduler, CRM hygiene |

**Fail points and how the design guards them:**
1. **A dish runs out mid-order.** Out-of-stock toggles in the kitchen update the guest and waiter menus within 30s, and the cart drops sold-out lines.
2. **A ready dish waits too long.** Ready alerts name the table, and the kitchen toast confirms the waiter was alerted.
3. **The WhatsApp bill fails.** The POS shows a per-bill status with Retry; the cashier never has to check Meta.
4. **Wrong total.** The server always sets the amount and the POS says so ("final amount is set by the server").

**Floor view (built):** `/floor` combines tables, open orders and running bills in one screen, so a waiter no longer switches between Orders and Tables, nor a cashier between Billing and Orders.
