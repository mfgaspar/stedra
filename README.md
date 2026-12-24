<p align="center"><img src="design/brand/stedra-logo-vectorized.svg" alt="Stedra" width="256" height="248"></p>

# Stedra

<p align="center">From intention to reliable results. <a href="https://mfgaspar.github.io/stedra/">Website</a></p>

Stedra turns an idea into reviewed, tested work with the coding agent you already use: Claude
Code, GitHub Copilot, Cursor, OpenAI Codex or Google Antigravity. You describe the change and
choose where you want a say. Stedra runs the steps in between and records every one.

```bash
sted build "Add a CSV export to the reports page"
```

```mermaid
flowchart LR
  Spec["Feature or bug<br/>becomes a spec"] --> Plan["Plan<br/>and tasks"]
  Plan --> Build["Implement"]
  Build --> Check["Check"]
  Check -->|Work remains| Build
  Check --> Done["Branch or<br/>pull request"]
  Spec -.-> You["You review"]
  Plan -.-> You
  Check -.-> You
  classDef decide fill:#fbe9e3,stroke:#c13a17,color:#0e0e14
  class You decide
```

- **You decide at the gates.** A workflow can pause for your review before it goes on.
- **Checked against the work.** Convergence compares the code with its spec, plan and tasks; code
  review can stop a run for serious findings.
- **A record of each run.** See messages, tool calls, changed files, decisions, tokens and cost.
- **Guidance that carries forward.** The [Intention Foundation](docs/intention.md) turns goals and
  constraints into documents that later work can use.
- **Work stays separate.** Each feature has its own branch and worktree, so runs on different
  features can go in parallel.
- **Your workflow.** Use a built-in one (`automated`, `quick`, `full-cycle`, `bugfix`) or
  [write your own](docs/custom-workflows.md).

## Stedra app

Prefer a screen to a terminal? The web and desktop app shows project queues, live runs, reviews,
changes and audit history, and holds the Intention Foundation conversation. The web app also works
on a phone for following work and answering gates. See the
[Desktop and web app guide](docs/app.md).

## Install

You need Python 3.11+, [uv](https://docs.astral.sh/uv/), git, and one coding agent.

### 1. Sign in to a coding agent

| Agent | Command on your PATH | Sign in |
|---|---|---|
| Claude Code | `claude` | `claude auth login`, or `ANTHROPIC_API_KEY` |
| GitHub Copilot | `copilot` | `copilot login`, or `COPILOT_GITHUB_TOKEN` |
| Cursor | `cursor-agent` | `cursor-agent login` |
| OpenAI Codex | `codex` | `codex login` |
| Google Antigravity | `agy` | `agy login` |

Stedra uses the first one that is ready, in this order. To choose yourself, set a default:

```yaml
# ~/.stedra/config.yml
defaults:
  engine: copilot      # claude, copilot, cursor, codex, antigravity or auto
```

A workflow or a single step can name its own agent and model; that setting wins over the default.
If the one you chose is unavailable, Stedra falls back to a ready one and says so. See
[Engines and models](docs/workflow-reference.md#engines-and-models).

### 2. Install Stedra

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
shell steps run under its `sh`.

<!-- /docs-os -->

Or install it yourself with uv, on any system:

```bash
uv tool install --reinstall /path/to/stedra   # a local checkout (--reinstall picks up changes)
uv tool install git+<repository-url>          # or straight from its git host
```

### 3. Check the setup

`sted` is now on your PATH. Check that everything it needs is there:

```bash
sted check
```

## Quick start

Want to try the workflow without using your own repo? Follow the [Todo Lite demo](app/dev/README.md).

In the repository you want to work on:

```bash
sted init
```

This registers the repository and adds:

- the agent's skills (`.claude/skills/` for Claude Code, `.github/skills/` for Copilot,
  `.agents/skills/` for the others);
- document templates in `.stedra/templates/`;
- a starter constitution, your project's rules, in `.stedra/memory/constitution.md`;
- `.gitignore` entries for Stedra's local folders.

Commit these files so your team gets them too.

### Give the project some guidance (optional)

Open **Intention Foundation** from the project dashboard in the app, describe the project, and
answer the agent's questions. It writes the documents that fit, and later features use the ones you
publish. See [Intention Foundation](docs/intention.md).

### Build a feature

```bash
sted build "Add a CSV export to the reports page" -i allowed_tools="Bash(npm test)"
```

This runs the default `automated` workflow. `allowed_tools` always allows the commands it names;
here, the tests. Claude Code runs in auto mode, so it can run other project commands without asking
and blocks risky ones itself.

Stedra creates feature `001-add-csv-export` with its own branch and worktree under
`~/.stedra/worktrees/`, runs each step there, and prints a line per step.

### Where the work ends up

```mermaid
flowchart TB
  Stops["Run completes"] --> PR{"Pull request opened?"}
  PR -->|Yes| Remote["Review the pull request"]
  PR -->|No| FF{"Can main fast-forward?"}
  FF -->|Yes| Main["Merged into your local main"]
  FF -->|No| Branch["Stays on the branch,<br/>with commands to merge"]
```

Whatever the outcome, Stedra commits the work on the feature branch when the run stops. Then:

- **Pull request.** When GitHub is configured, the workflow's `pull-request` step pushes the branch
  and opens or reuses a pull request.
- **Local merge.** Otherwise a completed run fast-forwards your default branch:

  ```text
  The work is merged into main, in . (branch 001-add-csv-export).
  ```

- **Left on the branch.** If the default branch changed meanwhile, your checkout has files in the
  way, or `features: {merge: false}` is set, Stedra prints what to run:

  ```text
  The work is on branch 001-add-csv-export (1 commit ahead of main).
    Files:   ~/.stedra/worktrees/my-app/001-add-csv-export
    Review:  git -C . diff main...001-add-csv-export
    Merge:   git -C . merge 001-add-csv-export
  ```

### Workflows

`sted build` is a shortcut. Run any workflow by name, for example `quick` (specify, plan, tasks,
implement, converge):

```bash
sted run quick -i spec="Add a CSV export to the reports page" \
  -i allowed_tools="Bash(npm test)"
```

Follow and inspect runs:

```bash
sted status                       # recent runs
sted status <run>                 # each step: status, time, cost, tokens, files, lines
sted trace <run> --step implement # what the engine did
sted trace <run> --full           # all of it: prompts, thinking, whole tool calls and results
sted changes <run>                # files and lines per step
sted cost --by feature            # where the money went
```

`full-cycle` adds review gates for the spec and the plan. When a run reaches one, it pauses for you:

```bash
sted run full-cycle -i spec=@feature.md --detach   # background; prints the run id
sted status <run>                                  # "Waiting at gate review-spec ..."
sted resume <run> --choice approve --detach
```

On a terminal without `--detach`, Stedra asks at the gate instead.

## By hand

Every step is also a skill you can call yourself. The skills work in Claude Code exactly as they do in a workflow, without tracking:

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
| everything the agent did in a step: prompt, thinking, messages, every tool call and result | `~/.stedra/runs/<run>/steps/<exec id>.transcript.jsonl` (`sted trace <run> --full`) |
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
