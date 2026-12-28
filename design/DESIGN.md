# Stedra design system

This is the visual and interaction source of truth for Stedra's shared UI. It describes
the current web and Electron application, its responsive mobile companion, and the
native iOS/Android launcher.

For implemented platform capabilities, see [the application guide](../docs/app.md). The live
token and component implementations are in `app/src/styles/` and `app/src/ui/`.

## Product surfaces

| Surface | Shipped behavior | Design guidance |
| --- | --- | --- |
| Electron desktop | The React application runs in an Electron window; its minimum width is 1024 px. | Keep the shared shell and components. At wide, tall window sizes, panes may scroll independently; short windows and overflowing content must keep their controls reachable. |
| Web app | The same React application runs in a browser and connects to one or more Stedra servers. | Preserve browser navigation, page scrolling, responsive layouts, and browser-compatible interactions. Do not assume Electron-only capabilities are available. |
| Mobile companion | The web app adapts below 768 px. It provides mobile status, work-item cards, a vertical timeline, sticky gate actions, a chat-first Intention Foundation Grill with question cards and a collapsed document disclosure, and an import-only New work item flow with selectable issue cards and a file-viewer-style description Sheet. | Treat it as a focused read-and-act companion, not a squeezed desktop layout. Keep the Grill transcript as the main scroll area, its composer reachable, and secondary documents available without competing with chat. For imports, keep selection and batch actions touch-sized, avoid horizontal page scrolling, and leave manual creation/editing unavailable. |
| Native mobile launcher | A Capacitor app for iOS and Android stores the hosted web-app URL and opens the existing responsive UI in Safari View Controller or a Chrome Custom Tab. Stedra UI and Dex sign-in remain in that hosted site. | Keep the local URL setup screen small and token-based. Preserve safe areas, touch reachability, and accessible labels. Use the platform's in-app system browser for the hosted UI and its sign-in; do not duplicate Stedra screens or imply offline/native workflow support. |

The mobile web breakpoint and current feature coverage come from `docs/app.md` and the
application's responsive implementation. Change this table when shipped behavior changes.

## Visual foundations

### Tokens

Use the CSS custom properties from `app/src/styles/tokens.css`, exposed through Tailwind v4
in `app/src/styles/globals.css`. Prefer token-backed classes or `var(--token)`; do not add
one-off colors, radii, shadows, or type values when an existing role applies.

| Role | Token(s) | Use |
| --- | --- | --- |
| Page and raised surfaces | `--paper`, `--paper-2`, `--card` | Page canvas, subtle hover/disabled surface, and cards or controls |
| Primary and secondary text | `--ink`, `--muted`, `--inverse` | Main content, metadata or disabled labels, and text on dark fills |
| Structural edges | `--line`, `--line-strong` | Hairline separation and decorative stronger edges (tables, menus, panels) |
| Control edge | `--control-edge` | Border of interactive controls (inputs, selects, checkboxes, radios, switches, secondary buttons); at least 3:1 against its surface (WCAG 1.4.11). Never use `--line-strong` for a control boundary |
| Semantic feedback | `--critical`, `--critical-surface`, `--critical-ink`; `--info-tint`, `--info-ink`; `--positive-tint`, `--positive-ink`; `--attention-tint`, `--attention-ink`; `--neutral-tint` | Errors/destructive actions, information, success, attention, and neutral status |
| Brand lockup | `--brand-mark`, `--brand-accent`, `--brand-inverse` | Stedra mark ink, warm-red accent, and white foreground; the app wordmark switches to inverse artwork in dark mode while retaining the red accent |
| Activity visualization | `--activity-green-soft`, `--activity-green`, `--activity-yellow`, `--activity-red` | The activity heatmap only; preserve its semantic progression |
| Terminal surfaces | `--canvas`, `--term-text`, `--term-tool`, `--term-result`, `--term-error`, `--term-system`, `--term-line` | Terminal and code surfaces; `--canvas` is not the page background |

The light token values are the default. The shared app also supports a dark palette through
`data-theme="dark"` on the document root. When there is no saved choice, the app follows the
operating-system preference; an explicit Light or Dark choice is stored locally. Keep both
palettes in the semantic token system and set the matching `color-scheme` for native controls.

Use the matching semantic foreground token on a tinted surface. Critical red is for errors
and destructive actions, not routine emphasis. Keep informational, positive, and attention
tints scoped to their status meaning. Add a token to the stylesheet and Tailwind theme before
using a new recurring visual value; do not silently substitute raw values.

