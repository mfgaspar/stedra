# Stedra: an AI software factory

Stedra is the web and desktop app for driving Compose, a spec-driven software workflow for
software teams. It helps teams turn project intent into shared guidance, then deliver individual
features or bug fixes through reviewable, traceable workflows.

> **About this guide:** The screenshots show the real Stedra interface connected to the local
> server of the Stedra demo kit (the separate `compose.build.automate.demo` repository). `billing-engine-v2` and `payments-api` are seeded sample
> projects: their work-item runs and review reports are scripted. Upstream issue rows are made-up
> sample data, and completed items' test matrices are placeholders. These are not live service
> integrations, actual test results, or independent code assessments. The demo's `todo-lite`
> project is the separate path for real Copilot-backed runs.

## 1. Description, advantages, and who this is for

### What the factory does

The factory separates project-level understanding from feature delivery:

1. **Establish project guidance.** Use **Intention & Foundation** to discuss the project's goals
   and constraints with the configured coding agent. As decisions emerge, the conversation can
   draft or update relevant project documents under `.intention/`.
2. **Describe a unit of work.** Add a feature or bug, or bring work in from an upstream backlog.
   The app can ask focused questions and propose a title and specification before you confirm it.
3. **Run a workflow.** Compose executes a configured sequence of steps such as specifying,
   clarifying, planning, implementing, and converging. A feature uses its own Git branch and
   worktree so changes can be inspected independently.
4. **Review and learn.** Follow progress, respond to configured human gates, inspect files and
   logs, and see recorded run activity, reported model usage, cost, and audit history.

### Advantages

- **Less repeated discovery:** project guidance gives future work a durable place to get goals,
  terminology, constraints, and decisions instead of relying on each feature prompt alone.
- **A repeatable delivery path:** workflows make the stages and handoffs visible and reusable.
  Teams can select feature and bug workflows and tune their project defaults.
- **Safer parallel work:** feature branches and worktrees isolate changes, making concurrent
  work easier to inspect and reducing interference between active features.
- **Human control at decision points:** configured review gates, role-based permissions, and
  explicit start actions keep important approvals with people. Automation does not mean every
  change is automatically correct or ready to release.
- **Useful operational evidence:** step status, activity, changed files, traceability, reported
  tokens/costs, and audit records help explain what happened. They do not replace code review,
  CI, or production monitoring.
- **Fits existing repositories:** the app is a surface over Compose; teams can also use its CLI
  or HTTP API. The configured coding engine can be Claude Code, GitHub Copilot, Cursor,
  OpenAI Codex or Google Antigravity.

### Who it is for

- **Developers** who want help turning a short idea into a reviewed specification, plan, tasks,
  implementation, and convergence checks.
- **Tech leads** who own workflow choices, gate decisions, and the quality of project guidance.
- **Project and server administrators** who register repositories, manage roles, set defaults,
  and review activity across projects.
- **Engineering operators** who need a shared view of queued work, blocked runs, activity, and
  reported usage across repositories.

The factory is most useful when a team is willing to make its expectations explicit and review
the evidence. It is not a substitute for maintainers, required tests, security review, release
controls, or production observability.

## 2. Architecture

The web and desktop apps use one React client. They connect to a Compose server; the server runs
workflows against registered repositories on the server host and persists project and run
records in the Compose store. The CLI and API are other entry points to the same Compose
capabilities.

```mermaid
flowchart LR
    Person[Builder or operator] --> Web[Stedra web app]
    Person --> Desktop[Stedra desktop app]
    Web -->|HTTP API and live events| Server[Compose server]
    Desktop -->|HTTP API and live events| Server
    CLI[Compose CLI] --> Engine[Compose workflow engine]
    Server --> Engine
    Engine --> Store[(Compose store)]
    Engine --> Repo[Registered Git repositories]
    Engine --> Worktree[Per-feature branch and worktree]
    Engine --> Agent[Configured coding agent]
    Agent --> Worktree
    Grill[Intention and Foundation session] --> Agent
    Grill --> Foundation[Project guidance documents]
    Foundation --> Repo
    Upstream[Optional backlog providers] -. import work .-> Server
    ProviderCLI["Provider CLI sessions<br/>(server host only)"] -. local authentication .-> Server
    GitHub[Optional GitHub integration] -. configured delivery .-> Engine
```

### Main parts

