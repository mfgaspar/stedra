# Desktop and web app

The Stedra app is where a team follows its work without using the CLI: what needs attention,
what is running, which decisions are waiting, and what was done. It talks to one or more
Stedra servers (`sted serve`, see [HTTP API](api.md)).

It comes as a **web app** and an **Electron desktop app**. A small **iOS and Android launcher**
can open the hosted web app in the platform's in-app system browser; it does not duplicate the
Stedra screens.

## Download and install

The [GitHub release assets](https://github.com/mfgaspar/stedra/releases) offer independent
Desktop and Server downloads. **Desktop** is the graphical client and does not include the CLI.
The **Server** archive contains the full [`sted` CLI](cli.md); `sted serve` is just one of its commands.
Download Server even if you only want the CLI, or download Desktop alone if you only want
to connect to a server someone else runs.

For both in one download, choose `stedra-bundle-…-<platform>.zip`. Extract it to get the
matching Desktop installer, Server archive, and a quick-start README. Install each package
separately using the same steps as for the standalone downloads.

| Platform | Desktop client | Server and CLI |
| --- | --- | --- |
| Windows x64 (Windows 11 target) | Run the `stedra-desktop-…-windows-x64.exe` installer. | Extract `stedra-server-…-windows-x64.zip` and run `.\sted.exe serve` from the extracted `sted` folder in PowerShell. |
| macOS 15+ (Apple Silicon or Intel) | Open the `stedra-desktop-…-macos-arm64.dmg` or `…-macos-x64.dmg` and drag Stedra to Applications. | Extract the matching `stedra-server-…-macos-arm64.tar.gz` or `…-macos-x64.tar.gz` and run `./sted serve` from the extracted `sted` folder. |
| Linux x64 (Ubuntu 24.04 LTS target) | Make the `stedra-desktop-…-linux-x64.AppImage` executable (`chmod +x`), then run it. Ubuntu may need the `libfuse2t64` package for AppImages. | Extract `stedra-server-…-linux-x64.tar.gz` and run `./sted serve` from the extracted `sted` folder. |

Keep the `sted` executable and its companion `_internal` folder together. The server keeps
its data in `~/.stedra`, not inside the download. Desktop does not start or stop the server.
When running both locally, keep the server process open and enter `http://127.0.0.1:8765` in
Desktop's **Connect** screen. For remote use, configure [HTTPS and authentication](deploy.md)
before exposing the server to other machines. Running workflows still requires Git and a
configured [coding agent](../README.md#1-sign-in-to-a-coding-agent) on the **server** machine.
Projects may also require their own toolchains.

Prefer a checkout? See [installing Stedra from source](../README.md#install) and
[running or packaging Desktop from source](../app/README.md#run-and-package-from-source).

Compare the download against the release's `SHA256SUMS` using `Get-FileHash -Algorithm SHA256`
on Windows, `shasum -a 256` on macOS, or `sha256sum` on Linux. Preview builds are not
currently Windows-signed or Apple-notarized; operating systems and managed-device policies
may warn or block them. If your device policy permits running Desktop, start it from a
terminal to see launch diagnostics: in PowerShell, run `.\Stedra.exe` from its install
folder; on macOS, run `/Applications/Stedra.app/Contents/MacOS/Stedra`. This does not bypass
operating-system or managed-device protections.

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

- No server yet? [Download Server and Desktop](#download-and-install), or [try the demo](../app/dev/README.md).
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

Setting up sign-in for a server? See [Sign-in for the app](deploy.md#sign-in-for-the-app).

**"Another sign-in is in progress or port 53682 is in use".** Another program, or a sign-in still
waiting in a second app window, is using the port. Close it, or start a new sign-in, which cancels
the app's own pending one first.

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
- Completed Features show available review scores from their latest successfully completed run
  in the Review Scores column after Work Item, as compact initials-and-score heatmap cells. The
  color follows each metric's direction and score band; hover or focus a cell for its full name
  and description. Scores are estimates, distinct from the sample test matrix. Bugs and Features
  without captured scores do not show a score group.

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
- A ` ```mermaid ` block in a document or reply is drawn as a diagram. One that does not parse shows its
  source with a note.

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
the value, of a server environment variable starting with `STEDRA_INTEGRATION_`. On a shared server,
both work only for what its operator [listed for the project](cli.md#project-backlog-connections). Jira needs an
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
| Pipeline | every step, its status, time and cost; per-group outcome bars when the workflow definition is available |
| Center | the selected step's log, changed files and execution details; the gate review when a decision is waiting |
| Context | current branch assessment, activity, and all files changed by the item |

Retries are kept in order in the run history, with the latest selected. Each run has its own workflow,
pipeline, events, changes and result. On a wide screen you can resize the side panels and hide the
right one.

On desktop and web, each segmented group outcome bar counts workflow steps once by their latest status:
completed and skipped steps are counted with **executed** work; running, paused and aborted steps
also count as executed once started. Pending steps are **missing**; failed steps are **failed**,
including tolerated failures. Each small bar segment is colored by its step status: completed is
positive, skipped and aborted are subdued, running is informational, paused is attention, failed
is critical, and pending is neutral. The bars are omitted when the workflow definition is unavailable,
because Stedra cannot determine the missing-step total. The mobile companion keeps its existing
timeline instead of showing the pipeline bars.

Execution details use what each execution recorded: agent, model, duration, cost and tokens. When
an agent doesn't report a value it says **Unavailable**; Stedra doesn't guess it from the settings.

For a selected run with captured review scores, the assessment panel shows Code quality, Overall
risk, Blast radius, and Production disruption as score bars. Hover or focus the info
button beside a score for its description. Each score has a word as well as a colour: Poor, Fair or Good for quality (higher
is better), and Low, Medium or High for the three risk scores (lower is better). Scores are tied
to the selected run and are separate from the current-branch assessment.

The completed-item test matrix shows sample counts, not measured results.
Each test-group row opens the selected run's saved evidence report. It shows suite totals,
individual test names and outcomes, and captured failure details without exposing commands or
raw execution logs. Supported test frameworks emit machine-readable reports during execution;
the saved report identifies its framework, reporter, run and workflow step. This includes Python
`unittest`/pytest, Go, common JavaScript runners, .NET, Maven, Gradle and nose. The report is stored
with its run-step record, so the audit view does not reconstruct framework-generated cases from
console output. Unsupported runners, invalid artifacts and interrupted reports are explicitly
labeled, and unvalidated cases are not shown as verified. Older records that only contain
output-derived evidence are labeled as historical; they are not presented as framework-generated.
If case outcomes conflict with the process result, the report flags the inconsistency. Reports can
be printed or saved as PDF. These results are also available in the mobile work-item view.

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
commits it compared (hover or focus a short commit ID for the full one) and any uncommitted
changes it left out.

It does not certify CI, review or deployment safety. It does not measure service blast radius or
production disruption; that needs a deployment map and production telemetry.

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

## Native mobile launcher

The source-only Capacitor app in [`mobile/`](../mobile/README.md) is available for iOS and
Android. It saves the URL of the hosted **web interface** on the device and opens it in Safari
View Controller on iOS or a Chrome Custom Tab on Android. Sign-in uses the hosted web app's
existing Dex flow in that browser context.

Enter the web-interface URL, not the Stedra server/API URL. After it opens, use the web app's
Connect screen to add the API server and sign in. Production web interfaces must use HTTPS; local
HTTP is accepted only for loopback addresses during development. The repository does not include
signed or store-published mobile packages.

## Sample data and limits

- **Sample data.** With `--sample-data`, completed items show a made-up test matrix marked
  *Placeholder*. It is never a measured result, and it adds no backlog issues.
- **Not available yet:** Visual Builder editing, editing Foundation documents by hand, and an AI
  "Enhance" button on the work item form.
