# Mood

**Personality keywords:** dependable · quick · calm under pressure · plain-spoken · quietly premium.

**It should feel like:** a well-run kitchen pass. Everything has a place, nothing shouts unless it needs to, and the important ticket is obvious.

**It should not feel like:** a casino (flashing colour), a spreadsheet (undifferentiated grids) or a toy (bouncy motion, emoji as UI).

## Visual direction
- **Theme "Saffron":** pure white `#FFFFFF` canvas, warm grey neutrals (stone), one brand hue: saffron/terracotta `#C2410C`. The sidebar is a warm off-white panel (`#FAFAF9`) beside the white page.
- **Surfaces:** flat white cards with 14px corners, separated by 1px `#E7E5E4` hairlines and a soft warm shadow. No gradients except the login brand panel and the brand mark.
- **Type:** Plus Jakarta Sans for headings and big numbers (friendly, rounded), Inter for text and tables. Both are bundled with the app (no external font requests) and include ₹. Figures are tabular so amounts line up.
- **Icons:** a single 24px stroke set at 1.75px, rounded caps (`components/Icon.jsx`). Always paired with a text label in navigation.
- **Motion:**
  - Short and decelerating, 120–280ms. Screens fade in, dialogs and toasts rise 8px.
  - Nothing loops except the loading shimmer, and everything stops under reduced-motion settings.
- **Status colours:**
  - green = ready / success
  - saffron = cooking (heat)
  - yellow = new / warning
  - crimson (rose) = late / error / destructive. Yellow and crimson are chosen to stay clearly apart from the saffron brand colour.
  - blue = information
  - Each is always paired with a label or icon.

## Do / don't
- **Do:** big plain numbers for money, white space between groups, one saffron button per view; illustrated empty states (plate and cutlery).
- **Don't:**
  - coloured page backgrounds
  - more than one filled button in a row
  - emoji as icons in staff screens
  - pure black text (`#1C1917` warm near-black is the darkest)