- **Stedra app:** a browser app or Electron desktop window for projects, work items, Foundation
  conversations, run review, settings, and audit. The web app also has a mobile companion for
  monitoring and gate review; creating projects, work items, and workflows is for wider screens.
- **Compose server and store:** the API that the app connects to. It coordinates workflow
  execution and retains records used by the app. A server may manage more than one repository.
- **Workflow engine and coding agent:** Compose runs the selected workflow and invokes the
  configured coding engine (Claude Code, GitHub Copilot, Cursor, OpenAI Codex or Google
  Antigravity) for applicable steps. The Foundation
  conversation is a separate, resumable agent session rather than a feature-run pipeline.
- **Git workspaces:** feature work uses a branch and worktree. Foundation sessions also use an
  isolated branch; they do not publish or merge their documents automatically. Compose does not
  push feature work to a remote.
- **Optional connections:** backlog import, GitHub actions, and deployment/telemetry evidence
  depend on real configuration. A Compose server may use an authenticated provider CLI session
  on its own host before falling back to server environment secrets; it never receives CLI
  credentials from the browser or desktop app. The demo's sample test data does not establish
  that those integrations are connected.

### Deployment architecture

The deployment units are intentionally separable, but the demo keeps them on one developer
machine:

```mermaid
flowchart TB
    subgraph Dev["Local demo or development host"]
        Browser["Browser app"]
        Desktop["Electron desktop app"]
        Static["Vite web server"]
        API["Compose HTTP API"]
        ProviderCLI["Local provider CLI sessions<br/>(same host only)"]
        Store[("Compose store")]
        Repo["Registered repositories"]
        Worktree["Feature and Foundation worktrees"]
        Engine["Coding engine"]

        Browser -->|HTTP / SSE| API
        Browser -. served assets .-> Static
        Desktop -->|HTTP / SSE| API
        API --> Store
        API --> Engine
        API --> Repo
        API -. CLI auth when available .-> ProviderCLI
        Engine --> Worktree
        Worktree --> Repo
    end

    Providers["Backlogs, Git host, secrets, CI/CD, and telemetry"] -. optional integrations .-> API
```

For the local demo, the API binds to `127.0.0.1` by default, the web app is served by Vite, and
repositories, worktrees, configuration, and run records live under the demo Compose home. This
is a single-host topology with no authentication enabled and is suitable for demonstration and
development, not as a production deployment.

A production reference deployment should place components behind appropriate network and
identity boundaries. The [secure environment architecture](secure-environment.md) describes
the target in detail for a server reachable from the internet by a few users: the server and
the coding agents in separate, isolated zones, agents allowed to talk only to the Stedra
server, everything reached over a private Tailscale tailnet with company sign-in, and a phased
plan from what configuration alone achieves today to the full separation. In summary:

- **Serve the web app separately** through its normal static-hosting or web-serving platform.
  The browser and desktop clients use HTTPS to reach the Compose API.
- **Run the Compose API on a managed or dedicated application host** with persistent storage
  for the Compose store, controlled configuration, secrets, and backups.
- **Mount or register source repositories through a secure integration**, and keep worktrees on
  storage that is large enough and isolated enough for concurrent runs.
- **Run coding engines in controlled environments** with least-privilege repository access,
  network policy, secret injection, usage limits, and logs.
- **Add CI/CD between work review and deployment.** Compose creates and inspects work; it does
  not by itself make a feature safe to ship. Promotion should require tests, code review,
  policy checks, release approval, and production monitoring.
- **Use authenticated, role-based access** for operators and reviewers. Restrict server
  administration, repository registration, workflow publication, and gate decisions according
  to team responsibilities.
- **Scale capacity independently from the UI.** Server capacity limits and queue placement
  govern concurrent workflow runs; the store, repository storage, engine workers, and
  integration services need their own availability and recovery plans.

Deployment and observability evidence is external to the core architecture. Git branch state,
CI outcomes, deployment mapping, service reachability, and runtime telemetry must come from
configured integrations before the app can report real production impact. In the demo, Git
integration is available at branch level, while deployment, test, and service-impact evidence
remain fixtures or **Unknown**.

## 3. Getting started

### Prerequisites

Have Git, Python 3.11+, `uv`, Node.js/npm, this Stedra checkout, and access to one supported
coding engine for real runs. The seeded billing and payments projects use a scripted demo
engine and do not require a model call to show their existing work.

### Start a demo server

Pick one of the two demo servers:

- **From this repository**, the development demo server serves the real API with a scripted
  engine and seeded data (see [the demo server guide](../app/dev/README.md)):

  ```bash
  uv run python app/dev/demo_server.py --sample-data
  ```

