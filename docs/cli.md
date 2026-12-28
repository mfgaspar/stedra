# CLI reference

Every command that reports something takes `--json` and prints a stable JSON shape (the
same as the [HTTP API](api.md)). `--repo` defaults to the registered repo containing the
current directory. `sted <command> --help` shows the same options.

## Setup

Before running workflows, the project must be a Git repository. If it is new, run `git init`; if
it already exists remotely, clone it locally. From that local checkout (or by passing its path
with `--path`) run `sted --help` to see the available commands, followed by `sted init`. The
server does not need to be running.
`sted init` prepares and registers the local checkout; it does not create a GitHub repository or
commit the files it adds. Then use `sted check` as a separate step to verify the setup.

| command | what it does |
|---|---|
| `sted init [--engine claude\|copilot\|cursor\|codex\|antigravity] [--path .]` | install skills and templates (`.claude/skills/` for Claude Code, `.github/skills/` for Copilot, `.agents/skills/` for Cursor, Codex and Antigravity), add a starter constitution and `.gitignore` entries, register the repo. Safe to run again; commits nothing |
| `sted check [--engine claude\|copilot\|cursor\|codex\|antigravity]` | check git, the engine (installed; for every engine but Copilot also signed in) and the current repo; without `--engine`, shows all engines and only the effective engine affects the exit status; exits 1 if something required is missing, with how to fix it |

## Repos

| command | what it does |
|---|---|
| `sted repo add <path\|url> [--name n]` | register a local clone, or clone a git URL into `~/.stedra/repos/` |
| `sted repo list` | registered repos |
| `sted repo remove <repo> [--force] [--delete-clone]` | unregister (`--force` if it has runs; `--delete-clone` only for repos Stedra cloned) |

## Features

Used by the skills; also handy by hand. Outside a workflow run, a feature is a numbered
branch plus `specs/NNN-name/` in your current checkout.

