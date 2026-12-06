---
name: Chessway
colors:
  surface: '#131315'
  surface-dim: '#131315'
  surface-bright: '#39393b'
  surface-container-lowest: '#0e0e10'
  surface-container-low: '#1b1b1d'
  surface-container: '#201f21'
  surface-container-high: '#2a2a2c'
  surface-container-highest: '#353437'
  on-surface: '#e5e1e4'
  on-surface-variant: '#c5c7c9'
  inverse-surface: '#e5e1e4'
  inverse-on-surface: '#303032'
  outline: '#8f9194'
  outline-variant: '#44474a'
  surface-tint: '#c6c6c8'
  primary: '#ffffff'
  on-primary: '#2f3132'
  primary-container: '#e2e2e4'
  on-primary-container: '#636466'
  inverse-primary: '#5d5e60'
  secondary: '#c0c7d3'
  on-secondary: '#2a313b'
  secondary-container: '#404752'
  on-secondary-container: '#afb5c2'
  tertiary: '#ffffff'
  on-tertiary: '#002e6a'
  tertiary-container: '#d8e2ff'
  on-tertiary-container: '#0060ce'
  error: '#ffb4ab'
  on-error: '#690005'
  error-container: '#93000a'
  on-error-container: '#ffdad6'
  primary-fixed: '#e2e2e4'
  primary-fixed-dim: '#c6c6c8'
  on-primary-fixed: '#1a1c1d'
  on-primary-fixed-variant: '#454749'
  secondary-fixed: '#dce3f0'
  secondary-fixed-dim: '#c0c7d3'
  on-secondary-fixed: '#151c25'
  on-secondary-fixed-variant: '#404752'
  tertiary-fixed: '#d8e2ff'
  tertiary-fixed-dim: '#adc6ff'
  on-tertiary-fixed: '#001a42'
  on-tertiary-fixed-variant: '#004395'
  background: '#131315'
  on-background: '#e5e1e4'
  surface-variant: '#353437'
typography:
  display-lg:
    fontFamily: Inter
    fontSize: 36px
    fontWeight: '600'
    lineHeight: 44px
    letterSpacing: -0.02em
  display-lg-mobile:
    fontFamily: Inter
    fontSize: 28px
    fontWeight: '600'
    lineHeight: 36px
    letterSpacing: -0.02em
  headline-lg:
    fontFamily: Inter
    fontSize: 24px
    fontWeight: '600'
    lineHeight: 32px
    letterSpacing: -0.015em
  headline-md:
    fontFamily: Inter
    fontSize: 20px
    fontWeight: '600'
    lineHeight: 28px
    letterSpacing: -0.01em
  headline-sm:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '600'
    lineHeight: 24px
    letterSpacing: -0.005em
  body-lg:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '400'
    lineHeight: 24px
  body-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 22px
  body-sm:
    fontFamily: Inter
    fontSize: 13px
    fontWeight: '400'
    lineHeight: 20px
  label-md:
    fontFamily: Inter
    fontSize: 13px
    fontWeight: '500'
    lineHeight: 18px
  label-sm:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
  mono-notation:
    fontFamily: JetBrains Mono
    fontSize: 13px
    fontWeight: '500'
    lineHeight: 20px
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
spacing:
  gutter: 1.25rem
  margin: 1.5rem
  space-xs: 0.25rem
  space-sm: 0.5rem
  space-md: 1rem
  space-lg: 1.5rem
  space-xl: 2rem
---

## Brand & Style

This design system establishes a **Friendly Premium** aesthetic tailored for Chessway, a modern chess analytics and learning platform. Drawing from the focused clarity of Linear, the editorial simplicity of Notion, and the warmth of contemporary learning tools, the interface is visually calm, spacious without being wasteful, and effortless to scan during post-game review.

- **Target Audience:** Improving club players, competitive online players, and serious learners who want actionable insights without visual clutter orarcade-like distractions.
- **Emotional Response:** Focused, composed, encouraging, and analytically sharp. The UI should feel like a quiet, well-lit study room where data and board states take center stage.
- **Design Style:** **Minimalism** paired with **Corporate / Modern** precision. It relies on a strict monochromatic dark graphite foundation, generous internal padding, fewer and more meaningful containers, and restrained semantic color used exclusively to communicate chess outcomes and move quality.

## Colors

The color system is built on a strict monochromatic dark graphite foundation. Color is never used decoratively; instead, it creates quiet structural hierarchy and reserves chromatic saturation strictly for chess-specific meaning.

- **Backgrounds & Surfaces:**
  - Main Canvas: `#121214` (deep graphite)
  - Elevated Surface 1 (Cards, Panels): `#1A1A1E`
  - Elevated Surface 2 (Interactive states, nested containers, popovers): `#222227`
  - Subtle Borders & Dividers: `#2C2C32`
- **Text & Actions:**
  - Primary Text: `#F4F4F6` (crisp off-white)
  - Secondary Text: `#9CA3AF` (muted gray for supporting metadata)
  - Tertiary / Muted Text: `#6B7280` (timestamps, inactive states)
  - Primary Action: `#F4F4F6` background with `#121214` text for high-contrast, neutral emphasis.
- **Semantic Chess Colors (Restrained):**
  - **Win / Good Move:** `#22C55E` (Green)
  - **Loss / Mistake / Blunder:** `#EF4444` (Red)
  - **Inaccuracy / Warning:** `#F59E0B` (Amber)
  - **Informational / Analysis:** `#3B82F6` (Blue)
- **Strict Constraints:** No colorful gradients, no neon glows, and no excessive glassmorphism.

