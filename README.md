<p align="center"><img src="design/brand/stedra-logo-vectorized.svg" alt="Stedra" width="256" height="248"></p>

# Stedra

From intention to reliable results.

[Website](https://mfgaspar.github.io/stedra/)

A spec-driven software factory for coding engines: Claude Code, GitHub Copilot, Cursor,
OpenAI Codex and Google Antigravity. Use the
Intention Foundation in the Stedra app to create project guidance in `.intention/`,
then use `sted build` to deliver work. The session is a shared SDK conversation; it creates
and updates relevant documents incrementally rather than requiring a fixed document set.

1. **Intention Foundation.** Start with a project intention, choose document guidance,
   discuss the project with the configured coding agent, and inspect documents in the side panel.
2. **`sted build`: delivery.** You describe a feature in a sentence; Stedra has the
   engine specify, plan, break down and implement it on its own branch and worktree, inside
   the committed project guidance when available.

```bash
sted build "Add a CSV export to the reports page"
```

Each workflow step's actions, cost, tokens and changed files are recorded. Use the app or HTTP
API for Foundation conversations, and the CLI or API for feature workflows. See
[Intention Foundation](docs/intention.md).

- **Human control at decision points:** workflows can pause at review gates for your decision.
- **Checked against the work:** convergence checks the implementation against its spec, plan and
  tasks; configured code review can stop a run for serious findings.
- **A record of each run:** inspect messages, tool calls, results, changed files, gate decisions,
  and audit history.
- **Visible, controllable costs:** track reported usage and cost across steps and runs; Claude
  Code and GitHub Copilot also support spending limits.
- **Project guidance that carries forward:** use Intention Foundation to turn goals and
  constraints into documents agents can use on later work.
- **Your choice of coding agent:** use Claude Code, GitHub Copilot, Cursor, OpenAI Codex or
  Google Antigravity with the same workflows.
- **Skills** for Claude Code: `/stedra-specify`, `/stedra-clarify`, `/stedra-plan`,
  `/stedra-tasks`, `/stedra-analyze`, `/stedra-checklist`, `/stedra-implement`,
  `/stedra-converge`, `/stedra-bug-assess`, `/stedra-bug-fix`, `/stedra-bug-test`,
  `/stedra-find-skills` (search and install other agent skills, with
  `npx skills`; adapted from vercel-labs/skills, MIT),
  `/stedra-constitution`, and `/stedra`, which operates Stedra itself.
- **Intention Foundation skill**: guides the configured SDK agent to ask focused questions
  and incrementally create or update relevant project documents in `.intention/`. See
  [Intention Foundation](docs/intention.md).
- **Workflows**, the engine underneath, chain skills with shell steps, review gates, question
  steps, loops, branches and hooks. `automated` (what `sted build` runs), `quick`,
  `full-cycle` and `bugfix` are built in, and you can write your own.
- **Change tracking** per step, run, feature, repo, day or user, hooks included.
- **OpenTelemetry export** (optional, off by default): one trace per run with a span per step,
  plus cost and token metrics, over OTLP. See [OpenTelemetry](docs/cli.md#opentelemetry).
- **One worktree and branch per feature**; runs on different features run in parallel.
- **One store, many repos**: register local clones or clone from a git URL.

## Stedra app

The Stedra app is a web and desktop interface for managing project workflows. It connects to a
Stedra server and brings together project and work-item queues, live run progress, plan and gate
review, Foundation conversations, change inspection, and audit history. Teams can also manage
project settings and shared workflows. The responsive web app supports monitoring work and
reviewing gates on mobile; authoring workflows and work items is available on wider screens.
See the [Desktop and web app guide](docs/app.md) for screens, sign-in, and setup.

## Install

You need Python 3.11+, [uv](https://docs.astral.sh/uv/), git, and one coding engine.
By default, Stedra discovers ready engines and selects one automatically; Claude Code is
first in its preference order, followed by Copilot, Cursor, Codex and Antigravity. Sign in
to Claude Code with `claude auth login` or set `ANTHROPIC_API_KEY`.
Stedra invokes `claude` from your PATH
(`claude -p --output-format stream-json`), or the copy bundled with the Claude Agent SDK
when there is none. To drive Claude Code through the SDK instead, set
`engines.claude.transport: sdk` in `~/.stedra/config.yml`.

To run on GitHub Copilot instead, install the Copilot CLI (`copilot` on your PATH), sign in
(`copilot login`, or set `COPILOT_GITHUB_TOKEN`) and set the default engine:

```yaml
# ~/.stedra/config.yml
defaults:
  engine: copilot
```

Cursor (`cursor`), OpenAI Codex (`codex`) and Google Antigravity (`antigravity`) work the
same way: install the CLI (`cursor-agent`, `codex` or `agy` on your PATH), sign in
(`cursor-agent login`, `codex login`, `agy login`) and set `engine:` to its name. See
[Engines and models](docs/workflow-reference.md#engines-and-models) for what each one does
differently.

The same skills and workflows run on every engine. **Switching engines**: the most specific
setting wins, in this order: `engine:` on a step, `engine:` on the workflow, then
`defaults.engine` in the config (`auto` when none is set). `model` also defaults to `auto`,
which lets the selected engine choose its model. A selected engine that is unavailable falls
back to the first ready engine in the preference order; a model that cannot be verified falls
back to engine-selected model choice. Stedra reports these fallbacks visibly. `sted init` and
`sted check` also take `--engine`; `sted build` and `sted run` don't, so to switch
one build, change the config or the workflow. The foreground CLI prints
`⚙ Engine: <engine> (<model>)` when a step first uses an engine and whenever it changes.
The server scans before scheduling work and refreshes every 300 seconds by default; standalone
CLI runs scan once per process. An explicit `sted init --engine` or `sted check --engine` is
checked as named and is not silently replaced.
See [Engines and models](docs/workflow-reference.md#engines-and-models)
for what differs.

From a checkout, the install scripts set everything up: they check git, install
[uv](https://docs.astral.sh/uv/) if it is missing (asking first; `--yes`/`-Yes` skips
the question), install Stedra with the Python it needs, and run `sted check`.

<!-- docs-os:linux,macos -->

```bash
./install.sh                                  # Linux and macOS
./install.sh --source <path|git-url>          # install another checkout or a git URL
```

<!-- /docs-os -->

<!-- docs-os:windows -->

```powershell
.\install.ps1                                 # Windows (PowerShell)
.\install.ps1 -Source <path|git-url>
```

On Windows, install [Git for Windows](https://git-scm.com/download/win) first: workflow
shell steps run under its `sh`. Or install by hand with uv:

```bash
uv tool install --reinstall /path/to/stedra   # a local checkout (--reinstall picks up changes)
uv tool install git+<repository-url>    # or straight from its git host
```

<!-- /docs-os -->

This puts `sted` on your PATH. Check the prerequisites:

```bash
sted check
```

## Quick start

Want to try the workflow without using your own repo? Follow the [Todo Lite demo](app/dev/README.md).

In the repository you want to work on:

```bash
sted init
```

This installs skills for the configured engine: `.claude/skills/` for Claude Code or
`.github/skills/` for Copilot. It also installs the templates into
`.stedra/templates/stedra/` and `.stedra/templates/intention/`, a starter constitution into
`.stedra/memory/constitution.md`, adds Stedra's local folders to `.gitignore` and registers
the repo. Commit those files so your team gets the skills.

### 1. Intention Foundation

Open **Intention Foundation** from the project dashboard. Start with the project's intention,
choose Lean, Minimum, Shipped defaults, or All as document guidance, and discuss what the
project needs with the configured coding agent. The conversation and live
document preview are shown together. Presets are references, not checklists; the agent selects
the documents that fit the project. See [Intention Foundation](docs/intention.md).

### 3. Delivery: sted build

```bash
sted build "Add a CSV export to the reports page" -i allowed_tools="Bash(npm test)"
```

This runs the default `automated` workflow on a new feature. Relevant committed `.intention/`
documents can be supplied as context to feature work. See [Intention Foundation](docs/intention.md).

### Workflows

Run any workflow directly, for example `quick` (specify → plan → tasks → implement →
converge):

```bash
sted run quick -i spec="Add a CSV export to the reports page" \
  -i allowed_tools="Bash(npm test)"
```

Stedra creates feature `001-add-csv-export` with its own branch and worktree under
`~/.stedra/worktrees/`, then runs each step there, printing a line per step. When the run
stops (completed, paused, failed or aborted) Stedra commits the worktree on the feature
branch. When it completes, Stedra also fast-forwards your default branch to it, so the
work is in your repo's folder:

```text
The work is merged into main, in . (branch 001-add-csv-export).
```

When it can't fast-forward (the default branch changed meanwhile, or your checkout has
files in the way), or with `features: {merge: false}` in the config, it prints where the
work is, with the commands to review and merge it:

```text
The work is on branch 001-add-csv-export (1 commit ahead of main).
  Files:   ~/.stedra/worktrees/my-app/001-add-csv-export
  Review:  git -C . diff main...001-add-csv-export
  Merge:   git -C . merge 001-add-csv-export
```

Stedra can push when a workflow's `pull-request` step runs. When GitHub is configured,
the step commits and pushes the feature branch and opens or reuses a pull request;
without that step, the workflow follows its normal local-merge behavior.

Stedra runs Claude Code in auto mode, so implement can run your project's commands
(tests, builds) without asking, and Claude Code blocks risky actions itself.
`allowed_tools` always allows the commands it names (here, the tests), whatever the mode.

Follow and inspect runs:

```bash
sted status                       # recent runs
sted status <run>                 # each step: status, time, cost, tokens, files, lines
sted trace <run> --step implement # what the engine did
sted trace <run> --full           # all of it: prompts, thinking, whole tool calls and results
sted changes <run>                # files and lines per step
sted cost --by feature            # where the money went
```

`full-cycle` adds review gates. When a run reaches one, it pauses:

```bash
sted run full-cycle -i spec=@feature.md --detach   # background; prints the run id
sted status <run>                                  # "Waiting at gate review-spec ..."
sted resume <run> --choice approve --detach
```

On a terminal without `--detach`, Stedra asks at the gate instead.

## By hand

The skills work in Claude Code exactly as they do in a workflow, without tracking:

```text
/stedra-specify Add a CSV export to the reports page
/stedra-plan React frontend, existing Express API
/stedra-tasks
/stedra-implement
/stedra-converge        # appends what is still missing to tasks.md; implement again
```

`/stedra-specify` creates the numbered branch and `specs/NNN-name/` folder in your current
checkout. Or ask Claude Code to "run the quick Stedra workflow for …": the `sted`
skill starts and follows runs for you, and leaves gate decisions to you.

## HTTP API

```bash
sted serve                        # http://127.0.0.1:8765, docs at /docs
curl -X POST localhost:8765/repos/myrepo/grill/sessions \
  -H 'content-type: application/json' \
  -d '{"intention": "A word count tool for writers", "preset": "shipped-defaults"}'
curl localhost:8765/repos/myrepo/grill | jq '.session'
curl -X POST localhost:8765/repos/myrepo/builds \
  -H 'content-type: application/json' -d '{"spec": "Add a CSV export"}'
```

Feature workflows started through the API and CLI share one store. Grill sessions use the
`/repos/{repo}/grill` routes; see the [HTTP API](docs/api.md).

## Documentation

- [CLI reference](docs/cli.md)
- [HTTP API](docs/api.md)
- [Desktop and web app](docs/app.md): screens, running and packaging it, servers and sign-in
- [Todo Lite demo](app/dev/README.md): try Stedra with the CLI, desktop app or web app
- [Deploying the server](docs/deploy.md): Docker Compose, Kubernetes and Helm
- [Secure environment architecture](docs/secure-environment.md): isolated server and agent
  zones, Tailscale-only access, sign-in and the rollout plan
- [Stedra: an AI software factory](docs/stedra.md): what it is, architecture and a
  screenshot walkthrough
- [Writing workflows and hooks](docs/custom-workflows.md)
- [Workflow reference](docs/workflow-reference.md): every field and behavior
- [Intention Foundation](docs/intention.md): Grill sessions, document guidance, and the live document panel
## Where things are kept

| what | where |
|---|---|
| database: which runs, steps and hooks exist, their status, timing, tokens, cost and change totals (no logs) | `~/.stedra/stedra.db` |
| per run: definition, inputs, state, event log, step records | `~/.stedra/runs/<run>/` |
| everything Claude did in a step: prompt, thinking, messages, every tool call and result | `~/.stedra/runs/<run>/steps/<exec id>.transcript.jsonl` (`sted trace <run> --full`) |
| what each step did (`steps/<exec id>.actions.jsonl`) and which files it changed (`steps/<exec id>.changes.jsonl`) | `~/.stedra/runs/<run>/steps/` (`sted trace`, `sted changes`) |
| feature worktrees | `~/.stedra/worktrees/<repo>/<feature>/` |
| Intention Foundation worktrees | `~/.stedra/worktrees/<repo>/grill/<session-id>/` |
| repos cloned from URLs | `~/.stedra/repos/` |
| settings | `~/.stedra/config.yml` |

Set `STEDRA_HOME` to use another folder. Stedra never deletes worktrees; run history
stays queryable after you remove one.

The database holds only what you need to find and compare runs: ids, status, timing,
tokens, cost and change totals. Everything detailed (actions, changed files, transcripts,
events) is in the run folder, so a run is traced from its id: `~/.stedra/runs/<run id>/`.
Detail files are read and written through one storage interface, so they can move to blob
storage later. The database is SQLite by default; `STEDRA_DATABASE_URL=<scheme>://…`
selects another registered backend (only `sqlite` ships today).

## Development

```bash
uv sync
uv run pytest                 # unit tests (fake engine; no network)
uv run pytest -m live         # live tests on Claude Code (spends a few cents)
uv run ruff check && uv run ruff format --check && uv run mypy
```