- **From the demo kit** (the separate `compose.build.automate.demo` repository, which these
  screenshots come from), which adds the `todo-lite` project for real Copilot-backed runs.
  Install the Copilot CLI and sign in with `copilot login` first, then, from the root of the
  demo kit:

  ```bash
  ./setup.sh
  ./serve.sh
  ```

  Run `setup.sh` once for a fresh demo; skip it when the demo has already been prepared. It
  creates the sample repositories and demo state. `serve.sh` starts the local API and prints
  its URL and port; keep that terminal open.

> **Protect existing work:** Do not run the demo kit's `./reset.sh` just to start the demo. It
> deletes `todo-lite/` and `home/`, including generated work, worktrees, configuration, and run
> history. `setup.sh` also recreates the scripted sample projects and their histories. Back up
> anything you need before resetting or re-seeding.

Both demo servers bind to `127.0.0.1` and need no sign-in. Never expose them to a network; see
the [secure environment architecture](secure-environment.md) for a deployment others can reach.

### Launch the web app

In another terminal, from this repository's `app/` folder:

```bash
cd app
npm install
VITE_COMPOSE_SERVER="http://127.0.0.1:PORT" npm run dev
```

Replace `PORT` with the API port the demo server printed. Open the Vite URL (normally
`http://localhost:5173`). `npm install` is needed only once. If the app already has saved
servers, use **Connect** and add the printed API URL instead of relying on the environment
variable to seed it.

For the desktop app, run `npm run desktop:dev` from the same `app/` directory and connect it to
the printed API URL. See the [desktop and web app guide](app.md) for details; the demo kit's
`WEB.md`, `DESKTOP.md` and `DEMO.md` walk through its demo paths.

### Try a feature

1. Open a project from **Projects**.
2. Choose **New / Import** and the **Create** tab; select Feature or Bug.
3. Describe the outcome in plain language. Answer the agent's questions, then review and confirm
   its proposed title and specification.
4. Choose **Add and start** to begin the run, or **Add only** to keep the item pending.
5. Open the work item to follow its pipeline, review any gate, and inspect its run evidence.

To try a real repository with the CLI instead, initialize it with the engine you have configured
and check the prerequisites before starting a build:

```bash
cd /path/to/your/repository
compose init --engine copilot   # or claude, cursor, codex, antigravity
compose check
compose build "Add a CSV export to the reports page"
```

