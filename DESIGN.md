# Conductor interface

## Direction

Dark, restrained, and precise. Conductor is a workspace for sustained strategy research and fleet operation. It should make account state, execution mode, and the next action easy to read without decorative competition.

## Direction contract

- **Thesis:** One continuous trading workspace, with persistent navigation and consistent controls across research, deployment, and observation.
- **Own world:** Cool slate surfaces, a quiet blue selection color, and semantic mint, amber, and rose. Solid panels replace translucent glass and ambient glows.
- **First viewport:** A fixed desktop navigation rail, compact health header, page title and actions, followed by the task's real data. Mobile navigation becomes an accessible drawer.
- **Signature:** Account metrics share a continuous strip, with a clear progression from account summary to equity history to attribution. Numeric data aligns through tabular figures.
- **Interaction:** Immediate state feedback, visible keyboard focus, 150 ms color transitions, bounded overlays, and explicit trading modes. No decorative page entrances.
- **Scope:** Authentication, overview, deployments, builder, backtest setup/results, trading activity, presets, broker vault, account settings, empty states, dialogs, charts, and menus. Existing APIs and workflows are preserved.

## Tokens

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

## Type and rhythm

Geist with system UI fallbacks carries the application. System monospace is reserved for code, identifiers, and dense measurements. Body text is 14 px; compact controls and data are 12–13 px; page headings are 24–28 px. Use sentence case, clear weight hierarchy, and tabular numbers for financial data.

Use a 4 px spacing rhythm. Controls use 6 px corners; panels use 12 px corners. Primary buttons are filled blue, secondary actions are neutral, and destructive actions use a subdued rose treatment. Reserve elevation shadows for menus and dialogs.

## Responsive and accessibility

Desktop rail: 232 px at 1024 px and above. Smaller viewports use a modal navigation drawer. Grids reflow rather than shrinking labels. Wide data tables scroll inside their frame. Tabs wrap, dialogs fit the dynamic viewport, and account identifiers wrap or truncate where appropriate. Preserve Radix focus management, Escape dismissal, focus return, accessible labels, reduced motion, and distinct text labels for Paper and Live.