| command | what it does |
|---|---|
| `sted feature new <description> [--name short] [--no-switch]` | create the next numbered branch and specs folder (inside a run: returns the run's feature) |
| `sted feature paths` | paths of the current feature (from `STEDRA_FEATURE` or the branch) |
| `sted feature list` | features found in branches and specs folders |
| `sted feature show <feature>` | a feature's paths and which spec files exist |

## Workflows

| command | what it does |
|---|---|
| `sted workflow list` | built-in workflows, yours in `$STEDRA_HOME/workflows/`, and the repo's in `.stedra/workflows/` (repo shadows user, user shadows built-in) |
| `sted workflow info <id\|path>` | inputs, steps and the hooks that will run, tracking included |
| `sted workflow validate <path>` | check a workflow without running it |
| `sted workflow add <folder\|file\|url> [--force] [--user]` | install into `.stedra/workflows/<id>/`, or `$STEDRA_HOME/workflows/<id>/` with `--user` (works outside a repo) |
| `sted workflow remove <id> [--user]` | remove an installed workflow |

## Runs

```bash
sted run [workflow|path] [-i name=value ...] [--feature NNN-name] [--repo r]
            [--detach] [--interactive/--no-interactive] [-v]
sted status [<run>] [--status s] [--feature f] [--repo r] [-n 20]
sted resume <run> [--choice option] [-i name=value ...] [--detach] [-v]
sted abort <run>
```

How a run moves, and the commands that move it:

```mermaid
stateDiagram-v2
  direction LR
  [*] --> Running: sted run
  Running --> Paused: gate or questions
  Running --> Failed: step fails
  Running --> Completed
  Running --> Aborted: sted abort
  Paused --> Running: sted resume --choice
  Failed --> Running: sted resume
```

### Inputs and features

- `-i name=value` sets an input; repeat it. `-i name=@file` reads the value from a file.
- Without `--feature`, a run creates a new feature (named from `feature_name` or the first
  required text input) with its own branch and worktree. Only one run at a time per feature.
- Feature runs use relevant committed `.intention/` documents as context when available.

### Foreground and background

In the foreground, a run prints one line per finished step with its files, time and cost, then the
run's totals:

```text
✓ Draft the documents   7 files · 1m12s · $0.03
```

- On a terminal, a live line shows the running step. Its cost is an estimate (`~$0.12`) until the
  step ends, because Claude reports cost only then. The terminal also asks for missing inputs and
  gate decisions; `--no-interactive` pauses at gates instead.
- `-v` adds every step, each file written (`✎ <path>`), the model's commentary (`» …`) and other
  tool calls (`· Read docs/a.md`). Without it, `quiet` steps and steps that only arrange others
  (`if`, `do-while`…) appear only when they fail.
- `⚙ Engine: copilot (gpt-5)` names the agent and model at first use and at every change.
- `--detach` runs in a background process and returns the run id at once. Its output goes to
  `~/.stedra/runs/<run>/process.log`. `--json` and `--detach` print no progress.

### Pause, resume and stop

- `resume` continues a paused or failed run. Completed steps are not run again; the failed or
  paused step starts over. `--choice` answers the gate it waits at.
- `abort` stops a running run at its next engine event, or ends a paused or failed one. An aborted
  run cannot be resumed.
- A run whose process died is marked failed the next time Stedra looks, and can be resumed.

| Exit code of `run` and `resume` | Meaning |
|---|---|
| 0 | completed, or detached |
| 1 | failed or aborted |
| 3 | paused at a gate |

### Where completed work goes

```mermaid
flowchart TB
  Stop["Run stops"] --> Commit["Commit on the feature branch"]
  Commit --> Done{"Completed?"}
  Done -->|No| Wait["Resume later"]
  Done -->|Yes| PR{"Pull request open?"}
  PR -->|Yes| Review["Review on GitHub"]
  PR -->|No| FF{"Can fast-forward?"}
  FF -->|Yes| Main["Default branch updated"]
  FF -->|No| Print["Prints the commands to merge"]
```

- **Commit.** Whatever the outcome, Stedra commits the worktree on the feature branch
  (`<feature>: <workflow name>`, with the state when it didn't complete). Files ignored by git and
  the engines' own files stay out.
- **Pull request.** The last step of the built-in feature and bug workflows pushes to GitHub and
  opens a pull request when `origin` is a GitHub remote and `gh` is authenticated. An open pull
  request replaces the local merge. Nothing else pushes.
- **Local merge.** A completed run only ever fast-forwards the default branch. If that branch moved,
  or your checkout has files the merge would overwrite, nothing is merged; Stedra prints the reason
  and the `git diff` and `git merge` commands. Turn merging off with `features: {merge: false}`.
- **Failures.** A failed commit or merge at the end does not change the run's outcome. A failed push
  or pull request fails its step.

### Notifications

Stedra sends a desktop notification when a run waits for answers or a gate decision, completes or
fails: in the foreground, detached or through the API.

<!-- docs-os:macos -->

On macOS, notifications are sent by the Stedra desktop app; install and launch it once, then
allow Stedra under System Settings > Notifications.

<!-- /docs-os -->

<!-- docs-os:linux -->

Linux uses `notify-send`.

<!-- /docs-os -->

<!-- docs-os:windows -->

Windows uses a PowerShell toast.

<!-- /docs-os -->

`sted init` prints the system settings guidance the first time. Turn notifications off with
`notifications: {enabled: false}` in the config, or `STEDRA_NOTIFY=0`.

## Intention Foundation and build

Intention Foundation documents are created and updated in the app's Grill session, not through
CLI commands. The CLI starts and manages feature workflows; `sted build` is the shortcut
for creating a feature with the default workflow. See [Intention Foundation](intention.md) and
the [Grill API](api.md#intention-foundation-grill).

| command | what it does |
|---|---|
| `sted build DESCRIPTION` | run the default workflow (or `--workflow`) on a new feature (or `--feature`) with DESCRIPTION as its spec. `-i` sets other inputs, as in `sted run`. `--auto-approve` (`-y`) takes `approve` (or `install`, as at the skills gate) at every gate that has a `reject` option, printing `✓ auto-approved: <gate message> → <choice>` for each, and says yes to hook confirmations. Question steps that require a person's decision still wait for their answer |

## Skills by hand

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

## Reports

```bash
sted trace <run> [--step id] [--full]
sted changes <run> [--step id]
sted cost [--run r | --feature f | --repo r | --all] [--by step|run|feature|repo|day|user]
             [--since 2026-11-01] [--until 2026-12-01]
```

`--by user` groups by who started the run: the git user name, else the OS user, recorded
when the run is created. A run started before that was recorded shows as `unknown`.

- `trace`: each step's messages, tool calls and results (from
  `steps/<exec id>.actions.jsonl`), with each hook's own actions under
  it, cut to one line each, and the path of each engine step's transcript. `--full` reads the
  transcripts instead: the prompt Stedra sent, the session (id, model, permission mode,
  Claude Code version), the model's thinking and messages, every tool call with its whole
  input and result (subagents marked `↳`), permission refusals and the final result. With
  `--json`, `--full` adds each transcript's entries under `transcript_entries`. The built-in
  tracking hooks show only in `--json`.
- **Transcripts**: every engine execution (step or hook) keeps its whole session in
  `~/.stedra/runs/<run>/steps/<exec id>.transcript.jsonl`. The first line (`stedra_task`)
  is what Stedra asked: prompt, folder, permission mode, allowed tools and, for the `cli`
  transport, the command line. Every line after it is Claude Code's `stream-json` output,
  exactly as printed (the `sdk` transport writes its messages in the same shape), and a
  last `stedra_stderr` line holds what Claude Code wrote to stderr. Lines are written as
  they arrive, so an aborted or killed step keeps what it did. Stedra never deletes them.
- `changes`: files and lines per step, counting everything in the step's window (its hooks
  too); `--json` also breaks out what each hook changed. Read from
  `~/.stedra/runs/<run>/steps/<exec id>.changes.jsonl`.
- `cost`: cost, tokens (input, output, cache read, cache write), files and lines, grouped.
  Defaults to the current repo and `--by run` (or `--by step` with `--run`). Files and lines
  are summed from each step's own totals, so a file changed by two steps counts in both.
  Called workflows count toward the run that called
  them.

## Server

```bash
sted serve [--host 127.0.0.1] [--port 8765] [--log-level info] [--sample-data]
```

`--sample-data` serves a placeholder test matrix for completed items (see
[api.md](api.md#dashboard-and-sample-test-matrix)); it does not provide sample backlog issues.
Also `server.sample_data:
true` or `STEDRA_SAMPLE_DATA=1`. Off by default.

`--log-level` is passed to Uvicorn; it accepts `critical`, `error`, `warning`, `info`, `debug`,
or `trace` and defaults to `info`. Use `sted serve --log-level debug` to include debug-level
server logs.

See [api.md](api.md). Set `server.token` in `~/.stedra/config.yml` (or
`STEDRA_API_TOKEN`) before binding to anything but localhost.

### Project backlog connections

There is no CLI command for managing backlog providers. An Admin or project Superuser adds and
maintains Jira, Azure DevOps, GitHub Issues or webhook connections in Project settings →
Integrations, or through the project integration API described in
[api.md](api.md#project-backlog-integrations). Each project-owned connection belongs to one
project. The `secret_env` field contains only an environment-variable name; set the corresponding
secret in the Stedra server process environment. Names must start with `STEDRA_INTEGRATION_`.
References with an older prefix are not migrated and are rejected; update
each connection's `secret_env` name and the matching server environment variable manually.
On the server host, GitHub `gh`, Atlassian `acli`, or Azure `az` CLI authentication is preferred
when available; otherwise Jira, Azure DevOps and GitHub use `secret_env`. A desktop CLI login is
not sent to a remote server. Jira's account email is only required when falling back to an API
token. Webhook authentication remains optional.

On a server with sign-in or a token, a project may use only what the server's operator lists for it
under `credentials.integrations` in `config.yml`: the `secret_env` names, and the repositories or
projects that the server's own CLI sign-in may read for it. Anything else is refused, so an existing
connection shows as incomplete until it is listed. A server with neither has a single user and needs
no list.

 Settings never return credential values. Jira
accepts an optional bounded JQL condition, Azure DevOps
an optional bounded condition within its project-scoped WIQL query, and GitHub supports open
(default), closed or all issue states.

Only complete connections appear as backlog sources or can be imported. The cloud adapters are
read-only, use Jira Cloud `*.atlassian.net`, Azure DevOps `dev.azure.com` or `*.visualstudio.com`,
and GitHub `api.github.com`, and return at most 500 issues (GitHub pull requests are excluded).
Webhook URLs must use HTTPS and resolve to public addresses; redirects are not followed and
responses are limited to 5 MiB and 500 items.

`server.backlog_hooks` is retired and causes startup to fail. Remove the old global setting and
recreate each hook under the project that owns its backlog. See the API guide for provider
configuration fields and legacy-hook migration details.

## Configuration

`~/.stedra/config.yml` (or `$STEDRA_HOME/config.yml`), all optional:

```yaml
defaults:
  engine: auto               # choose a ready engine; every step without its own or its workflow's `engine`
  model: auto                # let the selected engine choose unless a workflow or step names a model
  workflow: automated        # what sted run and sted build start when none is named
agent_discovery:
  refresh_interval_seconds: 300 # positive number of seconds
features:
  merge: true                # a completed feature run fast-forwards the default branch to it
notifications:
  enabled: true              # desktop notifications (STEDRA_NOTIFY=0 also turns them off)
telemetry:
  enabled: false             # export runs as OpenTelemetry traces and metrics (see below)
  service_name: stedra
server:
  name: Stedra               # what GET /server calls this server
  host: 127.0.0.1
  port: 8765
  token: null
  cors_origins: []           # browser origins allowed to call the API
  capacity: null             # starting capacity (1-50, null: 3); PUT /server/settings wins
  sample_data: false         # placeholder test matrix only (--sample-data, STEDRA_SAMPLE_DATA)
auth:                        # sign-in through Dex; see api.md (no issuer: as without it)
  issuer: null
  client_ids: []
  public_client_id: stedra-desktop
  admin_groups: []
  groups_claim: groups
engines:                     # default engine_options per engine
  claude:
    transport: cli           # cli (claude -p, stream-json) or sdk (Claude Agent SDK)
  copilot:
    permission_mode: allow-tools  # allow-tools (default), allow-all, assisted or rules
limits:
  default_run_cost_usd: 50   # cap of a run whose workflow sets no limits.max_cost_usd; null: none
  max_run_cost_usd: 200      # the most a workflow's own cap can allow; null: any amount
credentials:                 # what workflows and projects may use of the server's credentials
  webhook_tokens:            # variables a webhook step may send, each with its allowed hosts
    STEDRA_WEBHOOK_TOKEN: [hooks.example.com]
  integrations:              # per project name; see "Project backlog connections"
    shop:
      secrets: [STEDRA_INTEGRATION_SHOP_JIRA]
      cli: ["github:acme/shop", "jira:acme.atlassian.net/SHOP", "azure_devops:acme/Shop"]
```

A run that reaches its cost cap fails; raise the cap and resume it. Cursor, Codex and Antigravity
report no cost, so no cap can stop them.

`engine: auto` selects the first ready engine in this order: Claude, Copilot, Cursor, Codex,
Antigravity. `model: auto` omits a model argument and lets that engine choose. An explicitly
configured unavailable engine falls back to the first ready engine; an unavailable or unverified
explicit model falls back to `auto`. Stedra prints a visible notice when an engine or model falls
back. The server scans before scheduling work, then refreshes at the configured interval
(`agent_discovery.refresh_interval_seconds`, default `300` seconds). Standalone `sted run` and
`sted build` processes scan once and do not keep a periodic refresh task. An explicit
`sted init --engine` or `sted check --engine` is checked as named and is not silently replaced.

Inside a run, steps and hooks see `STEDRA_RUN_ID`, `STEDRA_REPO`, `STEDRA_SCOPE`
(`feature` or `repo`), `STEDRA_FEATURE` (feature runs only) and
`STEDRA_WORKFLOW_DIR`.

They do **not** inherit the rest of the server's (or your shell's) environment. Shell steps and
hooks get what build tools need: `PATH`, `HOME`, locale, proxy and certificate settings, git
identity, and the usual toolchain folders (`JAVA_HOME`, `NVM_DIR`, `VIRTUAL_ENV`…). An engine also
gets its own sign-in and settings (`ANTHROPIC_*` and `CLAUDE_*` for Claude, `COPILOT_*` and `GH_*`
for Copilot, and so on), never another engine's. To pass more, such as a package registry token or
`SSH_AUTH_SOCK`, name the variables in the server's or your shell's environment:

```sh
export STEDRA_ENV_PASSTHROUGH=NPM_TOKEN,SSH_AUTH_SOCK
```

Every workflow of every project can then read them. `STEDRA_API_TOKEN` and
`STEDRA_INTEGRATION_*` are never passed on, even when listed.

Stedra's own `git` and `gh` commands get this environment too, with the `GIT_*` and SSH agent
variables, because a repository's hooks run inside them. `GH_TOKEN` is added only to clone, push
and open pull requests; a push with it skips the repository's `pre-push` hook, which a run could
have written. A repository that uses Git LFS therefore needs a git credential of its own (not
`GH_TOKEN`) for its objects to be pushed.

### OpenTelemetry

Set `telemetry: {enabled: true}` and install the extra (`pip install 'stedra[otel]'`) to
export runs over OTLP/HTTP. Where they go is set by the standard environment variables
(`OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_EXPORTER_OTLP_HEADERS`…). With the SDK missing,
Stedra logs a warning and exports nothing.

- **Traces**: one trace per root run (child `workflow` steps nest under their parent). Spans
  are `run <workflow>` and `<type> <step id>`, written when they end with their recorded start
  and end, so a run that paused at a gate and resumed later (even in another process) is one
  trace, and a step that waited at a gate is one span covering the wait. Attributes:
  `stedra.run_id`, `stedra.workflow`, `stedra.step_id`, `stedra.step_type`,
  `stedra.status`, `stedra.cost_usd`, `gen_ai.system` (the engine), `gen_ai.request.model`,
  `gen_ai.usage.*_tokens` and `enduser.id` (who started the run). Failed and aborted steps
  and runs have error status. Hooks are not exported yet.
- **Metrics**: counters `stedra.cost` (USD), `stedra.tokens` (by `gen_ai.token.type`),
  `stedra.steps` and `stedra.runs`, by workflow, repo, engine, model and user.
- Prompts, tool calls and file contents are never exported.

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
