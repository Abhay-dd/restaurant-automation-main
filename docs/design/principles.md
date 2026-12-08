# Design principles

These are ranked. When two of them conflict, the higher one wins.

## 1. The rush hour decides
**Statement:** Design for 8:30 pm on a Saturday: greasy fingers, a queue at the counter, ten tickets on the rail.
- **Why:** Most of the product's value is created at peak service. A screen that works at 3 pm but fails at 8:30 pm has failed.
- **Do:**
  - Kitchen buttons are 48px tall and full width.
  - Waiters, kitchen staff and cashiers get a bottom tab bar on phones.
  - Order status shows a coloured left border **and** a text label.
- **Don't:** Hide the "Mark ready" button behind a menu to save space.
- **Trade-off:** We accept denser back-office screens so that floor screens can be big and sparse.

## 2. Say what happened, in the restaurant's words
**Statement:** Every message names the thing (table, bill, dish) and the result. It never shows a code or blames the person.
- **Do:** "Table T1 is ready. The waiter has been alerted." and "Bill 2026-27/6 voided. Stock and customer visit reversed."
- **Don't:** "Success", "Error 409", "Invalid input".
- **Trade-off:** Messages are longer, but each one is unambiguous.

## 3. One obvious next step
**Statement:** Every view has exactly one filled (primary) button. Everything else is secondary, a link, or in a table row.
- **Why:** This follows the von Restorff and Hick's laws: the eye lands on the different thing, and fewer equal choices make decisions faster.
- **Do:** POS uses "Complete payment". Kitchen tickets each show only their next status.
- **Trade-off:** Some secondary actions need one more click.

## 4. Undo-able beats "are you sure?"
**Statement:** Ask for confirmation only when an action can't be reversed or affects someone else, such as voiding a bill, erasing a profile or replacing a QR code. Use the in-app dialog, never the browser pop-up, and label the button with the verb.
- **Trade-off:** Until real undo exists for every action, some confirmations remain.

## 5. Calm surfaces, loud status
**Statement:** The canvas and cards are plain white with hairline borders. Colour is reserved for state (ready, late, out of stock, failed) and for the one primary action.
- **Why:** If everything is colourful, nothing stands out (von Restorff), and status colours must carry meaning (law of similarity).
- **Trade-off:** It's less decorative. Polish comes from consistency (the aesthetic-usability effect), not ornament.

## 6. Convention first
**Statement:** We use patterns people already know from other apps: logo and name top-left, a sidebar on desktop, tabs at the bottom on phones, X to close, a ₹ prefix on prices. We only invent where restaurants need something those apps don't have (Jakob's law).
