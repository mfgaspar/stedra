# Desktop and web app

Stedra is the app for teams who drive Stedra without the CLI. It talks to one or more
Stedra servers (`sted serve`, see [HTTP API](api.md)) and shows what needs attention and
everything that was done: the work item queue, live runs, gates to approve, and the audit trail.

One React codebase in `app/` builds as a **web app** (static files) and runs inside an
**Electron desktop app**.

## How the app connects

Both clients connect to one or more Stedra servers. The server owns the registered repositories
and runs workflows with the coding agent; the app is where you follow progress and review work.

```mermaid
flowchart LR
  Browser["Web app (browser)"] --> Server["Stedra server"]
  Desktop["Electron desktop"] --> Server
  Server --> Repositories["Registered repositories"]
  Server --> Workflow["Workflow engine"]
  Workflow --> Agent["Coding agent"]
```

## From work item to review

Use the app to follow work from its source to the evidence and decisions made along the way.

```mermaid
flowchart LR
  Connect["Connect to a server"] --> Project["Choose a project"]
  Project --> Work["Create or import work"]
  Work --> Run["Run a workflow"]
  Run --> Gate{"Configured gate?"}
  Gate -->|Yes| Decision["Review and decide"]
  Gate -->|No| Result["Inspect changes and traceability"]
  Decision --> Result
```

## Start here