The shared Stedra wordmark links to the project list and is the horizontal lockup: S mark and
outlined STEDRA letters (15 px high, vector, never retyped in a standard font), followed by a
decorative warm-red **Automate** tag (fully rounded pill). Use
`design/brand/name-logo.svg` (served as `app/public/name-logo.svg`) in light mode and
`design/brand/name-logo-dark.svg` (served as `app/public/name-logo-dark.svg`) in dark mode;
the dark variant changes only the dark ink to light and keeps the red accent. Keep the tag
decorative so the link's accessible name remains **Stedra**. Use the lockup in the top bar and
connection header.
The browser and desktop app icons use the mark-only crop of
`design/brand/stedra-logo-vectorized.svg` on a rounded cream tile; the in-app
lockup reuses that same tile.

### Typography

- Use `--font-archivo` for prose and headings, and `--font-jetbrains` for controls, labels,
  compact metadata, code, and tabular data.
- Use the named Tailwind type steps defined in `globals.css`: caption (10 px, only for uppercase section labels, badges, avatars and keycaps), xs (12 px), sm
  (14 px), base (16 px), heading (24 px), and display (36 px). Keep the established roles;
  do not introduce arbitrary sizes to solve a local spacing issue.
- Informational text (timestamps, hints, paths, counts, metadata) is `xs` or larger; `caption` is
  not for sentences or values people need to read.
- Use tabular numerals for costs, metrics, and counts where alignment aids comparison.

### Shape, borders, and motion

- Controls use `--control-radius` (4 px). Structural surfaces use the existing `rounded-sm`,
  `rounded-md`, or `rounded-lg` roles only where the component pattern calls for them.
- Create structure with `--line` and `--line-strong`. The system does not define elevation
  shadows; do not add shadows or decorative gradients as a substitute for hierarchy.
- The focus ring is a 2 px `--ink` outline with a paper halo, set globally on `:focus-visible`.
  Red is reserved for errors and destructive actions, so it is never the focus or active-nav color.
- Use `transition-tone` for color changes. Honor `prefers-reduced-motion`; motion used for
  dialogs or sheets must preserve their focus and dismissal behavior.

## Shared components and interaction

- Prefer the shared primitives in `app/src/ui/` (import from `@/ui`) over styling raw
  elements or using Radix primitives directly. Add a shared primitive when a pattern will be
  reused; keep feature-only structure in the feature.
- `RadioGroupItem` has a `segmented` variant for compact, button-like single-choice rows; use the
  default variant when options need a label and description. `MarkdownInlineContent` renders
  inline-only Markdown (no block elements) inside labels and descriptions. Neither loads images:
  they show the description, linked to the source, so content can't track its readers. `ErrorNote` is the
  shared `role="alert"` block for recoverable inline errors; do not restyle it per feature.
- Each local echo clears at most one matching server event, so repeated identical sends are
  kept in order. A pending echo counts as in-flight work for conversation status. The
  "New messages" badge ignores history present when a session loads and clears whenever the
  conversation returns to the latest message; it is announced by a live region outside the
  "Jump to latest" button.
- Use one `primary` action per action row. Rank other actions as `secondary`, `tertiary`, or
  `ghost`. Use `danger` only for destructive actions; disabled destructive actions use the
  normal disabled treatment, not a red fill.
- Buttons expose small, medium, and large sizes. Text buttons and inputs use 44 px or taller
  for their standard size. Preserve the shared `IconButton` variants: medium is 40 px on fine
  pointers and 44 px on coarse pointers; small is 32 px on fine pointers and 44 px on coarse
  pointers. Do not shrink touch targets below the implemented coarse-pointer size.
- Use `Field` with controls so labels, hints, required state, and errors are programmatically
  connected. Errors use the field error pattern and are announced; do not rely on color alone.
- Give icon-only buttons an accessible name. Keep every action available without hover and
  keyboard-operable with a visible `:focus-visible` indicator.
- Use shared `Dialog` and `Sheet` patterns for modal and drawer interactions. Dialogs require
  an accessible title and description and retain Radix focus trapping, Escape dismissal, and
  focus return.
- Explain permission-gated disabled actions with `Tip` where the user needs to know which
  role is required. Surface server failures through the existing notification patterns; do
  not make a failed action look successful.
- The workflow builder follows the work-item split-pane interaction: wide-screen Graph/YAML
  and YAML/inspector dividers support pointer and keyboard resizing, remember widths, and
  yield to a stacked layout on narrow screens. The right rail's disclosure hides and shows
  Step inspector, Inputs, and Hooks together using the same tall edge control as the work-item
  context rail, anchored at the top in either state. Its destructive menu action confirms deletion
  and never enables deletion of a built-in workflow.
- Preserve loading, empty, error, disabled, and success states. Follow existing feature
  patterns and server state names rather than inventing new status semantics.
