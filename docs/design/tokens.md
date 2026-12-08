# Tokens

Source of truth: `frontend/src/styles/tokens.css`. The token layers are:
- **Global tokens** (`--brand-*`, `--gray-*`, `--green-*` …) hold raw values.
- **Alias tokens** (`--bg-*`, `--color-*`, `--border-*`, `--type-*`) hold meaning. Components may use **only** these.
- **Themes** (light is the default; dark is optional) override alias tokens only.

## Surfaces (no other backgrounds are allowed)
| Token | Light | Use |
|---|---|---|
| `--bg-canvas` | `#FFFFFF` | App background (html, body) |
| `--bg-surface` | `#FFFFFF` | Cards, tables, forms, sidebar, tab bar |
| `--bg-surface-elevated` | `#FFFFFF` + `--shadow-lg` | Drawer, dialogs, skip link |
| `--bg-surface-subtle` | `#FAFAF9` | Table headers, KDS columns, disabled controls, code |
| `--bg-surface-hover` | `#F5F5F4` | Hover / pressed rows and items |
| `--bg-overlay` | stone 45% | Scrim behind drawer and dialog |
| `--border-hairline` | `#E7E5E4` | Separates every surface from the canvas |
| `--border-input` | `#8F8781` (3:1) | Input outlines |

## Colour roles
| Role | Light | Notes |
|---|---|---|
| `--color-text` | `#1C1917` | Body and headings |
| `--color-text-secondary` | `#475569` | Supporting text |
| `--color-text-muted` | `#6B645F` | Meta, placeholders, disabled (≥4.5:1 on every surface) |
| `--color-action` | saffron-700 `#C2410C` | The one primary button per view; white text 5.2:1 |
| `--color-link` | saffron-800 `#9A3412` | Links and link-buttons |
| `--color-focus` | saffron-600 `#EA580C` | 2px focus ring, offset 2px |
| success / warning / danger / info | green / yellow / rose / blue | Each has `-bg`, `-border`, `-text` and solid variants; always paired with an icon or label |

Contrast: all 37 text/background pairs pass WCAG AA in both themes (text 4.5:1; borders, focus and large text 3:1).

## Fonts
`--font-display` is Plus Jakarta Sans (headings, KPI numbers); `--font-sans` is Inter (everything else). Both come from `@fontsource-variable/*` in `main.jsx`.

## Type (modular scale ≈1.25)
| Role token | Size | Weight / leading | Use |
|---|---|---|---|
| `--type-display` | 40 | 700 / 1.1 | Login hero only |
| `--type-h1` | 32 (28 on phones) | 700 / 1.2 | Page title, one per page |
| `--type-h2` | 24 | 600 / 1.2 | Section title |
| `--type-h3` | 20 | 600 / 1.2 | Card title |
| `--type-h4` | 18 | 600 | Sub-section |
| `--type-body` | 16 | 400 / 1.5 | Body; never smaller for guest text |
| `--type-small` | 14 | 400 / 1.35 | Tables, helper text, buttons |
| `--type-caption` | 12 | 600 | Field labels, badges, column headers (uppercase +0.06em) |

- Running text stops at `--measure` (70ch).
- Numbers use tabular figures.

## Space (4px base)
`--space-1` 4 · `-2` 8 · `-3` 12 · `-4` 16 · `-5` 20 · `-6` 24 · `-8` 32 · `-10` 40 · `-12` 48 · `-16` 64.
- Within a group (label to field, icon to text): 4–8.
- Between fields: 8–12.
- Card padding: 20.
- Between cards: 16.
- Between page sections: 32.

## Shape and elevation
- **Radius:** sm 6 · md 10 (controls) · lg 14 (cards) · xl 20 (dialogs) · full (badges, chips).
- **Shadow:** xs (cards) · sm (buttons) · md · lg (drawer, dialog, toast).

## Motion
| Token | Value | Use |
|---|---|---|
| `--dur-fast` | 120ms | Hover, press, colour changes |
| `--dur-base` | 180ms | Screen fade-in, dialog/toast entrance |
| `--dur-slow` | 280ms | Drawer slide |
| `--ease-decelerate` | (0,0,.2,1) | Things entering |
| `--ease-accelerate` | (.3,0,1,.3) | Things leaving |
| `--ease-standard` | (.2,0,0,1) | Moving between states |

`prefers-reduced-motion: reduce` turns all of these off globally in `base.css`.

## Touch and layout
- **Touch targets:** `--target-min` is 40px, or 44px on coarse pointers. Kitchen actions are 48px.
- **Layout:** sidebar 248px, content max 1280px.
- **Breakpoints: 480 / 768 / 1024** (checked at 320, 360, 375, 390, 414, 768, 1024, 1280 and 1440px, plus landscape 568×320, 640×360, 812×375, 844×390, 896×414 and 1024×1366):
  - **<480px:** tabs share one row; the top bar shows the page name only.
  - **<768px (phones):** tables become cards, form grids are one field per line, menu dishes become compact cards, KPI tiles sit two per row, the Floor grid has two columns, the kitchen board is one column, and guest dish cards show photo + name, then a row of portion chips, then a full-width Add button.
  - **768–1023px (tablets):** form grids are three per line. The kitchen board has three columns.
  - **<1024px:** the drawer (hamburger), or the bottom tab bar for roles with at most 5 screens. Two-column screens and the login page stack. Chips and checkboxes grow to touch size.
  - **1024–1199px:** the sidebar becomes a 72px icon rail; labels stay available to screen readers and appear as tooltips. POS sits side by side.
  - **Short landscape (height ≤500px):** the guest menu pins nothing (search, headings and cart scroll with the page).
  - **Headings** are fluid (`clamp()`): they shrink on phones and reach their full token size by about 1024px.
  - **Dialogs** are `min(92vw, 440px)` wide and scroll inside when taller than the screen.
  - **≥1200px:** the full sidebar; content is at most 1280px wide and centred.
