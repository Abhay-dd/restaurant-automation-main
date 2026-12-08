# Heuristic evaluation and design-debt audit

**Scope:** every staff screen (16), login, the guest menu, the public bill and super admin.
**Viewports:** 390 (phone), 820 (tablet), 1366 (laptop).
**Method:** Nielsen's 10 heuristics, WCAG 2.2 AA, and the visual-critique dimensions (hierarchy, typography, colour, composition, density, affordance, brand).
**Severity scale:** 0–4 (4 = must fix before release).

## Fixed in this redesign
| # | Finding | Heuristic / criterion | Sev | Fix |
|---|---|---|:-:|---|
| 1 | 36 inputs had **only placeholder text**, and 32 selects, number and date fields had **no label at all**. Screen readers announced nothing, and the hint vanished on typing. | WCAG 1.3.1, 3.3.2, 4.1.2 · Recognition over recall | 4 | Visible top labels on every create form; `aria-label` on contextual fields. `npm run lint:design` now blocks unlabelled controls. |
| 2 | 31 browser `confirm()` / `prompt()` pop-ups: unstyled, buttons labelled "OK", easy to approve by reflex | Consistency · Error prevention | 3 | `confirmDialog` / `promptDialog`: in-app modal, verb buttons ("Make new QR"), red for destructive actions, Esc and scrim cancel |
| 3 | Success messages were permanent green banners at the top of the page, far from the action that triggered them | Visibility of system status | 2 | Self-dismissing toasts that name the result. Errors still persist |
| 4 | Bare "Loading…" text and blank screens while data loads | Visibility of system status | 2 | Skeleton `Loading` component with screen-reader text |
| 5 | Empty states that just said "Nothing here." / "No X yet." | Help users recognise what to do | 2 | Every empty state says what appears there and how to get it |
| 6 | Type steps were too close (card title 18 over body 16, ratio 1.125), so hierarchy was weak | Visual hierarchy (≥1.25× per level) | 2 | Scale 12/14/16/18/20/24/28/32/40 with semantic `--type-*` roles |
| 7 | Help paragraphs ran up to 150+ characters per line | Readable measure 45–75 | 1 | `--measure: 70ch` on running text |
| 8 | On phones, line staff (waiter, kitchen, cashier) reached their four screens through a hidden hamburger | Navigation patterns · Fitts | 3 | Bottom tab bar for roles with at most five destinations, plus a tappable shift chip in the top bar |
| 9 | Billing and Orders were rendering 564px wide on a 390px phone (horizontal zoom-out) | Responsive · Consistency | 3 | The two-column POS grid only applies above 1100px; grid children `min-width: 0` |
| 10 | The guest got no clear moment of success after ordering: the cart just vanished | Peak-end rule · System status | 3 | A green "Your order is with the kitchen" card with item count and total |
| 11 | Page titles didn't match the nav (Marketing vs Campaigns, Overhead bills vs Expenses, POS vs Billing) | Consistency · Information scent | 2 | Titles aligned with nav labels |
| 12 | Three date formats ("8/12/2026, 12:49:03 am", "8/12/2026", "8 Dec") | Consistency | 1 | `fmtWhen` / `fmtDay` everywhere |
| 13 | Hard-coded colours (hero, WhatsApp bubble, veg marks, danger hover) outside tokens | Token compliance | 1 | All moved to alias tokens; lint blocks new ones |
| 14 | Muted text on hover rows was 4.34:1; dark-mode input borders were 2.36:1 | WCAG 1.4.3 / 1.4.11 | 3 | Retuned; all 68 checked pairs pass |
| 15 | Kitchen gave no acknowledgement when a ticket moved | Doherty threshold · Feedback | 1 | Toast: "Table T1 is ready. The waiter has been alerted." |

## Fixed in the second pass (previously open)
| # | Finding | Sev | Fix |
|---|---|:-:|---|
| A | Wide data tables scrolled sideways on phones | 2 | Below 600px every table with headers turns into one card per row, each value labelled with its column name. `components/stackTables.js` copies the headers automatically. |
| B | Waiters and cashiers switched between Orders, Tables and Billing to see one table | 2 | New **Floor** screen (`/floor`). Every table is a tile showing its state (ready, running late, in the kitchen, to bill, free), waiting time and running bill, with filters. Tapping a tile opens the table's orders with Mark served, Cancel, Take order / Add dishes, and Bill ₹X; the links open Orders or Billing with that table already chosen. It's the waiter's home screen. |
| C | Reversible actions asked "are you sure?" | 2 | Removing a dish, deleting an expense, deactivating staff and deleting a WhatsApp rule now act at once, and the toast offers **Undo** for 7 s. Confirmation remains only for actions that can't be undone, such as erasing data, sending a campaign, replacing a QR or removing the WhatsApp key. |
| D | 16+ sidebar items for managers | 1 | A **Settings** hub (`/settings`) holds WhatsApp API and Data hygiene, plus shortcuts to Staff and Tables. The Settings sidebar item stays highlighted on those screens. |
| E | Subscription edits were three prompts in a row | 1 | One form dialog (`formDialog`) with Plan, Paid until (date picker) and Note |
| F | Emoji used as UI icons | 1 | Replaced with `Icon` glyphs: alert and chat in the staff inbox, a clock on POS table chips |
| G | No revenue trend on Profit | 1 | A bar chart of revenue by day. Days with no sales show as zero, there's a tooltip on hover, the colour was checked against light and dark backgrounds, and the By day table remains as the accessible version. |

## Still open
- The ingredient and staff rows have many inline actions. On phones they wrap well, but a "more" menu per row would be tidier.
- Validate the proto-personas with real staff (people-and-service.md) before the next big IA change.
