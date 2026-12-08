# Voice and tone

**Voice:** the calm, experienced manager. They're brief and specific, they assume you're busy, and they never make you feel stupid.

| Situation | Tone | Example |
|---|---|---|
| Loading | Present, calm | "Getting the menu…", "Checking the WhatsApp connection…" |
| Empty | Invitational: say what belongs here and how to get it | "No new orders. New orders from tables and waiters appear here." |
| Success | Warm, brief, names the thing | "Bill 2026-27/6 paid · ₹430.00 (upi). Stock deducted." |
| User error | Clear, blame-free, one next step | "Password must be at least 8 characters" |
| System error | Owns it, apologises once, gives a way forward | "Sorry, this screen hit a problem. That was our fault, not yours. Your data is safe." |
| Confirmation | States the consequence, button is the verb | "Make a new QR for T1? The printed QR for this table will stop working." → **Make new QR** / Go back |
| Guest-facing | Warm, simple English, no jargon | "Your order is with the kitchen. Watch the status below." |

## Rules
- **Buttons start with a verb and name the outcome:** "Add dish", "Send to kitchen", "Complete payment". Never "OK", "Submit" or "Yes".
- **Labels:** sentence case, 1–3 words, always visible above the field. Mark optional fields with " · optional" and leave required fields unmarked (most fields are required).
- **Placeholders show an example**, never the label: "e.g. Paneer tikka", "10-digit mobile".
- **Use the restaurant's own words:**
  - "table", "bill", "dish", "shift", "out of stock", "waiter".
  - Not "entity", "transaction", "SKU", "session" or "resource".
- **Money:** ₹ before the number, two decimals, Indian grouping (₹2,430.00).
- **Dates:** "8 Dec, 1:18 am" for date and time, and "8 Dec 2026" for dates alone (`fmtWhen`, `fmtDay` in `api/services.js`).
- **No exclamation marks in staff screens.** One is allowed in guest copy ("Enjoy your meal!").
- **Never expose internal ids, codes or stack traces** to restaurant staff. Error codes stay in logs.
