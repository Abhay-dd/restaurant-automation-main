# Design QA checklist (run before any UI change ships)

## Automated
- [ ] `npm run build` passes.
- [ ] `npm run lint:design` passes. It checks:
  - contrast for every alias-token pair, in light and dark
  - that every form control has a label
  - that there are no raw colours or global palette tokens outside `tokens.css`

## Visual (light theme first, then dark)
- [ ] Only alias tokens are used, with no new hex values. New colours go into `tokens.css` as a role.
- [ ] One filled (primary) button per view; the rest are `.secondary`, `.link-btn` or row buttons.
- [ ] Headings use `h1`–`h4` (one `h1` per page, matching the nav label); body is 16px and tables 14px.
- [ ] Spacing comes from the 4px scale: tighter inside a group, wider between groups.
- [ ] Cards: white, 1px hairline, radius 12, padding 20. No tinted page sections.

## Layout
- [ ] No sideways scroll at 320, 390, 768, 1024 and 1440px wide, nor at 844×390 (phone landscape). Tables must turn into cards rather than scroll.
- [ ] Check 1024px wide: the sidebar is an icon rail there.
- [ ] Tap targets are at least 24×24px (WCAG 2.2 2.5.8); a checkbox inside a `<label>` counts the whole label. Text is never smaller than 12px.
- [ ] Text blocks stop at about 70 characters per line.
- [ ] Long names and numbers truncate or wrap without breaking the layout.

## Interaction and states
- [ ] Every async screen shows `<Loading/>`, then content or an error. Never a blank screen.
- [ ] Every list has an empty state that says what appears and how to get it.
- [ ] Success shows a `toast()`; errors stay on screen as `p.error` and keep what the user typed.
- [ ] Confirmations use `confirmDialog` / `promptDialog` (never `window.*`), with a verb on the button.
- [ ] Touch targets are at least 40px (44px on touch screens); kitchen and guest actions at least 44px.
- [ ] Keyboard: tab order follows the visual order, the focus ring is visible, Esc closes dialogs and the drawer.
- [ ] `prefers-reduced-motion` turns off animations; nothing important depends on motion.

## Content (voice.md)
- [ ] Buttons start with a verb; labels are sentence case; placeholders are examples.
- [ ] Money is formatted like ₹1,234.00; dates use `fmtWhen` / `fmtDay`.
- [ ] Messages name the table, bill or dish and the result. No codes, no blame.