See the [CLI reference](cli.md) and the [README quick start](../README.md#quick-start) for more,
and the demo kit's `DEMO.md` for a longer end-to-end example.

## 4. Full functionality walkthrough

### Connect to a server and find projects

The Connect screen stores one or more Compose server URLs. Sign-in is configured per server;
the local demo server does not require it. Select a server to see its projects.

![Stedra Connect screen with a local demo server and the add-server form](assets/ai-software-factory/connect.png)

*Connect a browser or desktop client to the Compose server. The URL in this guide's screenshot
has been masked because the demo port is assigned at runtime.*

The Projects page summarizes project and work activity for a date range, then lists projects
and items that need attention. Open a project to see its queue. Search, type filters, status
filters, and the action-needed filter help narrow the list.

![Projects overview showing project cards, server activity, and action-needed items](assets/ai-software-factory/projects.png)

*The cards and counts shown here are seeded demo data. Repository filesystem paths are masked.*

![Project dashboard queue with pending, blocked, buggy, and needs-attention work](assets/ai-software-factory/project-queue.png)

*This queue is from the scripted `billing-engine-v2` sample project; it is not a live payment
service.*

### Create or import work

For a new feature or bug, choose its type, workflow, coding agent, priority, and any supported
pipeline inputs. Describe the idea in the temporary conversation, provide attachments if useful,
and confirm the proposed work item before adding it. **Add only** leaves it pending; **Add and
start** explicitly starts its workflow.

![Create-work screen with Feature or Bug, workflow, coding agent, priority, and checklist options](assets/ai-software-factory/new-work-item.png)

*The create form does not start work until you submit the confirmed item using an add action.*

Alternatively, import items from a connected upstream source. The UI can list Jira, Azure DevOps,
GitHub Issues, and configured web hooks, then let you choose items and how they enter the queue.
In this demo, the issue rows are invented sample data and the screen labels them as **Sample
data**; no external backlog is being queried.

![Upstream import tab with sample Jira issues and provider choices](assets/ai-software-factory/upstream-import.png)

### Establish project context

**Intention & Foundation** is a project-level conversation with the configured agent. Choose
document guidance and whether selected document topics are optional or mandatory, discuss the
project, and inspect the conversation alongside the evolving workspace documents. The agent
updates relevant `.intention/` documents as decisions are made. This session is separate from
feature runs and does not automatically merge or publish its branch.

![Intention and Foundation conversation beside its project document workspace](assets/ai-software-factory/intention-foundation.png)

*This view is from the local demo project. Its conversation is illustrative demo context, not a
production recommendation or review.*

### Review a paused run

The work-item page presents the workflow pipeline and the current step. When a workflow reaches a
human gate, the app shows the requested decision, supporting material, changed files, and the
available responses. Permissions determine who can approve particular gates. A gate can be
rejected where the workflow defines that option; some skill-install gates also let the reviewer
select which skills, if any, to install.

![Work-item page paused at a review-assessment gate with its supporting assessment and decisions](assets/ai-software-factory/review-gate.png)

*The `payments-api` gate and its assessment are scripted demo output. They are not a live bug
assessment.*

### Follow execution, changes, and cost

The work-item detail view brings together:

- the ordered run history and workflow steps;
- step status, activity, and bounded logs;
- changed files and diff counts;
- verification outcomes, where available;
- recorded token usage and reported cost; and
- current Git branch integration checks.

Select a run or step to inspect its evidence. **Completed** describes execution; verification can
still report **Blocked** or **Buggy** when work remains or a check fails. The current-branch panel
is about Git integration for the current branch; it is not a CI, code-review, or behavioral
compatibility assessment. Production impact remains **Unknown** without deployment mapping and
telemetry.

![Completed work-item run with pipeline stages, execution details, changes, and verification evidence](assets/ai-software-factory/run-details.png)

*The displayed `billing-engine-v2` run is scripted. Its cost and test matrix are demo values; the
matrix is explicitly marked **Placeholder**, not a record of tests executed for this work item.*

![Traceability JSON for a work-item run, with local filesystem paths removed](assets/ai-software-factory/run-history-traceability.png)

*Traceability exposes the recorded run events and trace data. This sample record has one captured
run; work items with retries can be inspected by selecting an entry in Run history.*

### Configure workflows and projects

Admins can inspect and publish workflow definitions using the graph preview and YAML editor.
Installed workflows can be configured for feature or bug work in project settings. The built-in
workflow is viewable; publish a copy to customize it. In this app version, **Visual Builder** is
disabled.

![Workflow management showing the graph, YAML, and step inspector](assets/ai-software-factory/workflows.png)

*The sample workflow's local author name is redacted.*

Project settings control the test command, allowed tools, default engine, and feature and bug
workflow choices. Project members and roles determine who can administer settings and approve
gates. Server administrators can also manage server-level capacity and access settings.

![Project repository settings for test command, allowed tools, engine, and workflows](assets/ai-software-factory/project-settings.png)

### Review activity and learn the app

The audit trail records actions such as starting Foundation sessions, creating work items,
starting runs, and deciding gates. Filter by project, person, action, work item, or date, inspect
details, and export CSV. What a user can see depends on their role.

![Audit trail with filters, recorded actions, and CSV export](assets/ai-software-factory/audit.png)

The in-app handbook provides a first-work-item quickstart and topic guides for projects,
Foundation, work items, runs, settings, and troubleshooting.

![In-app documentation handbook with the Getting started guide](assets/ai-software-factory/in-app-documentation.png)

### Desktop and mobile use

The desktop app uses the same screens as the web app in an Electron window. On narrower web
screens, the mobile companion focuses on monitoring, reading Foundation documents, and responding
to gates; project, work-item, and workflow authoring remains on wider screens.

### Demo-data boundaries

Use the local samples to learn the interface, not to infer production behavior:

- `billing-engine-v2` and `payments-api` work-item runs are scripted examples.
- Upstream issue records are made-up fixtures; selecting an upstream provider in this demo does
  not connect to that service.
- The test execution matrix is placeholder data. It is not test output.
- Example cost and token values are recorded demo values, not a bill or forecast for your own
  project.
- Git integration checks cover the current branch and the checks described in the UI. They do
  not establish CI success, deployment impact, or production safety.
- The `todo-lite` project uses the configured Copilot engine for real runs. Verify your engine
  sign-in and review the work item before starting one.
