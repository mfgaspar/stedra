# Desktop and web app

The Stedra app is where a team follows its work without using the CLI: what needs attention,
what is running, which decisions are waiting, and what was done. It talks to one or more
Stedra servers (`sted serve`, see [HTTP API](api.md)).

It comes as a **web app** and as an **Electron desktop app**. Both have the same screens.

## How the app connects

The server owns the registered repositories and runs workflows with the coding agent. The app is
a window onto that server.

```mermaid
flowchart LR
  Browser["Web app (browser)"] --> Server["Stedra server"]
  Desktop["Desktop app"] --> Server
  Server --> Repositories["Registered repositories"]
  Server --> Workflow["Workflow engine"]
  Workflow --> Agent["Coding agent"]
```

## From work item to review

```mermaid
flowchart LR
  Project["Open a project"] --> Work["Create or import work"]
  Work --> Run["Workflow runs"]
  Run --> Gate{"Gate?"}
  Gate -->|Yes| Decision["You decide"]
  Decision --> Run
  Gate -->|No| Result["Inspect the result"]
  classDef decide fill:#fbe9e3,stroke:#c13a17,color:#0e0e14
  class Decision decide
```

## Start here

- No server yet? [Run the demo and the app](#run-it).
- Have a server URL? [Connect and sign in](#servers-and-sign-in).
- Then [create](#new-work-item) or [import](#backlog-import) work, and
  [follow the run](#run-details).

## Screens at a glance

| Screen | Route | Use it to |
|---|---|---|
| Connect | `/connect` | add a server, sign in, choose the active one |
| [Projects](#projects-and-dashboard) | `/` | see every project and what needs you |
| [New project](#set-up-a-project) | `/new-project` | register a repository |
| [Dashboard](#the-project-dashboard) | `/p/:repo` | work through one project's queue |
| [Intention & Foundation](#intention-and-foundation) | `/p/:repo/foundation` | build project guidance in a conversation |
| [New work item](#new-work-item) | `/p/:repo/new` | describe a feature or bug, or import from a backlog |
| [Work item](#run-details) | `/p/:repo/items/:key` | follow a run, answer gates, inspect changes |
| [Workflows](#workflows) | `/workflows` | view, edit and publish workflows |
| [Audit](#audit-and-settings) | `/audit` | see who did what |
| [Settings](#project-settings) | `/settings`, `/p/:repo/settings` | manage capacity, members, defaults and integrations |
| [Documentation](#in-app-documentation) | `/documentation` | read the in-app handbook |

## Servers and sign-in

On **Connect** (`/connect`), add a server by URL, sign in when required, and select which server
to use. The app keeps a separate sign-in for each server; switching server switches everything
on screen.

Whether you sign in depends on the server. Without an `auth.issuer` there is no sign-in and every
request acts as `local`, an Admin. With one, people sign in through the server's Dex:

```mermaid
sequenceDiagram
  participant You
  participant App as Stedra app
  participant Server as Stedra server
  participant Dex
  You->>App: Add the server URL
  App->>Server: GET /server
  Server-->>App: Sign-in issuer and client id
  App->>Dex: Open sign-in (code + PKCE)
  You->>Dex: Sign in
  Dex-->>App: Id token and refresh token
  App->>Server: Requests with the id token
```

The app renews the id token with the refresh token. It asks for the scopes
`openid profile email groups offline_access`.

| | Desktop app | Web app |
|---|---|---|
| Server list | its data folder | `localStorage` |
| Tokens | encrypted with Electron `safeStorage` | `sessionStorage`, gone when the tab closes |
| Client id | the one `GET /server` names, `stedra-desktop` by default | `stedra-web`, or `VITE_OIDC_CLIENT_ID` at build time |
| Comes back to | `http://127.0.0.1:53682/callback` | `<web origin>/callback` |
| Needs `cors_origins` | no | yes, on every server it talks to |

### Set up Dex for the app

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

The ready-made configs in [Deploying the server](deploy.md) already have both clients, with
`http://localhost:5173` as the web origin.

**"Another sign-in is in progress or port 53682 is in use".** The desktop port is fixed because
Dex matches redirect addresses exactly. Another program, or a sign-in still waiting in a second
app window, is using it. Starting a new sign-in cancels the app's own pending one first.

### Coding agents belong to the server

The server finds the coding agents, not the app. `sted serve` scans before it schedules work and
again every `agent_discovery.refresh_interval_seconds` seconds (300 by default, set in
`~/.stedra/config.yml`). Standalone CLI runs scan once.

### Roles

The app shows everything the server lets you see. Actions your role can't do are **disabled, with
a tooltip naming the role needed** ("Approving needs the Tech lead role"). If the server still
refuses, its reason shows in a message.

Each role includes the ones below it. See [the full list](api.md#roles).

| Role | Applies to | Adds |
|---|---|---|
| Admin | the whole server | register projects, name Superusers, read the whole audit trail |
| Superuser | one project | assign Tech leads and Members, change settings |
| Tech lead | one project | approve or reject at gates |
| Member | one project | start, resume and abort runs; use Intention & Foundation |

## Projects and dashboard

**Projects** (`/`) opens with an overview of the whole server for the selected dates: projects,
action needed, running and completed work, and test failures.

- **Activity** counts features and bugs created, not Git commits. Squares are days up to 14 days,
  weeks up to 84 days, then up to seven longer periods.
- Each **project card** lists what needs you: the item, what to do, and how long it has waited.
  **Show me** starts a short tour of it. The **+** button adds a work item to that project.

### Set up a project

**New project** (`/new-project`) takes a repository path on the server or a Git URL.
It then leads through three stages.

```mermaid
flowchart LR
  Register["Register the repository"] --> Foundation["Intention & Foundation"]
  Foundation --> Backlog["Backlog & config<br/>connections, agent, workflows"]
  Backlog --> Launch["Launch"]
```

Stack tags and the description are kept on your device only.

### The project dashboard

A project's dashboard (`/p/:repo`) is its queue. Items that need you come first.

- **Find work** with the status toggles, search, the date range, and the **Action needed** filter.
  *All* selects active statuses; *Completed* and *Archived* start off.
- **Act on an item** from its row: Start, Pause, Review Plan, Answer, Retry, Resume, Relaunch or
  View, depending on its status.
- **More actions** holds the rest. Archive pending or stopped items, or use **Mark Completed** on
  a blocked item; it asks for a reason and keeps the verification evidence.
- **Spend** expands into Intention & Foundation, work items, and other activity.
- **Diff** adds up the changes made across an item's runs and steps.

What each status means, and what moves an item on:

```mermaid
stateDiagram-v2
  direction LR
  [*] --> Pending
  Pending --> Queued
  Queued --> Running: slot free
  Pending --> Running: Start
  Running --> NeedsAttention: gate or failure
  NeedsAttention --> Running: decide or retry
  Running --> Stopped: Pause or Abort
  Running --> Completed: verified
  Running --> Blocked: missing prerequisites
  Running --> Buggy: checks still fail
  NeedsAttention: Needs attention
```

Blocked and buggy items can be retried. See [the exact rules](api.md#work-items).

## Intention and Foundation

**Intention & Foundation** (`/p/:repo/foundation`) is one shared conversation per project with the
server's coding agent. You talk; the agent asks focused questions and writes the project's
guidance documents as decisions are made. It is not a workflow run.

1. Choose **document guidance**: Lean, Minimum, Shipped defaults, All, or your own selection.
2. Choose **question coverage**: Optional (the default) or Mandatory. It is fixed for the session.
3. Describe the intention, answer the agent's questions, and watch the documents change.
4. Select **Publish to main** when the documents are ready for later work to use.

[Intention Foundation](intention.md) explains the presets, coverage, and publishing.

### Documents beside the conversation

- The document list sits next to the conversation. Selecting one opens it read-only, as rendered
  Markdown or raw content.
- **Review documents** opens the guidance sheet: included documents first, then the rest. Named
  presets are read-only; **Custom** adds checkboxes and **Apply selection**.
- **Back to Guidance** returns from a document preview to the list.

### Answering questions

Questions arrive as cards: confirmation, single or multiple choice, numbers, dates, ratings,
rankings, and open text or code. The agent can mark an option it recommends and say why.

- Each card is sent on its own, and is disabled once answered.
- You can always type in the message box instead of using a card.
- The status beside the heading says **Working**, **Waiting for user**, or **Done**.
- A message that fails to send stays visible with **Retry**. Unsent messages are lost if you leave
  or reload the page.

### Watching the agent work

Tool activity is grouped by turn, and only the newest group stays open. It shows what ran, on which
paths, how long it took, and a bounded result: a command's exit code and last lines (up to 6 lines,
500 characters), a search's hit count, or a file edit's line counts. Command text is never shown.

Depending on the agent, a group can also show its plan, a reasoning summary (up to 600 characters),
delegated tasks, and notices about models, permissions or limits. After a turn that wrote
documents, **Files changed** links to each one.

## New work item

On the **Create** tab (`/p/:repo/new`), choose Feature or Bug and describe the idea in a chat.

```mermaid
flowchart LR
  Describe["Describe the idea"] --> Questions["Answer a few questions"]
  Questions --> Confirm["Confirm title and specification"]
  Confirm --> Only["Add only<br/>stays pending"]
  Confirm --> Start["Add and start<br/>runs now"]
  classDef decide fill:#fbe9e3,stroke:#c13a17,color:#0e0e14
  class Confirm decide
```

The agent reads the committed project guidance, similar work-item titles and relevant source files,
then proposes a title and specification. Sending another message or changing the type means you
confirm again. The chat is temporary: no draft is saved, and nothing is written to the project.

Prefer to write it yourself? **Edit** mode is a plain title and specification form. It also works
when the drafting chat is not available: the chat needs Claude Code or Copilot as the server's
default engine.

### Attachments

**Add files** and **Add folder** give the agent extra read-only context: up to 10 files, 10 MiB
each, 25 MiB in total. They stay available until you remove them or leave the page. The server
deletes its copy after each turn.

### Choose the workflow and agent

The workflow list offers only workflows made for the selected type, starting from the project's
default. The coding agent can be `auto` or a named one. The first setting found wins:

```mermaid
flowchart LR
  Step["Step"] --> Workflow["Workflow"]
  Workflow --> Item["Work item"]
  Item --> Project["Project default"]
  Project --> Server["Server default"]
  Server --> Auto["auto: first ready agent"]
```

`auto` tries Claude, Copilot, Cursor, Codex, then Antigravity. If the agent or model you chose is
unavailable, Stedra falls back and shows a notice. `model: auto` lets the agent pick its own model.

## Backlog import

On the **Import** tab (`/p/:repo/new`), select issues and choose **Review selected**. Opening or
searching the backlog does not start a review.

```mermaid
flowchart LR
  Select["Select issues"] --> Review["Review each issue"]
  Review --> Ready["Ready"]
  Review --> Discuss["Needs discussion"]
  Review --> Failed["Check failed"]
  Ready --> Imported["Imported"]
  Discuss --> Clarify["Continue clarification"]
  Clarify --> Imported
  Failed -->|Retry| Review
  classDef decide fill:#fbe9e3,stroke:#c13a17,color:#0e0e14
  class Clarify decide
```

- Up to three issues are reviewed at a time. **Ready** issues are imported immediately.
- A feature is ready when it states its outcome and testable acceptance criteria. Otherwise it needs
  discussion; Stedra does not fill the gap with a guess.
- **Continue clarification** opens a short chat per issue, one missing decision at a time. Confirm
  the title and specification to import it, or skip it.
- Each issue can have its own workflow. The coding agent and start mode apply to the whole batch.
- Imported issues stay marked **Imported** when you come back.

On a phone you can import Ready issues; the others say **Continue on desktop**.

### Backlog integrations

An Admin or project Superuser connects Jira Cloud, Azure DevOps, GitHub Issues or a webhook in
**Project settings → Integrations**. Connections are project-owned and read-only. Only complete
connections appear in backlog setup and import.

| Provider | Hosts | Optional filter |
|---|---|---|
| Jira Cloud | `*.atlassian.net` | a JQL condition |
| Azure DevOps | `dev.azure.com`, `*.visualstudio.com` | a project-scoped WIQL condition |
| GitHub Issues | `api.github.com` | open (default), closed or all; pull requests are left out |
| Webhook | public HTTPS addresses, no redirects | none; up to 5 MiB |

Each returns at most 500 issues.

**Signing in to a provider.** The server first uses a `gh`, `acli` or `az` sign-in on **its own
host**; a sign-in on your desktop is not sent to it. Otherwise it uses `secret_env`: the name, never
the value, of a server environment variable starting with `STEDRA_INTEGRATION_`. Jira needs an
account email only with an API token. References with an older prefix are rejected; rename both the
reference and the variable.

**Upgrading.** The global `server.backlog_hooks` setting is retired, and the server won't start with
it. Remove it and recreate each connection in its project. The
[API guide](api.md#project-backlog-integrations) lists every field.

## Run details

A work item's page (`/p/:repo/items/:key`) shows its workflow on the left, the selected step in the
middle, and context on the right.

| Area | What it shows |
|---|---|
| Pipeline | every step, its status, time and cost |
| Center | the selected step's log, changed files and execution details; the gate review when a decision is waiting |
| Context | current branch assessment, activity, and all files changed by the item |

Retries are kept in order in the run history, with the latest selected. Each run has its own workflow,
pipeline, events, changes and result. On a wide screen you can resize the side panels and hide the
right one.

Execution details use what each execution recorded: agent, model, duration, cost and tokens. When
an agent doesn't report a value it says **Unavailable**; Stedra doesn't guess it from the settings.

### Step activity

Select a step to read its log: messages, operations, paths, file changes and results, in plain
language.

- **Result details** shows command output (up to six trailing lines and 500 characters).
- Failed operations stay visible, and so do permission, limit and model notices.
- A reply appears in pieces while the agent writes it, then the finished message replaces it.
- Reasoning text appears only when the agent reports it. Claude Code does through the `sdk`
  transport, not through `cli`.
- **Run notices**, outside the log, explain any change of agent or model.

The full record, including every raw event, is in the run's `transcript.jsonl`.

### Traceability

**View Traceability JSON** opens the run's recorded events and trace data, ready to copy.

### Current branch assessment

This panel compares the item's branch with the default branch **now**: whether it can
fast-forward, or what a trial merge would conflict on. The trial changes nothing. It names the
commits it compared and any uncommitted changes it left out.

It does not certify CI, review or deployment safety. **Blast radius** and **Production disruption**
stay *Unknown* until a deployment map and production telemetry are connected.

## Gate review

At a gate the run waits for you. The review puts the evidence first and the decision last: what the
step did, the files it changed, and what approving or rejecting will do.

```mermaid
flowchart LR
  Pause["Run pauses"] --> Evidence["Read summary, document and changes"]
  Evidence --> Decide{"Your decision"}
  Decide -->|Approve| Continue["Run continues"]
  Decide -->|Reject| Effect["Abort, skip or ask again<br/>as the workflow says"]
  classDef decide fill:#fbe9e3,stroke:#c13a17,color:#0e0e14
  class Decide decide
```

What the review leads with depends on the gate:

| Gate | You review |
|---|---|
| Clarify | the questions, the proposed answers, and the change they made |
| Spec, plan or bug assessment | the document itself, opened from a button, plus the step's summary |
| Skills | each suggested skill's package, purpose and source |
| Any other | the step's output |

At a **skills gate** nothing is selected at first. Check the skills you want and choose
**Approve install**, or choose **Skip installation** to continue without any.

Approving needs the Tech lead role. Missing evidence is left out rather than guessed.

## Workflows

**Workflows** (`/workflows`, under Manage) belong to the server. Admins edit the YAML, see it as a
read-only graph checked by the server, and publish it. Built-in workflows can't be changed: publish
a named copy instead.

- **Split** shows the graph beside the YAML; **YAML Editor** shows only the text. **Visual Builder**
  is disabled in this version.
- The menu beside **Save** deletes an installed workflow, unless a project or the server uses it as a
  default.
- Each project picks its Feature and Bug workflows in its settings.

See the [YAML specification](workflow-reference.md#yaml-specification-at-a-glance) for every field.

## Audit and settings

### Audit trail

**Audit** (`/audit`) shows who did what, with filters and CSV export. Admins see everything. Others
see their own entries, and all entries of projects where they are Superuser. Everyone also sees
Stedra's notices about agent or model changes for runs they can read.

### Project settings

Project settings (`/p/:repo/settings`) cover the test command, allowed tools, default coding agent,
and the Feature and Bug workflows. Bug fixes need the test command.

### Members

Add people by email, or choose someone who has already signed in, and give each a role. An email
stays **pending** until that person signs in with it.

### Server settings

Server settings (`/settings`) show the server's health and version, and how many work-item runs may
be active at once.

## In-app documentation

**Documentation** (`/documentation`) is a handbook inside the app: a quickstart for a first work
item, and guides for projects, Foundation, runs, reviews and settings.

## Navigation

The top bar is the same on every screen: server and project switchers, **Needs your attention**,
Documentation, Audit, **Manage**, **New Feature / Bug**, and your menu. Under 1200 px, some of these
fold into **More**.

**Needs your attention** counts the items waiting for you. Select it for a guided tour of the first
one. The tour points at what to do and never clicks for you; **Next item** moves on.

The date range appears where it filters something: Projects and a project's dashboard. Your menu has
the **Light** and **Dark** choice; until you pick one, the app follows your system.

## Mobile companion

Under 768 px the web app becomes a companion for checking on work and answering gates.

| On a phone you can | You need a wider screen to |
|---|---|
| follow projects, items and runs | create or edit work items by hand |
| approve or reject at a gate | clarify imported issues that need discussion |
| import Ready issues | edit workflows |
| hold an Intention & Foundation conversation, with attachments | register projects |

Guided tours are not available on a phone.

## Sample data and limits

- **Sample data.** With `--sample-data`, completed items show a made-up test matrix marked
  *Placeholder*. It is never a measured result, and it adds no backlog issues.
- **Not available yet:** Visual Builder editing, editing Foundation documents by hand, and an AI
  "Enhance" button on the work item form.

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

## Diagrams in documents

A ` ```mermaid ` block in rendered Markdown, such as a Foundation document or a chat reply, is drawn
as a diagram in the app's colours. One that does not parse shows its source with a note.
