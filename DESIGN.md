---
version: "3.2"
name: "ForgeRouter"
description: "Dense operational console for routing and supervising a fleet of AI agents and LLM providers."
brand:
  signature: "AI MODEL ROUTING & ORCHESTRATION"
  slogan: "Conecte. Distribua. Otimize."
  assets:
    logoDark: "assets/logo-dark.png"
    logoLight: "assets/logo-light.png"
    logoSvg: "assets/logo.svg"
    symbol: "assets/symbol.png"
    symbolWhite: "assets/symbol-white.png"
    symbolBlack: "assets/symbol-black.png"
    loginDark: "assets/login-dark.svg"
    loginLight: "assets/login-light.svg"
    frontendDir: "frontend/src/assets/brand/"
colors:
  background: "#0b1020"
  surface: "#111827"
  raised: "#162033"
  border: "#334155"
  text: "#f8fafc"
  muted: "#94a3b8"
  primary: "#7c3aed"
  cyan: "#06b6d4"
  blue: "#2563eb"
  gold: "#fbbf24"
  data: "#2dd4bf"
  success: "#86efac"
  warning: "#fdba74"
  danger: "#ef4444"
  light:
    background: "#f8fafc"
    surface: "#ffffff"
    raised: "#f1f5f9"
    border: "#cbd5e1"
    text: "#0b1020"
    muted: "#475569"
    primary: "#1d4ed8"
typography:
  heading:
    fontFamily: "Space Grotesk, Inter, ui-sans-serif, system-ui, sans-serif"
  sans:
    fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
  mono:
    fontFamily: "JetBrains Mono, ui-monospace, SFMono-Regular, Menlo, monospace"
rounded:
  sm: "0.5rem"
  DEFAULT: "0.625rem"
  card: "1.125rem"
  panel: "1.375rem"
  pill: "9999px"
spacing:
  control-x: "0.75rem"
  card: "1.125rem"
  panel-row-x: "1.375rem"
components:
  button:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
  focus-ring:
    backgroundColor: "{colors.primary}"
  card:
    backgroundColor: "{colors.raised}"
  panel:
    backgroundColor: "{colors.surface}"
  agent-identity:
    textColor: "{colors.text}"
  select:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.text}"
  divider:
    backgroundColor: "{colors.border}"
  data-chip:
    textColor: "{colors.data}"
  status-success:
    textColor: "{colors.success}"
  status-warning:
    textColor: "{colors.warning}"
  status-danger:
    textColor: "{colors.danger}"
  secondary-text:
    textColor: "{colors.muted}"
---

# ForgeRouter Design System (v3.2)

## Overview

### Creative North Star

ForgeRouter resembles a focused mission-control console: deep slate-navy instrument surfaces (`#0b1020` / `#111827`), faceted brand accents from the hexagonal router emblem (cyan `#06b6d4`, blue `#2563eb`, violet `#7c3aed`, gold `#fbbf24`), and teal/cyan data traces. Density communicates operational capability without becoming a generic analytics template.

### Brand Identity (Marketing Kit v3.2)

- **Logomark:** Hexagonal faceted symbol with three diverging routing arrows (`assets/symbol.png`, bundled for the web UI in `frontend/src/assets/brand/symbol.png`).
- **Full lockups & UI lockup:** `assets/logo-dark.png` on dark backgrounds and `assets/logo-light.png` on light backgrounds; monochrome symbols `assets/symbol-white.png` and `assets/symbol-black.png` for watermarks and monochrome surfaces. In the web UI, `BrandLockup` pairs the symbol with the two-line wordmark (`Forge` + cyan→blue→violet gradient `Router`) and uppercase tagline (`AI MODEL ROUTING & ORCHESTRATION`).
- **Login backgrounds (v3.2):** Standalone pure-vector SVGs (`assets/login-dark.svg`, `assets/login-light.svg`, bundled in `frontend/src/assets/brand/login-dark.svg` and `login-light.svg`) depicting intelligent model routing on the left with a clean right-hand zone reserved for the auth card. Rendered with `background-size: cover; background-position: center;` on desktop and hidden on narrow viewports (`<= 1023px`) in favor of a solid `#0b1020` surface.
- **Favicons & App Icons:** Theme-aware favicons (`favicon.ico`, `favicon-dark.png`, `favicon-light.png`, `apple-touch-icon.png`) in `frontend/src/assets/brand/` wired in `frontend/index.html`.
- **Clear space:** Preserve proportions and a minimum clear margin of 1/4 of the symbol width around the mark.
- **Signature / Slogan:** `AI MODEL ROUTING & ORCHESTRATION` · `Conecte. Distribua. Otimize.`

