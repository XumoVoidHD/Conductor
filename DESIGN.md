---
name: Conductor interface
description: A dark, restrained workspace for strategy research and fleet operation.
colors:
  workspace: "hsl(222 25% 8%)"
  navigation: "hsl(222 26% 9%)"
  panel: "hsl(222 23% 11%)"
  elevated: "hsl(220 22% 15%)"
  border: "hsl(219 19% 23%)"
  text: "hsl(216 24% 93%)"
  secondary-text: "hsl(216 14% 65%)"
  action: "hsl(222 67% 76%)"
  positive: "hsl(159 49% 63%)"
  negative: "hsl(355 72% 73%)"
typography:
  body:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "14px"
    lineHeight: 1.625
  page-heading:
    fontFamily: "Geist, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "24px"
    fontWeight: 600
    lineHeight: 1.25
    letterSpacing: "-0.025em"
rounded:
  md: "6px"
  lg: "8px"
  xl: "12px"
spacing:
  base: "4px"
  panel: "20px"
  panel-sm: "24px"
components:
  button-primary:
    backgroundColor: "{colors.action}"
    textColor: "hsl(224 35% 13%)"
    rounded: "{rounded.md}"
    height: "40px"
    padding: "8px 16px"
  input:
    backgroundColor: "hsl(222 25% 8% / 0.6)"
    textColor: "{colors.text}"
    rounded: "{rounded.md}"
    height: "44px"
    padding: "8px 12px"
  panel:
    backgroundColor: "{colors.panel}"
    rounded: "{rounded.xl}"
---

# Design System: Conductor

## Overview

**Creative North Star: "One continuous trading workspace"**

Dark, restrained, and precise. Conductor is a workspace for sustained strategy research and fleet operation. It should make account state, execution mode, and the next action easy to read without decorative competition.

### Direction contract

- **Thesis:** One continuous trading workspace, with persistent navigation and consistent controls across research, deployment, and observation.
- **Own world:** Cool slate surfaces, a quiet blue selection color, and semantic mint, amber, and rose. Solid panels replace translucent glass and ambient glows.
- **First viewport:** A fixed desktop navigation rail, compact health header, page title and actions, followed by the task's real data. Mobile navigation becomes an accessible drawer.
- **Signature:** Account metrics share a continuous strip, with a clear progression from account summary to equity history to attribution. Numeric data aligns through tabular figures.
- **Interaction:** Immediate state feedback, visible keyboard focus, 150 ms color transitions, bounded overlays, and explicit trading modes. No decorative page entrances.
- **Scope:** Authentication, overview, deployments, builder, backtest setup/results, trading activity, presets, broker vault, account settings, empty states, dialogs, charts, and menus. Existing APIs and workflows are preserved.

## Colors

Canonical values live in `frontend/src/index.css`; Tailwind consumes them in `frontend/tailwind.config.js`.

| Role | Value |
| --- | --- |
| Workspace | `hsl(222 25% 8%)` |
| Navigation | `hsl(222 26% 9%)` |
| Panel | `hsl(222 23% 11%)` |
| Elevated surface | `hsl(220 22% 15%)` |
| Border | `hsl(219 19% 23%)` |
| Text | `hsl(216 24% 93%)` |
| Secondary text | `hsl(216 14% 65%)` |
| Action / selection | `hsl(222 67% 76%)` |
| Positive / running | `hsl(159 49% 63%)` |
| Error / negative | `hsl(355 72% 73%)` |

## Typography

Self-hosted Geist (SIL OFL 1.1, `frontend/public/fonts/`) with system UI fallbacks carries the application. System monospace is reserved for code, identifiers, and dense measurements. Body text is 14 px; compact controls and data are 12–13 px; page headings are 24–28 px. Use sentence case, clear weight hierarchy, and tabular numbers for financial data.

## Layout

Use a 4 px spacing rhythm. Panel headers use 20 px horizontal and 16 px vertical padding, expanding horizontally to 24 px at 640 px; panel bodies use 20 px, expanding to 24 px.

Desktop rail: 232 px at 1024 px and above. Smaller viewports use a modal navigation drawer. Grids reflow rather than shrinking labels. Wide data tables scroll inside their frame. Tabs wrap, dialogs fit the dynamic viewport, and account identifiers wrap or truncate where appropriate. Preserve Radix focus management, Escape dismissal, focus return, accessible labels, reduced motion, and distinct text labels for Paper and Live.

The sticky header is 64 px tall. Main content has a 1680 px maximum width and horizontal padding of 16 px, 28 px at 640 px, and 32 px at 1024 px. The metric strip uses one column, two at 640 px, and four at 1280 px.

## Elevation & Depth

Solid tonal surfaces and borders provide most depth. Dialogs use the overlay shadow: `0 20px 60px -12px rgb(0 0 0 / 0.5)`. The shared select menu uses Tailwind shadow-2xl; selected tabs retain shadow-sm. Compatibility classes named glass render solid surfaces.

## Shapes

Controls use 6 px corners; panels, metric strips, and dialogs use 12 px corners. The base radius is 8 px; Tailwind derives the other sizes. Status dots use fully rounded shapes.

## Components

- **Buttons:** Primary actions are filled blue, secondary actions neutral, outlines transparent, ghost actions muted, and destructive actions softly rose. Default buttons are 40 px high with 16 px horizontal padding; small is 32 px, large 44 px, and icon buttons 36 px square. Hover and active fills use 150 ms color transitions. Focus uses a 2 px accent ring with a 2 px canvas offset. Disabled buttons use 40% opacity.
- **Inputs:** Shared inputs are 44 px high, selects 40 px. Hover raises border contrast, focus adds an accent border and ring, invalid fields use rose borders, and disabled fields use 50% opacity.
- **Panels:** Flat solid containers with a divided header and padded body.
- **Navigation:** Muted 13 px labels, minimum 40 px link height, neutral hover fill, and blue current-page text over a 10% blue fill.
- **Badges:** Informational labels with subtle fills and borders. Running is mint, ready blue, pending Tailwind amber-200 text with amber-300 fills/borders, stopped neutral, and errors rose.
- **Tabs:** Wrapping groups with neutral active fills, visible keyboard focus, and disabled states.
- **Dialogs:** Bounded overlays with accessible titles and dismissal. Entry uses 150 ms ease-out with opacity and scale from 0.98 to 1. Reduced motion suppresses transitions and animations.

## Do's and Don'ts

### Do:

- **Do** use the canonical CSS properties and shared components.
- **Do** keep Paper, Live, and lifecycle states visible in text.
- **Do** align financial data with tabular figures.

### Don't:

- **Don't** add ambient glows, translucent glass panels, or decorative page entrances.
- **Don't** rely on color alone for status or shrink labels to force desktop layouts onto mobile screens.
