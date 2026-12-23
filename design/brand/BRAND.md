# Stedra brand and messaging system

Brand identity for the product in this repository: the Stedra engine, its skills and
workflows, and the Stedra desktop/web app.

Colors here are the shipped product tokens from `app/src/styles/tokens.css`, not an
invented palette. Claims here are limited to capabilities documented in
[README.md](../../README.md), [docs/app.md](../../docs/app.md) and
[docs/workflow-reference.md](../../docs/workflow-reference.md).

---

## 1. Brand core and positioning

- **Name:** Stedra
- **Category:** spec-driven AI Software Factory for coding engines
- **Core promise:** Stedra turns a described feature into specified, planned, broken-down and
  implemented work on its own branch and worktree — inside committed project guidance, with
  every step, cost and changed file on the record.
- **What it actually is:** an engine (`sted build`) that chains agent skills with shell
  steps, review gates, question steps, loops, branches and hooks; plus an app for teams who
  drive it without the CLI.

**Brand pillars, each tied to a shipped capability**

| Pillar | What backs it in the product |
| --- | --- |
| Grounded in intention | The Intention Foundation Grill is one shared, resumable agent conversation per project that incrementally writes `.intention/` guidance; builds run inside that committed guidance. |
| Steady throughput | One worktree and branch per feature; runs on different features execute in parallel; one store serves many repos. |
| Verified outcomes | Review gates, question steps and plan review pause a run for a human; gate reviews link the reviewed documents and changed files. |
| Full traceability | Every message, tool call and result is recorded per step with hooks nested; cost, tokens and changed files roll up per step, run, feature, repo, day or user; optional OpenTelemetry export, one trace per run. |
| Engine-neutral | The same skills and workflows run on Claude Code or GitHub Copilot; the most specific `engine:` setting wins. |

**Explicitly not claimed:** no native mobile client, no visual workflow builder (Visual
Builder is disabled), and the test execution matrix on completed items is still a
placeholder with sample scores. Keep marketing copy off these.

---

## 2. Taglines and headlines

- **Primary tagline:** From intention to merged work.
- **Alternatives:**
  - Specified, planned, built — on the record.
  - An AI Software Factory with gates.
  - Every step accounted for.
- **Hero headline:** Describe the feature. Get specified, planned and implemented work.
- **Hero subheadline:** Stedra runs your coding engine through a workflow — specify, plan,
  break down, implement — on its own branch and worktree, pausing at the gates you set, with
  every tool call, cost and changed file recorded.

---

## 3. Messaging by audience

- **Engineering leaders.** You get agent delivery you can audit. Each work item carries its
  run history, per-step cost and token counts, the diff it produced, and who approved which
  gate. Roles and project membership control who can act, and the audit log exports to CSV.
- **Platform and tooling teams.** Workflows are YAML, versioned in the repo and validated by
  the server before publishing. `automated`, `quick`, `full-cycle` and `bugfix` ship built in;
  write your own with shell steps, loops, branches and hooks. One store registers many repos.
- **Developers.** Your project guidance leads. Define intention once in `.intention/`, then
  describe a feature in a sentence and review the plan before implementation. Work lands on
  its own branch in its own worktree, so parallel features never collide with yours.
- **Product teams.** Discuss an idea in a chat before it becomes a work item, attach files
  for context, confirm the proposal, then watch the queue tell you what needs you and how
  long it has waited.

---

## 4. Short-form copy

- **One-liner:** Stedra is a spec-driven AI Software Factory — it runs Claude Code or Copilot
  through gated workflows and records every step, cost and change.
- **Launch post:** Agent coding is fast until you have to account for it. Stedra treats
  delivery as a factory line: project intention committed to the repo, a workflow that
  specifies, plans, breaks down and implements, human gates where they matter, and a full
  record of every tool call, cost and changed file. One branch and worktree per feature, so
  features run in parallel without stepping on each other.
- **Cold intro:** We're building Stedra, a spec-driven AI Software Factory that runs coding
  agents through reviewable workflows and keeps the cost, change and audit trail teams need.

---

## 5. Voice

Calm, direct, technical. Name the mechanism rather than the magic: *review gate*, *worktree*,
*step*, *run*, *work item*, *Grill*. No hype, no "autonomous", no promise of hands-off
shipping — the product's own design puts a human at the gate.

Use the product's vocabulary consistently: **work item**, **run**, **step**, **gate**,
**Intention Foundation** (the conversation is the **Grill**), **engine**, **workflow**.

---

## 6. Color

Taken verbatim from `app/src/styles/tokens.css`. Use the tokens, not the hex values, in any
product surface.

### Core (light)

| Role | Token | Value |
| --- | --- | --- |
| Primary dark / primary text and fill | `--ink` | `#0e0e14` |
| Page surface | `--paper` | `#f7f6f1` |
| Surface hover | `--paper-2` | `#efede6` |
| Cards, panels, inputs | `--card` | `#ffffff` |
| Secondary text | `--muted` | `#0e0e149e` |
| Text on dark fills | `--inverse` | `#ffffff` |
| Hairline | `--line` | `rgba(14, 14, 20, 0.12)` |
| Control edge | `--control-edge` | `rgba(14, 14, 20, 0.55)` |
| Dark canvas (terminals, code only) | `--canvas` | `#06111f` |

### Brand

| Role | Token | Value |
| --- | --- | --- |
| Logo / stable mark | `--brand-mark` | `#0e0e14` |
| Brand accent (warm red) | `--brand-accent` | `#c13a17` |
| Foreground on brand colors | `--brand-inverse` | `#ffffff` |