- [Connect to a server](#servers-and-sign-in) and [run the app](#run-it).
- [Find work in a project](#projects-and-dashboard), then [create a work item](#new-work-item) or [import backlog issues](#backlog-import).
- [Follow a run](#run-details), [review a gate](#gate-review), and [configure a workflow](#workflows).

## Projects and dashboard

Projects lives at `/`. A full-width overview summarizes projects, action needed, running and
completed work, and test failures for the selected date range. Beside it, a Features/Bugs
activity heatmap shows bucket counts: daily squares through 14 days, weekly totals through 84
days, then up to seven longer-range periods. The heatmap does not show Git commits.

Each project card has its own **For you** list, expanded by default into compact rows showing
the item, what to do, how long it has waited, **Show me**, and the action. The card then shows
how many items have not started or are waiting on others; spend remains on each card. Its **+**
button opens that project's New work item screen.

A project's dashboard is at `/p/:repo`. Independent status toggles let **All** select active
statuses; **Completed** and **Archived** are off initially. The queue puts items that need you
first by default, has a sortable Priority column, and offers per-status actions (**Start**,
**Pause**, **Review Plan**, **Answer**, **Retry**, **Resume**, **Relaunch**, and **View**).
Blocked items can be **Mark Completed** in More actions with a reason; this preserves
verification evidence. When the Completed filter is enabled, completed Feature rows show
available review scores from their latest successfully completed run inline below the title,
with info buttons for metric descriptions. These are review estimates, distinct from the sample
verification test matrix. Bugs and items without captured review scores show no review-score
group. Pending or Stopped items can be archived or unarchived. Eligible rows also have
**Guide me** tours in their menus.

The dashboard has an **Action needed** filter with a count, search, date range, and project
spend. Its spend summary starts collapsed and expands to show Intention & Foundation, work
items, and other project activity. Each row's Diff sums change activity across the item's runs
and steps.

## Intention and Foundation

New project starts at `/new-project`: register a repository, then start Intention & Foundation
at `/p/:repo/foundation`. From there, continue to backlog sync after setting up complete
project-owned connections, the project default coding agent, Feature/Bug workflows, and any
per-item import overrides.

## Screens at a glance

| Screen | Route | What it does |
|---|---|---|
| Connect | `/connect` | the server list: add a server by URL, sign in, pick the active one |
| Projects | `/` | the server's projects; a full-width overview above the project cards summarizes projects, action needed, running and completed work, and test failures for the selected date range, alongside a horizontal Features/Bugs activity heatmap with bucket counts (daily squares through 14 days, weekly totals through 84 days, then up to 7 longer-range periods; it does not show Git commits); each project card has its own **For you**, expanded by default to compact rows (the item, what to do, how long it has waited, Show me and the action), then how many are not started yet or waiting on others; spend remains on each project card; a **+** button opens that project's New work item screen |
| New project | `/new-project`, then `/p/:repo/foundation` | register a repo and start Intention & Foundation; continue to backlog sync from complete project-owned connections, project default coding-agent and Feature/Bug workflow settings, and per-item import overrides |
| Dashboard | `/p/:repo` | Independent status toggles (All selects active statuses; Completed and Archived are off initially), the queue (items that need you first by default; a sortable Priority column and per-status actions (Start, Pause, Review Plan, Answer, Retry, Resume, Relaunch, View), **Mark Completed** in More actions for blocked items (requires a reason and preserves verification evidence), Archive/Unarchive for Pending or Stopped items, and per-row Guide me tours in the row menu where available), an Action needed filter with a count, search, date range and project spend; the spend summary starts collapsed and expands to show Intention & Foundation, work items, and other project activity; each row's Diff sums change activity across the item's runs and steps |
| Intention & Foundation | `/p/:repo/foundation` | start or continue a shared Grill conversation with the server's coding agent; choose document guidance and Optional/Mandatory question coverage before starting, discuss the project, inspect Workspace documents in the side panel, and review guidance in the sliding sheet |
| New work item | `/p/:repo/new` | discuss a feature or bug idea in a temporary chat with type-specific opening guidance; its workflow selector offers only workflows declared for that type, with the project setting as the default, and switching Feature/Bug confirms only when it would discard chat activity, selected attachments, or a custom workflow choice; attach files or folders for context and review and confirm the proposed work item. Drafting engine and model fallback reasons appear beside the assistant reply. Both work-item chats follow new replies when at the latest message and show Jump to latest/New messages feedback when scrolled up; choice questions identify a recommended option when supported by context. Backlog imports assess each selected issue independently, importing Ready issues immediately and offering Needs discussion issues in a sequential temporary clarification queue; fallback notices appear with review results; mobile can import Ready issues but defers clarification to desktop |
| Work item | `/p/:repo/items/:key` | ordered run history for retries (latest selected by default; each run shows its verification result when available, otherwise execution status, and has its own workflow, pipeline, events, changes and traceability), stepper, streaming step log, gate review and actions for the latest run; selecting the paused step waiting at a gate brings its review into view; Total diff matches the dashboard's cumulative run/step change activity. On wide desktop, the Pipeline and context rail are resizable around the flexible center; the context rail can be widened to 720 px and hidden or shown using the divider control, retaining its width. The rail shows current-branch assessment, the placeholder test execution matrix for completed items with sample scores, a results drawer opened from each test-group row, Activity with expandable audit context, and item-wide Changed files at the bottom (the current net branch/worktree files, clickable for read-only preview); the center shows selected-step files and execution details at the bottom. Step cards show workflow names, descriptions and status; details show selected-run totals by default or selected-step executions. Each execution row uses its recorded engine, reported model, duration, cost and token metrics; an unreported model is shown as unavailable, not substituted from workflow or config. Configured engine/model values remain available for steps that have not executed. Known USD-per-million rates are shown where available (unknown rates are unavailable and distinct from reported cost). Narrower layouts reflow without resize handles and keep the context control at the rail's top right; the separate mobile companion keeps its single-column reflow |
| Workflows | `/workflows` | server-wide workflows (Manage → Workflows): Admins edit YAML in Split or YAML Editor, preview server-validated changes in a read-only graph (including webhook POST steps) and publish installed workflows or named copies of built-ins; Visual Builder is disabled. The three-dots menu beside Save deletes server-installed workflows after confirmation, but never built-ins or workflows used as a project Feature/Bug default (or the server default). On wide screens, the Graph/YAML and YAML/inspector dividers are resizable by pointer or keyboard, widths are remembered, and the Step inspector/Inputs/Hooks rail can be hidden and shown; narrower screens stack the panels. A project picks which workflow its features and bugs run in its settings. See the [YAML specification](workflow-reference.md#yaml-specification-at-a-glance) |
| Audit | `/audit` | who did what: filters, paging, CSV export; every project is in the filter. Admins see all entries; others see their own and all entries in projects where they're Superuser, plus only Stedra execution-fallback entries linked to runs they can read (the run-access exception doesn't expose other repo-wide rows); fallback details show requested/effective values and the reason |
| Settings | `/settings`, `/p/:repo/settings` | server capacity; project members and roles; project settings (test command, tools, engine, feature and bug workflows); and project-owned backlog integrations (Jira, Azure DevOps, GitHub, and webhook connections), managed independently per connection |
| Documentation | `/documentation` | the in-app handbook: a first-work-item quickstart and detailed guides for connection, projects, Foundation, work items, runs, review, settings, and troubleshooting; topics use `?section=` links and a compact selector on mobile |

The Intention & Foundation screen is one shared, resumable SDK conversation per project, not a
workflow run. In the **Document guidance** section, choose **Lean**, **Minimum**, **Shipped
defaults**, or **All**, and choose **Optional** or **Mandatory** question coverage before
starting. The section summary shows the selected coverage mode. Optional
is the default and treats included documents as priorities; Mandatory requires the documents
currently included by the preset or Custom selection, while not-included documents remain optional.
The selection is session-scoped; Apply selection stages it before session creation or saves it for
future turns in an active session. Selecting a named preset clears the custom override. The
coverage choice is fixed for that session and displayed read-only afterward. The internal coverage
map is not a user-visible checklist. See
[Intention & Foundation](intention.md) for the exact document paths in each preset and how the
coverage choice works. Use **Review documents** to open Guidance in the right-side sliding sheet.
The Workspace document list stays in the side panel. Guidance shows Included first and Not
included below in one scroll area. Named presets are read-only; Custom exposes path checkboxes
and a pinned Apply selection action. Each catalog path has a short purpose description. Selecting
a path switches the same sheet to its document preview; **Back to Guidance** returns to the list.

The agent updates relevant `.intention/` documents as the conversation progresses. The
conversation and document list appear side by side on desktop and web; selecting a document
opens its read-only content in a right-side slide-over. Markdown view hides template
front matter, while Raw content shows the complete file. Conversation messages scroll
independently of the composer. When the transcript is scrolled away from the latest content, a
bottom-centered **Jump to latest** button returns it to the bottom. New agent messages received
while scrolled away add a **New messages** badge to the button; it clears when the user returns to
the latest content. The compact badge uses the theme-aware attention colors for contrast with the
primary button. Agent questions can appear as typed
cards for confirmation, single- or multi-select, numbers, dates, ratings, rankings, and open
text/code; single-select choices use radio controls and multi-select choices use checkboxes.
Selection cards include optional notes and an explicit per-card **Send answer** action; open
text/code cards include an inline textarea and their own **Send answer** action. Answers are sent
independently rather than waiting for other question cards. Structured choices can visibly identify the agent's
recommendation and rationale. After an answer is submitted, that question card is disabled so it
cannot be answered a second time. Markdown in card questions and explanations is rendered, with
inline formatting supported in choice labels. One-tap answers send immediately where appropriate;
selection and free-text cards use their own Send answer actions. For compatibility, a trailing plain-text question
is surfaced as a card; a clear “A, or B?” choice becomes clickable, while genuinely open
questions remain open-text. The plain-text fallback does not invent a recommendation. The
Message the Grill composer remains available for every question as an independent free-text path.
The Conversation heading shows a
status tag in an active session: **Working** while a turn is queued or running, **Waiting for user**
when the latest agent reply contains a question, and **Done** after the latest turn completes with
an agent reply that has no pending question. Working uses a pulsing dot that is disabled for
reduced-motion preferences. The tag is hidden before a turn completes and for failed, stopped, or
reconciliation states.
Composer messages and card answers appear in the conversation immediately while their send
request is pending. The server event replaces the local echo by turn ID, or by matching newer
message text and attachments if that event arrives before the POST response; older identical
messages remain untouched. A failed send stays visible with a Retry action that reuses the same
request key and payload. Uploads must succeed before a message appears, and an upload failure
keeps the composer draft. These pending local messages are temporary UI state and do not survive
navigation or reload.
Tool activity is grouped by
turn: the newest activity group opens automatically and collapses the previously open group. When
the agent replies, its activity group collapses; later activity opens the newest group again. Groups
show safe operation counts, relative paths, statuses, and durations where available; earlier turns
are collapsed to concise summaries. Running entries
update in place and completed details remain available. A generic elapsed Working timer is shown
during active turns. Finished steps show what they returned: a command's exit code and last lines
of output (up to 6 lines, 500 characters), a search's hit count (without its search text), a fetched URL, a
file edit's added and removed line counts with a short preview, and the error text of a failed
step. Activity descriptions, summaries, and errors use inline Markdown; labels, paths, counts, and
durations remain plain, while command and file details remain preformatted. Command text itself is
never shown.
Native progress events add one current status per turn to that activity group; each newer progress
event replaces the previous status, and progress after an assistant reply reopens the group. Claude,
Copilot, Cursor and Codex report a thinking status with the provider's reasoning summary (plain text, capped at 600
characters, shown in a disclosure under the status); Copilot also reports bounded intent and named
skill events, so the detail varies by provider. The agent's plan (Claude's to-do list) is shown as a
checklist at the top of the group, updated in place. Delegated subagent work is counted as
"Delegated N tasks", with its own tool calls indented beneath. Background tasks and subagents
also appear as a task list (running, done, failed, stopped). Bash and subagent steps show the
agent's short human description (up to 120 characters). Notices report the model answering and MCP
server status (once per change); permission denials, turn or cost limits, API errors and warnings
stay visible even when the activity group is collapsed. At the end of a turn that wrote documents, a
"Files changed" list names each created or edited file; selecting one opens it in the document
panel. Skill content and command text are not displayed.
## Run details

A work item is at `/p/:repo/items/:key`. Its ordered run history selects the latest run by
default; each run shows its verification result when available, otherwise its execution status,
and each retry has its own workflow, pipeline, events, changes, and traceability. The page shows
a stepper, streaming step log, and review controls for the latest run. Selecting a paused step
at a gate brings its review into view. Total diff matches the dashboard's cumulative
run-and-step change activity.

On wide desktop screens, the Pipeline and context rail can be resized around the flexible
center. The context rail can be widened to 720 px, hidden or shown with the divider control,
and retains its width. It shows current-branch assessment, the placeholder test execution
matrix for completed items with sample scores, Activity with expandable audit context, and
item-wide Changed files at the bottom. Each test-group row opens its own selected-run results
list, built from captured test, security, and lint command output. Groups are inferred from step
names, commands, and test paths; unlabeled test commands appear under Unit tests. Individual
test names and outcomes appear when the runner reports them. If a command emits only an
aggregate summary, the app says individual names were not recorded and lets the person inspect
the captured output. The matrix counts are sample data, not actual test results, and are not
connected to these lists; the results drawer is also available in the mobile work-item view.
When the selected run captured valid scores from its
`review.md`, the assessment panel also shows Code quality, Overall risk, Blast radius, and
Production disruption as directional score bars with descriptions on hover or keyboard focus.
Quality runs red-to-green (higher is better); the three risk scores run green-to-red (higher is
worse). Older runs without captured scores show no score group. These run-specific estimates
do not change the current-branch Git assessment or its explicit unknown deployment-impact
reasons. Changed files represent the current net branch/worktree state and open a read-only
preview. The center shows selected-step files and execution details.
Step cards show workflow names, descriptions, and status; details show selected-run totals by
default or selected-step executions, including model, agent, duration, reported cost, token
counts, and known USD-per-million rates. Unknown rates are unavailable and distinct from
reported cost. Narrower layouts reflow without resize handles and keep the context control at
the rail's top right.

Work-item file previews offer rendered Markdown and Raw content tabs. Markdown files open in
the rendered view; other files open in Raw content.

### Step activity

The work item's step log (live and in run history) uses the shared human-readable activity
presentation for run engine events. It shows operation outcomes and durations, relevant paths,
file-change counts, search hit counts without search text, and concise command result summaries
without command text. Expand **Result details** for bounded command output (up to six trailing
non-empty lines and 500 characters); failed entries remain visible. Normalized activity
descriptions, summaries, and errors use inline Markdown; labels, paths, counts, and durations
remain plain, while command and file details retain their existing formats. Agent messages and
reasoning render full Markdown, including block content such as tables and lists; links are
text-only and raw HTML stays inert. Other operational lines remain plain. The log also shows
engine-reported reasoning text, the agent's plan, notices (model, MCP, permission denials, limits),
and background tasks (started once, then finished or failed). Reasoning text appears only when the
engine reports it; Claude Code run through the `cli` transport does not report it, the `sdk`
transport does. Run-level engine/model fallback notices appear in a separate **Run notices** area,
outside the selected step log, on desktop and the responsive mobile companion. While a mobile run is
active, this notice area refreshes on the five-second query cadence without opening an event stream.
The traceability JSON is unchanged.
While an agent is writing a reply, the text appears in a provisional "Agent message (writing)" card
in pieces of roughly 120 characters; the finished message replaces it. The run transcript
(`transcript.jsonl`) keeps every raw event, including each text delta, as complete JSON.
## Mobile companion

On mobile, the conversation is
the primary scroll area, the composer stays reachable, and Foundation documents are behind a
collapsed disclosure with a bounded scroll area when opened. Send or Stop sits on the same row
as Add files and Add folder.
A new session can be started when no turn is queued or running; it archives the previous idle
session. Each session runs on an
isolated `intention-foundation/grill-…` branch and does not merge or publish documents
automatically. Message alignment, activity grouping and what activity may show are defined once in
[Grill patterns](../design/patterns/grill.md).
Uploaded files are read-only context for the agent. A new session starts from the default branch
and carries forward the latest prior Grill worktree's `.intention/` documents only; unrelated
workspace changes remain in the previous session.

The mobile companion can read Foundation documents and author Grill sessions: users can start a
session with Optional or Mandatory coverage, customize document guidance, send messages, stop
active turns, and add attachments. It can also import upstream work items on existing projects.
Only feature and bug work items start workflows; the Grill is a separate SDK session.

## New work item

At `/p/:repo/new`, the Create tab on desktop and wider web lets you choose Feature or Bug and
describe the idea in a temporary chat. A dedicated work-item skill asks a few focused questions, considers
bounded read-only context from the committed project Foundation, matching work-item titles,
and relevant committed source files, then proposes a title and specification. No draft is
saved for resumption or written to the project. Review the proposal and select **Confirm title
and specification** before **Add only** or **Add and start** becomes available; a new message or
changing the type requires confirmation again. Add only creates a pending item outside the queue;
Add and start attempts a run, reporting a start error on the new item's page if one occurs.
The workflow selector offers only workflows whose `scope` includes the selected type; project
Feature/Bug settings likewise offer only compatible workflows. A
previously saved default that becomes incompatible resets to that type's built-in default.
Coding agent (auto, Claude Code, GitHub Copilot, Cursor, OpenAI Codex or Google Antigravity),
priority, and applicable pipeline switches remain available. `auto` selects a ready engine on
the server in the order Claude, Copilot, Cursor, Codex, Antigravity; unavailable engine or
model selections fall back with a visible notice, and `model: auto` lets the selected engine
choose its model by passing no model argument. For work-item runs, the explicit item engine
overrides the project default; an item set to `auto` uses the project default. Workflow and
step engine settings override both item and project values, which take precedence over the
global `defaults.engine` setting. Execution details on the Work item screen use the engine,
reported model and metrics stored for each execution; an execution with no reported model
shows **Unavailable** rather than its configured model. Drafting in the
chat needs Claude Code or Copilot as the server's default engine; with another default the
chat reports that and Edit mode remains available. Edit mode
still uses the title and specification form. Use **Add files** or **Add folder** to provide
supported documents as additional read-only context. Selected files remain available for
follow-up turns until removed or you leave the page; the server stages them only for the current
turn and deletes them afterward. The limits are 10 files, 10 MiB per file, and 25 MiB total.
Both work-item chats follow new replies when already at the latest message and show **Jump to
latest** or **New messages** feedback when scrolled up. Choice questions identify a recommended
option when the available context supports one.

## Backlog import

On the Import tab at `/p/:repo/new`, select issues and choose **Review selected**;
opening or searching the backlog does not start assessment. Each issue is checked independently
(up to three at a time); Ready issues are imported immediately, while failed checks remain
unimported with a retry. Successfully imported issues remain marked **Imported** for that project
and upstream provider when you return to the tab. A feature must state its intended outcome
and observable, testable acceptance criteria; if either is missing or materially ambiguous, it
needs discussion rather than an invented assumption. **Continue clarification** opens a
temporary, issue-by-issue chat
in upstream order with the original key and full specification as context. The chat asks about one
missing decision at a time and offers a recommended choice when the available context supports one.
Confirm the proposed title and specification before importing that issue; skipping leaves it
unimported, and a failed import keeps the proposal available to retry. Mobile shows per-issue
assessment and import status;
Needs discussion issues explicitly say **Continue on desktop** and do not expose chat or
confirmation controls. Workflow remains configurable per issue and defaults to the project's saved
workflow for that work-item type. Coding agent and start mode are batch choices; Coding agent
defaults to the project's saved default and applies to every selected issue in the batch.

## Navigation and desktop behavior

On short desktop windows, long setup, Foundation, settings, and work-item edit screens
scroll within the app so their lower controls remain reachable. On narrower windows,
pages scroll normally; wide desktop panes scroll only when their content overflows.

The top bar on every screen has the server and project switchers, **Needs your attention**, Documentation,
Audit, a **Manage** menu (Workflows, Project settings, Server settings; Documentation, Audit and Manage fold into
**More** under 1200 px), **New Feature / Bug** and the person menu. The date range appears only on
the Projects overview and a project's dashboard, the screens it filters. Every route sets the page
title and moves focus to the main region after navigation. The date range offers Last 7 days (the
default), Last 30 days, custom dates, and All time; All time includes all recorded spend through
now and extends the Projects activity heatmap back to the oldest work item. **Needs your attention** shows how many items need you (the For you list, not manual items still to start); clicking it starts a guided tour of the first one, which points at what to do and never clicks for you, with **Next item** at the end. **Show me** on a project card row and **Guide me** in an eligible dashboard row's menu start that row's tour. Neither is on mobile. Under 768 px (web only) the app is a mobile companion: a
2 × 3 status grid, work item cards, a vertical timeline and a sticky Reject / Approve bar at a
gate. New work items opens directly to Import, which uses selectable issue cards, per-issue
assessment and the file-viewer-style description sheet. Ready issues can be imported; Needs
discussion issues show **Continue on desktop** without chat or proposal-confirmation controls.
Manual creation, editing and workflows remain unavailable on mobile.
The desktop person menu and mobile menu both offer **Light** and **Dark** appearance choices.
The app follows the operating-system preference until a choice is made, then saves that choice
locally.

## Workflows

Workflows lives at `/workflows` under Manage. Admins edit YAML in Split or YAML Editor, preview
server-validated changes in a read-only graph (including webhook POST steps), and publish
installed workflows or named copies of built-ins. Visual Builder is disabled. The three-dots
menu beside Save deletes server-installed workflows after confirmation, but never built-ins or
workflows used as a project Feature/Bug default or the server default.

On wide screens, the Graph/YAML and YAML/inspector dividers are resizable by pointer or
keyboard, and widths are remembered. The Step inspector/Inputs/Hooks rail can be hidden and
shown; narrower screens stack the panels. A project picks which workflow its Features and Bugs
run in its settings. See the [YAML specification](workflow-reference.md#yaml-specification-at-a-glance).

## Audit and settings

Audit is at `/audit` and shows who did what, with filters, paging, and CSV export. Every project
is available in the filter. Admins see all entries; others see their own and all entries in
projects where they're Superuser, plus only Stedra execution-fallback entries linked to runs they
can read. This exception does not expose unrelated repository-wide rows; fallback details include
the requested and effective values and the reason.

Server settings at `/settings` cover server capacity. Project settings at `/p/:repo/settings`
cover members and roles, test command, tools, coding agent, Feature/Bug workflows, and
project-owned backlog integrations. Jira, Azure DevOps, GitHub, and webhook connections are
managed independently per project.

## In-app documentation

Documentation is at `/documentation`. The in-app handbook includes a first-work-item quickstart
and detailed guides for connection, projects, Foundation, work items, runs, review, settings,
and troubleshooting. Topics use `?section=` links and a compact selector on mobile.

## Run it

Everything runs from `app/` (`npm install` first).

```sh
# 1. a Stedra server to talk to: the demo server, seeded, no sign-in (see app/dev/README.md)
uv run python app/dev/demo_server.py            # from the repo root, http://127.0.0.1:8765

# 2. the web app in dev mode against it
cd app
VITE_STEDRA_SERVER=http://127.0.0.1:8765 npm run dev   # http://localhost:5173
```

`VITE_STEDRA_SERVER` only seeds the server list on first start; without it, the app opens on
Connect and you add the server's URL there. The demo server allows the origins
`http://localhost:5173`, `http://127.0.0.1:5173` and `http://localhost:4173`.

To try the app with a real project and coding engine instead of seeded data, follow the
[Todo Lite demo](../app/dev/README.md).

| Command | What it does |
|---|---|
| `npm run dev` | web app with hot reload on `http://localhost:5173` |
| `npm run desktop:dev` | Vite plus Electron loading it (hot reload in the window) |
| `npm run desktop` | Electron against an already running `npm run dev` |
| `npm run build` | type-check and build the web app into `app/dist/` (static files, serve them from any web server; routes are client-side, so send unknown paths to `index.html`) |
| `npm run preview` | serve `app/dist/` on `http://localhost:4173` |
| `npm run desktop:build` | build and package the desktop app, unpacked, into `app/release/` |
| `npm run desktop:dist` | create the unsigned installer for the current desktop platform |

Installer formats:

<!-- docs-os:macos -->

- macOS: DMG and ZIP.

<!-- /docs-os -->

<!-- docs-os:windows -->

- Windows: NSIS.

<!-- /docs-os -->

<!-- docs-os:linux -->

- Linux: AppImage.

<!-- /docs-os -->

The packaged app loads its bundle over its own `app://stedra` protocol. `STEDRA_DEV_URL`
points Electron at another dev server, `STEDRA_USE_DIST=1` makes an unpackaged run use
`app/dist/`, and `STEDRA_USER_DATA` moves its data folder. The window's minimum size is
1024 px wide. The browser favicon, notification, and installer icons use the mark from
`design/brand/stedra-logo-vectorized.svg` (without its wordmark and tagline) on a rounded
cream tile.

<!-- docs-os:macos -->

On macOS, development runs use the Stedra Dock icon but may still be named Electron by
the Dock; packaged builds use the Stedra name. After changing the source logo, run
`npm run icons:generate` from `app/` to refresh `app/public/icon.svg` and
`app/build/icon.{png,icns,ico}`.

<!-- /docs-os -->

## Servers and sign-in

Connect lives at `/connect`. Add a server by URL, sign in when required, and select which
server to use.

The app keeps a list of servers and a separate sign-in for each; switching server switches
everything on screen. The desktop app stores the list in its data folder with the tokens
encrypted (Electron `safeStorage`); the web app keeps the list in
`localStorage` and the tokens in `sessionStorage` (gone when the tab closes).

Adding a server reads `GET /server`. When the server has no `auth.issuer`, the app uses it
without sign-in (every request acts as `local`, an Admin). Otherwise people sign in to the
server's Dex with authorization code and PKCE (scopes `openid profile email groups
offline_access`); the app sends the id token as the bearer and renews it with the refresh token.
Coding engines are discovered by the server, not by the desktop or web app. A `sted serve`
process scans before scheduling work and refreshes every
`agent_discovery.refresh_interval_seconds` seconds (default `300`, configured in
`~/.stedra/config.yml`); standalone CLI runs scan once per process.

Dex needs two public clients, and the server must accept both as token audiences:

```yaml
# dex.yml
web:
  allowedOrigins: ["https://stedra.example.com"]    # the web app's origin (token call from the browser)
staticClients:
  - id: stedra-desktop        # the desktop app
    name: Stedra desktop
    public: true
    redirectURIs: [http://127.0.0.1:53682/callback, http://localhost:53682/callback]   # exact match
  - id: stedra-web            # the web app
    name: Stedra web
    public: true
    redirectURIs: [https://stedra.example.com/callback]

# the Stedra server's config.yml
auth:
  issuer: https://dex.example.com
  client_ids: [stedra-desktop, stedra-web]
  public_client_id: stedra-desktop
server:
  cors_origins: [https://stedra.example.com]    # the web app's origin
```

- **Desktop:** the main process opens the system browser, receives the code on
  `http://127.0.0.1:53682/callback` and exchanges it itself. The port is fixed because Dex
  matches redirect URIs exactly (it has no any-port loopback rule). If the port is taken, by
  another sign-in still waiting in a second app window or by another program, sign-in stops with
  "Another sign-in is in progress or port 53682 is in use"; starting a new sign-in cancels the
  app's own pending one first. It signs in with the client id `GET /server` names
  (`public_client_id`, default `stedra-desktop`).
- **Web:** the browser goes to Dex and comes back to `<web origin>/callback`, with the client id
  `stedra-web` (change it at build time with `VITE_OIDC_CLIENT_ID`). Dex must list the web
  origin in `web.allowedOrigins`, and each Stedra server the web app talks to must list it in
  `server.cors_origins`.
- Servers don't need to list the desktop app in `cors_origins`: the desktop app adds the CORS
  headers for its own `app://` window itself.

The ready-made Dex and server configs in [Deploying the server](deploy.md) already have both
clients (with `http://localhost:5173` as the web origin).

### Roles

`GET /me` gives the person's Admin flag and their role in each project (Member, Tech lead,
Superuser). The app shows everything the server lets them see; actions their role can't
do are shown **disabled, with a tooltip naming the role needed** ("Approving needs the Tech lead
role"). If the server still refuses (403), its reason shows in a toast.

## Sample, placeholder and not built

- **Backlog integrations.** An Admin or project Superuser configures Jira Cloud, Azure DevOps,
  GitHub Issues or webhook connections independently in Project settings → Integrations. The
  Stedra server prefers authenticated `gh`, Atlassian `acli`, or `az` CLI sessions available on
  its own host; otherwise use `secret_env`, which names (but never contains) an environment
  variable beginning `STEDRA_INTEGRATION_` set in the server process. A CLI login on the desktop
  is not forwarded to a remote server. Jira's account email is needed only for API-token fallback.
  Existing `STEDRA_INTEGRATION_` references are not migrated and are rejected; update each
  connection's `secret_env` name and the matching server environment variable manually.
  Jira accepts an optional JQL condition, Azure DevOps an optional
  project-scoped WIQL condition, and GitHub can fetch open (default), closed, or all issues.
  The [API guide](api.md#project-backlog-integrations) lists the exact provider fields. Only
  complete connections appear in backlog setup and import; incomplete ones remain in settings.
  Connections are read-only and project-owned, so identical provider types on different projects
  remain separate. Jira Cloud is
  limited to `*.atlassian.net`, Azure DevOps to `dev.azure.com` or `*.visualstudio.com`, and
  GitHub to `api.github.com`; cloud adapters return at most 500 issues, excluding GitHub pull
  requests. Webhooks require HTTPS to public addresses, do not follow redirects, and are limited
  to 5 MiB and 500 items. The old global `server.backlog_hooks` setting is retired and rejected
  at startup: remove it and recreate each connection in its owning project's settings. Sample
  mode does not provide backlog items; it only adds placeholder test scores to completed items.
- **Change assessment.** For an item with a branch, the current Git commit and default
  branch are checked for fast-forward eligibility; a diverged branch gets a non-mutating
  trial merge. The panel names the assessed SHAs, conflicts and any uncommitted changes
  excluded from the trial. It is about the current branch, not the selected historical run;
  it does not certify CI, review or deployment safety. Blast radius and production disruption
  remain Unknown until a deployable map and linked production telemetry exist. Assessment
  failures are shown explicitly. With sample data enabled, completed items still show a
  separate made-up test matrix with a Placeholder badge, never a measured test result.
- **Not built** (the server has no API for them yet): AI "Enhance" on the work item form;
  Visual Builder editing and quick-add workflow controls (YAML editing and publishing are available to Admins);
  direct Foundation document editing or a merge/publish action (the Grill agent edits the
  isolated session worktree);
  per-stage model bindings and Gemini / OpenCode in the agent picker (only `auto`, `claude`,
  `copilot`).
- Project stack tags and description are kept in the browser / desktop app only.

## Testing

From `app/`:

| Command | What it runs |
|---|---|
| `npm test` | unit and component tests (Vitest, Testing Library, MSW handlers built from real demo-server responses) |
| `npm run typecheck`, `npm run lint` | TypeScript and ESLint |
| `npm run test:e2e` | Playwright smoke tests in `app/e2e/` |

`npm run test:e2e` starts its own servers: the demo server with `--idle` on port 8767 (a fresh
home in the OS temp folder; seeding takes about a minute) and a build of the web app pointed at
it, served by `vite preview` on port 4173. Those ports must be free (`E2E_API_PORT` and
`E2E_WEB_PORT` change them; the demo server only allows `http://localhost:4173` as a preview
origin). It needs `uv` and the Playwright browser (`npx playwright install chromium`). The tests
check the dashboard counts and queue, approve a clarify gate from the quick review and see the
item move on, the current-branch assessment of a completed item without sample data,
the gate decision in the audit trail,
and the phone layout at 390 × 844.

## Design system

The look follows `design/DESIGN.md`: paper and ink colours, 1 px hairlines and no shadows, a
4 px radius on controls, Archivo for headings and prose, JetBrains Mono for controls, labels and
numbers, one primary button per row, red only for destructive actions and errors.

- **Tokens:** `app/src/styles/tokens.css` is the canonical token source, exposed to Tailwind v4
  by `@theme` in `globals.css` as utilities (`bg-paper`, `text-ink`, `border-line`, …).
- **Components:** `app/src/ui/` wraps Radix primitives (dialog, dropdown menu, select, tabs,
  tooltip, popover, toast, …) with our styling and CVA variants; import them from `@/ui`.
  `Tip` explains disabled controls.
- **Gallery:** `/dev/ui` shows every component and state (`http://localhost:5173/dev/ui`). It exists
  only in the dev server (`npm run dev`), not in production builds.

## Gate review

At a skills gate, the work-item review shows each eligible proposed skill's package, purpose,
and source. Nothing is selected initially. Check skills individually or use Select all/Clear all;
**Approve install** is enabled only with at least one selection and installs only those skills.
**Skip installation** continues without installing. The dashboard's action opens this full
review instead of providing a quick install. Other gates keep their existing review controls.

The gate review follows the gate being answered. `clarify-gate` shows "Clarifications & proposed resolutions" (the step's Q&A) beside its diff; `review-spec`, `review-plan` and `review-assessment` lead with a button that opens the reviewed document (`spec.md`, `plan.md`, `assessment.md`) when available, the step's closing summary, and its changed files. Step summaries render Markdown. The review stacks Step summary, Changed files, and Decision effects in that order. Changed-file links and the reviewed-document button open the existing in-app file viewer. Other gates fall back to a neutral "Step output" review. Both the execution review and dashboard quick review describe approval as continuing the run, naming a next step only when it is a direct, unconditional successor. Rejection describes only a configured abort, skip, or retry effect. Explicit unanswered handoff questions appear only when configured; an approver is named only when supplied. Missing evidence and unconfigured handoffs are omitted rather than inferred. See `app/src/features/execution/gateKind.ts`.

**Diagrams.** A ` ```mermaid ` block in any rendered markdown (Foundation documents, the Grill chat) is drawn as a diagram in the app's colours, in light and dark. The library loads only when a diagram is present, runs in strict mode, and a diagram that does not parse shows its source with a note.