## Typography

**Inter** serves as the primary typeface across all UI, headings, and body copy, chosen for its neutral warmth and exceptional legibility at both display and dense analytical sizes. **JetBrains Mono** is used sparingly and exclusively for algebraic chess notation (e.g., `14. Nxd4`, `O-O-O`), evaluation scores (`+1.45`), and FEN/PGN strings.

- **Tabular Numerals:** Enable `font-variant-numeric: tabular-nums` on all rating numbers, accuracy percentages, move timers, and evaluation bars so columns of data align cleanly.
- **Hierarchy & Tone:** Favor larger, confident section headings (`headline-lg` and `headline-md`) paired with comfortable body text (`14px`–`16px`). Avoid overusing tiny uppercase tracking labels; use sentence case with medium weight (`500`) for labels to maintain a friendly, approachable tone.
- **Responsive Scaling:** `display-lg` (`36px`) scales down to `display-lg-mobile` (`28px`) on viewports below `768px`.

## Layout & Spacing

The layout uses a **12-column fluid grid** with a maximum content width of `1280px` centered on the canvas, ensuring analytical dashboards remain scannable on ultra-wide monitors without stretching line lengths.

- **Spacing Rhythm:** Built on a `4px` (`0.25rem`) base unit. Generous internal padding (`space-lg` / `24px` inside major cards) gives dense chess data room to breathe, while `space-md` (`16px`) and `space-sm` (`8px`) govern tighter relationships between move lists, badges, and controls.
- **Responsive Adaptation:**
  - **Desktop (`>= 1024px`):** 12-column grid with `20px` (`1.25rem`) gutters and `24px` (`1.5rem`) outer margins. Split-pane layouts (e.g., chessboard on the left, move tree and engine evaluation on the right) sit side-by-side.
  - **Tablet (`768px – 1023px`):** 8-column grid with `16px` gutters. Secondary analytics panels stack below the primary board view.
  - **Mobile (`< 768px`):** 4-column grid with `12px` gutters and `16px` outer margins. The board spans full width, with move notation and key metrics stacked vertically beneath.

## Elevation & Depth

Visual hierarchy is achieved through **tonal layers** and **low-contrast outlines** rather than drop shadows.

- **Tonal Stacking:** The `#121214` canvas sits at the base. Primary content containers rise to `#1A1A1E`, and nested interactive elements, hover states, or popovers step up to `#222227`.
- **Ghost Borders:** Surfaces are separated by `1px solid #2C2C32` borders. This crisp, low-contrast hairline defines boundaries cleanly in dark mode without introducing visual noise.
- **No Heavy Shadows:** Avoid ambient or colored drop shadows on standard cards. Reserve subtle dark shadows (`0 8px 24px rgba(0, 0, 0, 0.4)`) strictly for floating overlays such as context menus, tooltips, and modals.

## Shapes

The design system uses a **Rounded** shape language (`8px`–`12px` radius) that softens the technical precision of chess analytics, making the platform feel approachable and modern.

- **Standard Controls (`0.5rem` / `8px`):** Buttons, input fields, dropdowns, and move-list pills.
- **Containers & Cards (`0.75rem` – `1rem` / `12px` – `16px`):** Analytics cards, game summary panels, and modal dialogs.
- **Nested Elements:** Inner elements (such as a selected move chip inside a card) use a slightly tighter radius (`6px`–`8px`) to maintain concentric visual harmony.

## Components

All components adhere to the monochromatic graphite palette, `8px`–`12px` corner radii, and `1px solid #2C2C32` borders.

- **Buttons:**
  - *Primary:* `#F4F4F6` background, `#121214` text, `8px` radius, `500` weight. Hover shifts slightly to `#E4E4E7`.
  - *Secondary:* `#222227` background, `#F4F4F6` text, `1px solid #2C2C32` border. Hover brightens border to `#3F3F46`.
  - *Ghost:* Transparent background, `#9CA3AF` text, transitions to `#222227` background and `#F4F4F6` text on hover.
- **Cards & Containers:** `#1A1A1E` background, `1px solid #2C2C32` border, `12px` radius, `24px` (`space-lg`) internal padding. Use fewer, more meaningful containers—group related metrics together rather than wrapping every stat in its own box.
- **Chips & Semantic Badges:** Used sparingly for game outcomes and move classifications. Subtle tinted backgrounds (10–15% opacity of the semantic color) paired with crisp semantic text (`#22C55E` for Best/Win, `#F59E0B` for Inaccuracy, `#EF4444` for Blunder/Loss) and `6px`–`8px` radius.
- **Lists (Move History & Game Logs):** Clean rows with `8px`–`12px` vertical padding and subtle `#2C2C32` dividers or `#222227` hover states. Move notation uses `JetBrains Mono` with tabular alignment.
- **Input Fields:** `#121214` or `#1A1A1E` background, `1px solid #2C2C32` border, `8px` radius, `#F4F4F6` text, and `#6B7280` placeholder. Focus state highlights the border with `#9CA3AF` (avoiding bright neon focus rings).
- **Checkboxes & Radio Buttons:** `1px solid #2C2C32` border on `#121214` fill. Checked state uses `#F4F4F6` fill with a `#121214` checkmark/dot.
- **Chess-Specific Components:**
  - *Evaluation Bar:* Crisp vertical or horizontal bar using `#F4F4F6` for White advantage and `#222227` for Black advantage, with a `JetBrains Mono` numerical readout.
  - *Accuracy Ring / Stat Block:* Large `display-lg` tabular numerals paired with `label-md` descriptions, avoiding decorative gradients.