These three do **not** invert in dark mode.

### Status

| Role | Token | Value |
| --- | --- | --- |
| Critical fill | `--critical` | `#c63224` |
| Critical surface / ink | `--critical-surface` / `--critical-ink` | `#f7e7e3` / `#a3291c` |
| Info tint / ink | `--info-tint` / `--info-ink` | `#4b7bbf24` / `#2b5288` |
| Positive tint / ink | `--positive-tint` / `--positive-ink` | `#2e8b5724` / `#1d6340` |
| Attention tint / ink | `--attention-tint` / `--attention-ink` | `#d4920a29` / `#7a4d00` |
| Neutral tint | `--neutral-tint` | `#0e0e140f` |

### Dark palette

`--paper` `#101820`, `--paper-2` `#1b2631`, `--card` `#17212b`, `--ink` `#e7edf3`,
`--critical` `#ef6c60`. Full set under `:root[data-theme='dark']`.

### Usage rules

1. **Ink carries the brand; accent punctuates it.** Warm red `#c13a17` is for the mark and
   the wordmark badge. Aim for roughly 80/20 ink to accent in any composition.
2. **Never let brand red stand in for status red.** `--critical` `#c63224` means errors and
   destructive actions. Brand red is close in hue, so never place them adjacent, and never
   use brand red as a focus ring, active-nav or emphasis color — red is reserved.
3. **No gradients, no elevation shadows.** The system builds hierarchy from `--line` and
   `--line-strong`; brand material should match.
4. **`--canvas` is for terminal and code surfaces only.** It is not a marketing background
   and not the page background. For dark brand material, use `--paper` dark (`#101820`).
5. **Status tints keep their meaning.** Don't recolor positive green or attention amber for
   decoration.

### Type

`--font-archivo` (Archivo) for prose, headings and the wordmark. `--font-jetbrains`
(JetBrains Mono) for labels, metadata, code, CLI snippets and tabular figures — use it for
any `sted` command shown in brand material.

---

## 7. Logo

<p>
  <img src="stedra-logo.svg" alt="Stedra logo: hexagonal node-chain S above the STEDRA wordmark" width="320">
</p>

### Files

| File | Role |
| --- | --- |
| `stedra-logo.svg` | The master logo. Vertical lockup: mark above an outlined STEDRA wordmark. |
| `stedra-logo.af` | Affinity source. Treat as the editable original; regenerate the SVG from it. |
| `stedra-logo.ai` | Illustrator export, for handoff to parties who need it. |

### Construction

A pointy-top hexagon frame split into arms. Two opposite arms are solid deep red; the two
facing them are the same dark tone dropped to 13% opacity, so the frame reads as complete
while only half of it carries weight. Inside, two runs interlock into an `S`. A chain of four
hexagonal nodes threads down the diagonal, joined by short connectors, carrying the pipeline
idea through the counter of the letter. The wordmark sits below in outlined geometric capitals
with clipped terminals.

The whole thing is 14 filled paths on a 1024×1024 artboard. No strokes, no masks, no live
text — so it scales to any size without stroke-weight or font surprises, which is what the
earlier drafts in this directory could not do.

### Colors as drawn

The logo is **not** currently on the product tokens. It uses the pre-token palette:

| Element | As drawn | Nearest token | Token value |
| --- | --- | --- | --- |
| `S` runs, nodes, wordmark | `#0f172a` | `--ink` / `--brand-mark` | `#0e0e14` |
| Solid hexagon arms | `#9a2419` | `--brand-accent` | `#c13a17` |
| Ghost hexagon arms | `#0f172a` at 13% | `--line-strong` is 22% | `rgba(14, 14, 20, 0.22)` |

`#0f172a` is the same blue-leaning slate as the legacy `docs/assets/logo.svg`, not the
near-black `--ink`; `#9a2419` is about one step darker than `--brand-accent`. Decide
deliberately which way this goes — either move the logo onto the tokens, or treat these two
values as brand constants and add them to `tokens.css` alongside `--brand-mark` and
`--brand-accent`. What should not happen is two near-identical darks and two near-identical
reds circulating with no rule about which is which.

### Rules

- Clear space on all sides: the height of one node hexagon.
- Minimum size: 120 px wide for the full lockup. Below that, crop to the mark alone.
- Do not rotate, stretch, add a gradient, outline it, or place it inside a container shape
  other than the app tile.
- Do not recolor it per surface. There is no inverse variant yet; on a dark surface the
  wordmark and `S` go invisible, so one is still needed before any dark-surface use.

### Production notes

- The root carries `width="100%" height="100%"`, so the file has no intrinsic size and will
  fill whatever box it lands in. Set explicit dimensions wherever it is embedded, as the
  preview above does.
- There is no mark-only or horizontal variant. Both are worth cutting from the same geometry
  before this gets used in a top bar or a favicon.
- Keep `stedra-logo.af` as the source of truth and re-export rather than hand-editing the SVG.

**Relationship to the shipped assets.** The product is now named Stedra throughout the app,
docs and engine messages. The browser, desktop and README icons (`app/public/icon.svg`,
`app/build/icon.*`, `docs/assets/logo.svg`) are the mark-only tile, and the in-app wordmark
is the horizontal lockup `name-logo.svg` in light mode and `name-logo-dark.svg` in dark mode;
the inverse variant lightens only the dark ink and preserves the red accent. Use the appropriate
variant instead of applying a CSS filter or placing the wordmark on a background tile. Its
accessible name is "Stedra". The `sted` CLI command and Python package keep their names.