- Run activity uses the same human-readable activity model as the Grill, with source-specific
  adapters. Keep operation labels, outcomes, paths, durations, and change counts concise; put
  useful result details in an expandable disclosure, and do not expose command text or search
  queries in activity summaries.
- Gate reviews make relevant reviewed documents and changed files clickable through the existing
  file viewer. Describe approval as continuing the run, naming a successor only when it is a
  direct, unconditional step; describe rejection only from its configured workflow effect. Show
  only explicit pending handoffs, include an approver only when supplied, and omit unconfigured
  outcomes rather than inferring them.
- Agent conversations and the Intention Foundation Grill follow
  [patterns/grill.md](patterns/grill.md): speaker alignment, per-turn activity groups, safe
  activity detail, typed question cards, local echoes with Retry, and the document guidance
  Sheet. Keep those rules there; do not copy them into other guides.
- Intention Foundation uses the existing primary-action palette (`--ink` and `--inverse`); do not
  introduce feature-specific colors.
- New work-item drafting reuses the conversation alignment and typed question cards without
  Foundation's document guidance or tool-activity rail. Keep the proposed title and specification
  visible for review and require explicit confirmation before enabling creation; invalidate
  confirmation on any further message or type change. Manual drafting remains unavailable in
  the mobile companion; only upstream imports are supported there.

## Navigation and lists

- Top bar, left to right: server and project switchers, the date range (only on screens it
  filters: Projects and a project's dashboard), **Needs you**, Documentation, Audit, **Manage**
  (Workflows, Project settings, Server settings) and New Feature / Bug. Under 1200 px Documentation,
  Audit and Manage fold into **More**. The active destination is underlined in ink.
- Every route sets `document.title` (`<page> · Stedra`) and, after navigation, moves focus
  to `main` so keyboard and screen-reader users land on the new content (`shell/routeTitle.ts`).
- Queues list what needs the person first (stable otherwise); an explicit sort overrides this.
  A row shows each fact once: priority has its own column, type sits beside the key. Rows keep one
  primary action plus a row menu; secondary affordances such as **Guide me** live in the menu.

## Platform adaptation rules

### Electron desktop

- Use the shared React shell and token system; do not fork desktop-only colors or component
  variants without a product need.
- Respect the 1024 px minimum window width and the shell's wide/tall versus short-window
  scrolling behavior. Keep split panes resizable and keyboard-operable where implemented.
- Desktop-only controls may use hover affordances, but their actions and state must also be
  discoverable with keyboard focus.

### Web

- Keep all app routes usable in the browser and allow normal page scrolling when a pane-based
  layout is too narrow or too short.
- Keep server, authentication, and browser-storage behavior consistent with `docs/app.md`;
  design guidance must not imply that web has Electron's secure storage or native window
  behavior.
- Reflow navigation and controls rather than clipping or requiring horizontal scrolling for
  ordinary page content.

### Responsive mobile companion (web)

- Use the existing under-768 px companion layout and its reduced information architecture.
- The New work item route opens directly to Import, hides Create, and uses selectable issue cards,
  a provider selector, stacked batch controls, and the shared description Sheet. Keep manual
  creation and editing unavailable.
- Keep the Intention Foundation Grill's shared composer available for starting sessions,
  messaging, stopping turns, and attachments; keep coverage mode read-only after session start.
- Prioritize status overview, work-item cards, timeline context, and gate decisions. Keep gate
  actions reachable in the sticky action bar without obscuring content.
- Omit the project wizard and workflow authoring. Do not present desktop row-only tours or
  controls in this layout.
- Use touch-sized controls and avoid hover-only meaning or actions.

### Native mobile launcher

- The Capacitor shell only configures and opens a hosted Stedra browser UI; all work-item,
  gate, and sign-in flows remain in that web app.
- Save only a validated hosted UI URL. Production URLs use HTTPS; loopback HTTP is for local
  development only.
- The hosted site opens in the platform's in-app system browser so its existing Dex web sign-in
  runs in a browser context. Browser chrome and dismissal are platform-owned.
- Style the local setup screen with the existing semantic tokens and accessible form patterns.
  Do not add native workflow controls, offline behavior, or provider-specific OAuth without a
  separate product decision.

## Applying and reviewing the system

For any UI task:

1. Read this guide and `docs/app.md` to identify the relevant client and shipped capabilities.
2. Check the existing token, component, and feature patterns before adding a new one.
3. Keep shared appearance consistent across clients; make responsive or native adaptations
   explicit and preserve their interaction semantics.
4. Verify keyboard focus, accessible names and field descriptions, disabled/loading/error
   states, touch reachability, and reduced-motion behavior for the changed surface.
5. Update this guide and `docs/app.md` when shipped platform behavior or a shared convention
   changes.