### Product context and register

- **Audience and primary job:** Operators register agents, control their eligible LLMs and diagnose routing health.
- **Target market and locale:** Internal/global technical operation; the current maintained interface uses English product copy.
- **Usage scene:** Repeated desktop use with responsive access for narrow screens and high information density.
- **Register:** Product/admin.
- **Memorable signature:** Colored capability and routing chips behave like a live switchboard.
- **Restraint:** Forms, destructive actions and identity controls prioritize familiarity and clarity.
- **Anti-references:** No decorative AI gradients, oversized marketing typography or glassmorphism that obscures dense data.
- **Token ownership/runtime mapping:** `frontend/src/style.css` remains the canonical runtime token source (`:root` for dark default, `html.light` for light theme). This file mirrors accepted v3.0 values and intent; feature work must consume those variables rather than introduce a parallel token layer.

## Colors

Neutral surfaces use `background` (`#0b1020`), `surface` (`#111827`), and `raised` (`#162033`) with slate borders (`#334155`). Brand accents pair violet (`#7c3aed` / `#8b5cf6`) for interactive controls, cyan (`#06b6d4`) and blue (`#2563eb`) for brand lockup and routing accents, gold (`#fbbf24`) for admin/highlight cues, and teal (`#2dd4bf`) for routing/data traces. Success, warning and danger remain semantic. Light theme (`html.light`) remaps neutral and primary CTA CSS variables (`#f8fafc`, `#ffffff`, `#0b1020`, `#1d4ed8`) without changing semantic roles.

## Typography

Space Grotesk carries headings (`h1`, `h2`) and brand wordmarks; Inter/system sans carries interface copy; JetBrains Mono/system mono carries identifiers, keys and model names. Compact numeric data uses stable weight and avoids decorative casing.

## Layout

The sticky sidebar and naturally scrolling content area own page layout. Panels and card grids reflow below 900px. Images reserve explicit square geometry; table/list overflow stays inside its existing surface.

## Elevation & Depth

Hierarchy comes from tonal layers and one-pixel borders. Static cards use a restrained raised-to-surface gradient; menus may use a single functional shadow above content.

## Shapes

Controls use 8–10px radii, cards 18px, panels 22px and compact tags full pills. Circular agent images are the only identity-specific shape.

## Components

### Foundational visual states

Interactive controls define visible hover, focus, pressed, disabled and busy states. Images fall back to an initial while preserving geometry. Loading must not resize controls.

### Buttons and actions

One solid primary action leads each decision area. Secondary actions use raised neutral surfaces; destructive actions remain separated and receive danger treatment.

### Navigation and data display

Agent identity is always presented as profile image plus name when an agent is represented visually. Cost and capability chips use real buttons when they change model association, with pressed state conveyed by text decoration and tone as well as color.

### Forms and overlays

Fields use the existing dark input surface and violet focus border. Agent image selection offers both a visible picker and drag-and-drop, with client resizing and server validation. Authored agent selectors show the same image-plus-name identity in trigger and options.

### Iconography

Lucide outline icons use compact 12–18px sizing. Icon-only actions require accessible names; core actions retain text labels.

### Motion

Motion is limited to 100–200ms state feedback. Reduced-motion users receive immediate state changes without transforms.

### Content and data visualization

Copy is direct and operational. Numeric values remain scan-friendly; chart color never replaces the agent image and name in legends.

## Do's and Don'ts

- **Do:** Reuse shared identity, picker and selector components everywhere an agent appears.
- **Do:** Keep group toggles aligned with the same association persistence used by individual models.
- **Don't:** Render a generic bot icon or bare agent name as a substitute for known agent identity.
- **Don't:** Introduce raw color values when an existing semantic variable or established role applies.
