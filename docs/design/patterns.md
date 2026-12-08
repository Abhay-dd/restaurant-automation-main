# Interaction patterns

## Forms (form-design)
- Every field has a **visible label above it**: `<label className="field-inline"><span className="field-label">Dish name</span><input …/></label>`.
- Fields that only make sense in context use `aria-label` instead: search boxes, notes on a dish row, table cells. **No control may be unlabelled.** The QA check is in qa-checklist.md.
- The placeholder is an example ("e.g. Paneer tikka"), never the label.
- Optional fields are marked " · optional". Required fields aren't marked.
- Width matches the expected input: price 100px, name 180px, message full width.
- When an error comes back, the form keeps what was typed. Errors appear as a red banner (`p.error`) and stay until the next attempt.

## Feedback (feedback-patterns, Doherty threshold)
| Event | Pattern | Where |
|---|---|---|
| Action succeeded | **Toast**: dark pill, check icon, names the thing, auto-dismisses after 4s | `toast()` from `components/Toast.jsx`. Bottom-right on desktop, bottom-centre above the tab bar on phones |
| Action failed | **Error banner** (`p.error`): icon plus message, stays until resolved | Top of the card or page |
| Needs attention | **Notice banner** (`p.notice`) | Top of the page |
| Order ready | Ready alert bar for waiters and managers | `ReadyAlerts` |
| Press | Visual change within 100ms; the button is disabled while the request runs ("Sending…") | All buttons |

## Undo before confirm (principles.md §4)
If the app can reverse an action, do it immediately and offer **Undo** in the toast:
`toast('X removed.', 'ok', { action: { label: 'Undo', run: restore } })`. Toasts with Undo stay for 7 s.
Used for: remove a dish, delete an expense, deactivate staff, delete a WhatsApp rule.

## Confirmation (error-handling-ux)
Use `await confirmDialog(message)` or `await promptDialog(message, default)` from `components/Dialog.jsx`. **Never use the browser's `window.confirm` or `window.prompt`.**
- **Behaviour:** native `<dialog>` with a focus trap, Esc to cancel, a click on the scrim cancels, and the page behind is dimmed.
- **Confirm button text** comes from the message's verb ("Delete", "Make new QR", "Cancel order"). Destructive actions get the red style.
- **Cancel button** is "Go back", or "Keep order" for guests.
- Only ask when the action can't be undone or affects other people.
- When a dialog needs several fields, use `await formDialog(title, fields)`, never a chain of prompts.

## Loading (loading-states)
- `<Loading label="Getting the menu" />` shows a skeleton shaped like a card, with a screen-reader label. It never shows a bare "Loading…" or a blank screen.
- The dashboard numbers load as skeleton tiles.
- Each screen fades in (180ms) instead of popping in.
- Don't show a spinner for actions under 400ms. The button state is enough.

## Tables at every width
Every table with a `<thead>` becomes cards (one per row, first cell as the title, other cells labelled with their column name) in two cases: on phones (<768px), or at **any** width where it would overflow its card. On tablets the cards sit in a grid. This is automatic (`components/stackTables.js` sets `.is-stacked`, re-checked on resize), so always give tables a `<thead>` and never give them a fixed `min-width`.

## Charts (dataviz skill)
- One series uses one hue (`--color-action`) with no legend; the title names it.
- Bars have a 2px gap and 4px rounded tops on a zero baseline, over a recessive grid.
- Show a tooltip on hover.
- Always keep a table with the same numbers.
- Never use two y-axes.
- See `components/RevenueChart.jsx`.

## Empty states (ux-writing)
Every empty state says **what will appear here** and **how to get it**. For example: "No new orders. New orders from tables and waiters appear here." Empty kitchen columns use a dashed outline, so the column still reads as a place things will land.

## Navigation (navigation-patterns, Hick, Miller, serial position)
- **Desktop:** a sidebar grouped into five or six labelled chunks of two to five items each. The active item has a saffron-tinted pill, saffron text **and** a tinted icon, so it doesn't rely on colour alone.
- **Phones:**
  - Roles with three to five destinations (waiter, kitchen, cashier) get a **bottom tab bar** in thumb reach. The hamburger stays for shift, theme and logout.
  - Managers and owners get a drawer.
- **Shift status:** always visible in the phone top bar as a tappable chip ("On shift" / "Off shift").
- **Positions:** Dashboard comes first; My account and Log out come last (serial-position effect).

## Peak and end moments (peak-end rule)
- **Guest places an order:** a green confirmation card at the top ("Your order is with the kitchen · 1 item · ₹180.00"), and the live status below.
- **Cashier completes payment:** a toast with the bill number, amount and mode, and the stock deduction confirmed.
- **Kitchen marks ready:** a toast that confirms the waiter was alerted.
