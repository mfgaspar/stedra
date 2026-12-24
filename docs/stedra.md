# Stedra: an AI software factory

Stedra is a spec-driven software workflow for teams. Its web and desktop app helps teams turn
project intent into shared guidance, then deliver individual features or bug fixes through
reviewable, traceable workflows.

You set the direction and the gates. Agents do the work in between.

## What the factory does

Understanding the project and delivering a feature are separate, so what you settle once is used
many times.

```mermaid
flowchart LR
  Guidance["1. Set project guidance"] --> Describe["2. Describe the work"]
  Describe --> Run["3. Run a workflow"]
  Run --> Review["4. Review and learn"]
  Review -->|Next feature or bug| Describe
  Review -.->|New decisions| Guidance
```

1. **Set project guidance.** Discuss goals and constraints in **Intention & Foundation**. The agent
   writes them down under `.intention/`.
2. **Describe the work.** Add a feature or bug, or import one. The app asks a few questions, then
   proposes a title and specification for you to confirm.
3. **Run a workflow.** Stedra goes through its steps, such as specify, plan, implement and check, on
   a separate Git branch.
4. **Review and learn.** Answer the gates, inspect files and logs, and see what it used and cost.

## What you get

- **You decide where it matters.** Review gates pause a run until someone answers.
- **Work is checked against its intent.** Convergence compares the code with the spec, plan and
  tasks; code review can stop a run for serious findings.
- **Every run leaves a record.** Messages, tool calls, changed files, decisions and audit history.
- **Costs are visible.** Usage and cost are reported per step and run where the agent provides them.
  Claude Code and GitHub Copilot also support spending limits.
- **Guidance carries forward.** Decisions become documents that later work can read.
- **Your choice of agent.** Claude Code, GitHub Copilot, Cursor, OpenAI Codex or Google Antigravity.
- **Safer parallel work.** Each feature has its own branch and worktree.
- **Fits what you have.** Use existing repositories, through the app, CLI or HTTP API.

## Who it is for

- **Developers** who want help turning a short idea into a reviewed specification, plan, tasks,
  implementation, and convergence checks.
- **Tech leads** who own workflow choices, gate decisions, and the quality of project guidance.
- **Project and server administrators** who register repositories, manage roles, set defaults,
  and review activity across projects.
- **Engineering operators** who need a shared view of queued work, blocked runs, activity, and
  reported usage across repositories.

It works best when a team makes its expectations explicit and reviews the evidence. It is not a
substitute for maintainers, required tests, security review, release
controls, or production observability.

## Architecture

The web and desktop apps use one React client. They connect to a Stedra server; the server runs
workflows against registered repositories on the server host and persists project and run
records in the Stedra store. The CLI and API are other entry points to the same Stedra
capabilities.

```mermaid
flowchart LR
    Person[Builder or operator] --> Web[Stedra web app]
    Person --> Desktop[Stedra desktop app]
    Web -->|HTTP API and live events| Server[Stedra server]
    Desktop -->|HTTP API and live events| Server
    CLI[Stedra CLI] --> Engine[sted workflow engine]
    Server --> Engine
    Engine --> Store[(Stedra store)]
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
  conversations, run review, settings, and audit. On a phone, the web app is a companion for
  following work and answering gates.
- **Stedra server and store:** the API that the app connects to. It coordinates workflow
  execution and retains records used by the app. A server may manage more than one repository.
- **Workflow engine and coding agent:** Stedra runs the selected workflow and invokes the
  configured coding engine (Claude Code, GitHub Copilot, Cursor, OpenAI Codex or Google
  Antigravity) for applicable steps. The Foundation
  conversation is a separate, resumable agent session rather than a feature-run pipeline.
- **Git workspaces:** feature work uses a branch and worktree. Foundation sessions also use an
  isolated branch, merged only when someone chooses **Publish to main**. A completed feature is
  merged into the local default branch, or pushed as a pull request when the workflow has that step
  and GitHub is configured.
- **Optional connections:** backlog import, GitHub actions, and deployment/telemetry evidence
  depend on real configuration. A Stedra server may use an authenticated provider CLI session
  on its own host before falling back to server environment secrets; it never receives CLI
  credentials from the browser or desktop app.

## On your computer or for a team

- **On your computer,** everything runs in one place: the server listens only to that computer and
  there is no sign-in.
- **For a team,** one server holds the shared projects and people sign in. See
  [Deploying the server](deploy.md), and the [secure environment architecture](secure-environment.md)
  before other machines can reach it.

Stedra creates and checks work; it does not decide that a feature is safe to ship. Keep your tests,
code review, release approval and monitoring.
