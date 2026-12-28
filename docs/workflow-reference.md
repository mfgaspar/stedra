# Workflow reference

A **workflow** is a versioned list of steps that Stedra runs against one feature of one
repo. This page is the authoritative description of the format and its behavior.

- [Where workflows live](#where-workflows-live)
- [YAML specification at a glance](#yaml-specification-at-a-glance)
- [Editing and publishing in Stedra](#editing-and-publishing-in-stedra)
- [File layout](#file-layout)
- [Inputs](#inputs)
- [Steps](#steps) and [step types](#step-types)
- [Outputs of steps](#step-outputs)
- [Hooks](#hooks)
- [Tracking](#tracking)
- [Limits](#limits)
- [Engines and models](#engines-and-models)
- [Expressions](#expressions)
- [Errors, pausing and resuming](#errors-pausing-and-resuming)

CLI examples that run workflows assume the target repository has been initialized. Run
`sted init` from its local clone first; see the [CLI setup guide](cli.md#setup). This prepares
the checkout but does not create a remote GitHub repository.

## Where workflows live

| Source | Location | Notes |
|---|---|---|
| built-in | shipped with Stedra | `automated` (the default), `full-cycle`, `quick`, `bugfix`, `automated-retry`, `bugfix-retry` |
| repo | `.stedra/workflows/<id>/workflow.yml` | installed with `sted workflow add`; shadows a user or built-in workflow with the same id |
| user | `$STEDRA_HOME/workflows/<id>/workflow.yml` (default `~/.stedra/workflows/`) | installed with `sted workflow add --user`; available in every repo; shadows a built-in with the same id |
| file | any path passed to `sted run` | e.g. `sted run ./my-flow.yml` |

An id is looked up in the repo, then your user folder, then the built-ins. Workflows
outside the built-ins cannot use `type: fidelity` or `type: conversation` steps.

A workflow folder can contain companion files (scripts, prompts, README). Its path is
available to steps as `context.workflow_dir`. A run keeps a copy of the definition it
started with, so editing a workflow never changes a run in progress.

```bash
sted workflow list
sted workflow info full-cycle
sted workflow validate ./my-flow.yml
sted workflow add ./my-flow/          # or a file, or an https:// URL of a YAML file
sted workflow add --user ./my-flow/   # into ~/.stedra/workflows/, for every repo
sted workflow remove my-flow          # --user to remove your own copy
```

## YAML specification at a glance

The root is a YAML mapping. Only `workflow` and a non-empty `steps` list are required;
`schema_version` defaults to `"1.0"`. Unknown fields, including misspelled step fields,
are rejected. This is a minimal valid server-wide workflow:

```yaml
schema_version: "1.0"
workflow:
  id: ship-check
  name: Ship check
  version: 1.0.0
inputs:
  spec:
    type: string
    required: true
steps:
  - id: plan
    command: stedra-plan
    input:
      args: "{{ inputs.spec }}"
  - id: test
    run: npm test
```

| Root field | Required | Meaning |
|---|---|---|
| `schema_version` | no | `"1.0"`; other versions are rejected |
| `workflow` | yes | Metadata: `id` (lowercase letters, digits and hyphens) and non-empty `name` required; `version` defaults to `0.0.0`; optional engine, model, limits, scope, work-item types and tracking |
| `steps` | yes | Non-empty ordered list with unique `id` values; `command`, `prompt` or `run` selects the common step types, or specify `type` for control flow and gates |
| `inputs` | no | Named typed parameters, defaults, required flags and prompts; see [Inputs](#inputs) |
| `requires` | no | Informational Stedra version and engine requirements |
| `hooks` | no | Before/after run or step hooks; see [Hooks](#hooks) |
| `outputs` | no | Named values exposed by the workflow; see [Outputs of steps](#step-outputs) |
| `stages` | no | Named groups of top-level step IDs for the app's pipeline; see [Stages](#stages) |

See [File layout](#file-layout) for a fuller example, [step types](#step-types) for
branches, loops, gates and subworkflows, and [Expressions](#expressions) for `{{ }}`
substitutions. YAML syntax and schema are both checked before publishing: errors name
the YAML line/column or the affected field path (for example `steps.0.run`). Fix every
reported error before trying again. `sted workflow validate <file-or-folder>` uses
the same server-side parser outside the app.

## Editing and publishing in Stedra

Open **Workflows** on desktop or a wide web browser. **Split View** shows the editable
YAML beside a read-only graph preview and step inspector; **YAML Editor** gives the
source more room. Visual Builder and quick-add editing are not available yet. Edits are
never published automatically.

An Admin can edit the original YAML, including comments and formatting. After a short
pause, the server validates the draft and refreshes the graph, inputs, inspector and
effective hooks. While the draft is invalid or validation is pending, the graph is
explicitly the **last valid preview**, not the draft. The editor displays parser or
schema errors; an invalid draft is not discarded. **Save & Publish** validates the
current text again, shows validation and publishing progress, then confirms success or
shows a meaningful error. Other signed-in users can inspect workflows but cannot edit
or publish them.

- A **built-in** workflow cannot be overwritten. Change both `workflow.id` and
  `workflow.name` in its YAML, then choose **Save as new workflow**. The new ID must
  not already exist. The copy is installed server-wide in
  `$STEDRA_HOME/workflows/<new-id>/workflow.yml` and can subsequently be updated.
- An **installed server workflow** uses **Save & Publish** to update in place. Keep
  `workflow.id` unchanged. The server preserves an existing `workflow.yml` or
  `workflow.yaml` filename and the submitted text exactly.
- If another process changed the installed workflow since it was opened, publishing
  refuses to overwrite it. Reload that workflow and reconcile the edits before
  publishing. Switching workflows with unpublished edits asks for confirmation.

These are server-wide workflows shared by all projects. This screen does not edit
repo-local `.stedra/workflows/` definitions. A running job retains the workflow
snapshot from its start; a newly published version affects only future runs.

## File layout

```yaml
schema_version: "1.0"          # optional, must be "1.0"
workflow:
  id: review-and-ship          # lowercase letters, digits, hyphens
  name: Review and ship
  version: 1.2.0               # X.Y.Z, default 0.0.0
  author: platform-team
  description: Specify, plan, implement and run the tests.
  engine: claude               # default engine for engine steps and hooks (claude, copilot, cursor, codex or antigravity)
  model: claude-sonnet-5-5     # default model
  reasoning_effort: medium
  limits:
    max_cost_usd: 25           # cap for the whole run
  tracking: true               # built-in tracking hooks (default true)
  scope: feature               # feature, bug, or both; defaults to both
  execution_scope: feature     # feature (default) or repo, see below
requires:
  stedra_version: ">=0.1"     # informational
  engines: [claude]
inputs:
  spec:
    type: string
    required: true
    prompt: Describe the feature
  run_tests:
    type: boolean
    default: true
hooks:
  after_implement:
    - run: npm test
      description: Tests must pass after implementation
outputs:
  plan_file:
    value: "{{ context.feature.dir }}/plan.md"
steps:
  - id: specify
    command: stedra-specify
    input:
      args: "{{ inputs.spec }}"
  - id: plan
    command: stedra-plan
  - id: implement
    command: stedra-implement
    limits:
      max_cost_usd: 10
      max_turns: 200
stages:                        # optional: how the app groups the steps, see below
  - name: specify & plan
    steps: [specify, plan]
  - name: implement
    steps: [implement]
```

Unknown keys anywhere are errors, so typos are caught by `sted workflow validate`.

### Scope

`workflow.scope` says which work-item type can select the workflow:

- **`feature`**: Features only.
- **`bug`**: Bugs only.
- **`both`** (the default): both Features and Bugs.

The New work item selector and the project's Feature/Bug defaults show only workflows whose
scope includes the selected type. Workflows must also satisfy the existing work-item
eligibility rules; repository-execution and retry workflows are not selectable. During the
transition, `work_item_types: [feature]`, `[bug]`, or `[feature, bug]` is accepted as a legacy
alias for `scope: feature`, `bug`, or `both`. If both fields are present, they must agree.

### Execution scope

`workflow.execution_scope` says where a run works:

- **`feature`** (the default): each run works on a feature, with its own numbered branch and
  worktree.
- **`repo`**: the run works in the registered repository checkout. It has no feature
  (`--feature` is refused, `context.feature` is null, `STEDRA_FEATURE` is unset and
  `STEDRA_SCOPE=repo`). Only one repo-scoped run per repo can be running or paused at a time.

For compatibility, legacy `scope: repo` is read as `execution_scope: repo`; new workflow YAML
should use `execution_scope: repo`. Legacy `scope: feature` now explicitly limits selection to
Features and keeps feature execution.

### Stages

`stages` (optional) groups top-level steps into named stages, in the order a person reads the
run. The desktop app shows each stage as one collapsible group of the pipeline, with the
stage's status, step count, time and cost; Stedra itself runs the steps as before. Each stage
has a `name` and a non-empty `steps` list of top-level step ids. Names are unique, and a step
is in at most one stage. Steps nested in a loop or branch belong to their top-level step's
stage, so they can't be listed. A step in no stage is shown on its own. Without `stages`, the
app groups the steps itself. `GET /repos/{repo}/workflows/{id}` returns them as
`definition.stages` (`null` when not declared). The built-in feature and bug workflows
declare stages, for example `automated`:

```yaml
stages:
  - name: specify & clarify
    steps: [constitution, specify, clarify]
  - name: plan & tasks
    steps: [plan, skills, checklist, tasks]
  - name: analyze
    steps: [analyze]
  - name: implement
    steps: [implement]
  - name: converge loop
    steps: [converge-loop, converged-check]
```

The primary built-in feature workflows (`automated`, `quick`, and `full-cycle`) and bug
workflow (`bugfix`) finish with a **code review** stage after convergence. The
`stedra-review` skill writes `review.md` in the feature folder, checking the changed
implementation against its spec, plan, and every task, then reporting code-quality,
overall-risk, blast-radius, and production-disruption-risk scores on 0–100 scales. Higher
quality scores are better; higher risk scores are worse. Blast-radius and
production-disruption scores are static estimates, not deployment or telemetry
measurements, and the report states evidence, confidence, and unknowns.

The workflow validates the report and its status marker. Missing or malformed review
output fails the run; Critical or High findings pause at a human gate, where approval
continues despite the findings and rejection aborts. A clear review continues
automatically. This stage does not create a pull request, and the recovery-only retry
workflows do not include it.

## Inputs

Inputs are the only variables in a workflow. Each has:

| Field | Default | Meaning |
|---|---|---|
| `type` | `string` | `string`, `number` or `boolean` |
| `required` | `false` | the run cannot start without it |
| `default` | none | used when not supplied |
| `prompt` | none | question shown when asking for a missing required input on a terminal |
| `description` | none | documentation |
| `enum` | none | allowed values |

Values given on the command line (`-i name=value`) or through the API are coerced to the
input's type. Booleans accept `true/1/yes/y/on` and `false/0/no/n/off`. Numbers accept
integers and decimals. An input that isn't supplied and has no default is *undefined* in
expressions (use `| default(...)`).

When a run starts without an existing feature, Stedra creates one and names it from the
`feature_name` input if the workflow declares it and it has a value, otherwise from the
first *required* string input (e.g. `spec`). A run on an existing feature passes the
`feature` option (`sted run --feature 003-user-auth`), not an input.

## Steps

Every step has:

| Field | Default | Meaning |
|---|---|---|
| `id` | required | unique within the workflow (nested steps included); letters, digits, `_`, `-`; `run` and `step` are reserved |
| `type` | inferred | see below |
| `name` | none | the label a foreground run shows for the step (default: its `id`) |
| `description` | none | documentation |
| `quiet` | `false` | leave the step out of a foreground run's progress unless it fails (`-v` shows it) |
| `continue_on_error` | `false` | if the step fails, record it and carry on |
| `timeout` | none | seconds; exceeding it fails the step |

`type` may be omitted: a step with `command:` is a `command` step, with `prompt:` a `prompt`
step, with `run:` a `shell` step.

### Step types

#### `command` — run a skill on the engine

```yaml
- id: plan
  command: stedra-plan          # skill name
  input:
    args: "focus on the API first"
  engine: claude                 # optional overrides, see Engines and models
  model: claude-opus-5-5
  limits: { max_cost_usd: 5 }
```

#### `prompt` — send an inline prompt to the engine

```yaml
- id: review
  prompt: |
    Review {{ context.feature.dir }}/plan.md for missing error handling.
```

#### `shell` — run a command in the feature worktree

```yaml
- id: test
  run: npm test
  env: { CI: "1" }
  timeout: 600
  output_format: text            # or json: stdout is parsed into output.data
  capture: true                  # keep stdout/stderr in the output (default true)
  capture_max_bytes: 1000000   # per stream, up to 10 MiB; the rest is dropped
```

Values from `{{ }}` are substituted into `run` **as plain text, without shell escaping**.
To pass untrusted values safely, set `strict: true` (which forbids `{{ }}` in `run`) and pass
them through `env`:

```yaml
- id: notify
  type: shell
  strict: true
  env:
    TITLE: "{{ inputs.spec }}"
  run: ./scripts/notify.sh "$TITLE"
```

#### `pull-request` — publish a feature branch on GitHub

```yaml
- id: pull-request
  type: pull-request
  title: "{{ context.feature.name }}"
  body: "{{ steps.pr-description.output.text }}"
```

This feature-scoped step commits the feature branch, pushes it to `origin`, and opens a GitHub
pull request with the authenticated `gh` CLI. It returns `state: opened` and a `url`, or
`state: existing` and the URL when an open PR already exists for the branch. Both states
prevent Stedra's configured local merge. It returns `state: skipped` and a reason when the
run has no feature, a feature checklist is missing or still has unchecked tasks, no origin is
configured, the origin is not GitHub, or `gh` is unavailable or unauthenticated; a skipped
step leaves normal local merge behavior unchanged. Push and PR-creation errors fail the step
and are reported.

The `title` and `body` fields support workflow expressions. Put a `command` step before this
one to prepare the body; it must return the Markdown body as its final response. A workflow
reaches this step only if its preceding stages succeed.

A non-zero exit code fails the step (use `continue_on_error: true` to branch on it).

#### `webhook` — POST JSON to an external service

```yaml
- id: notify
  type: webhook
  url: https://hooks.example.com/events
  payload:
    event: completed
    run_id: "{{ context.run_id }}"
    details:
      - name: "{{ inputs.spec }}"
        attempts: 1
  token_env: STEDRA_WEBHOOK_TOKEN   # optional; reads a Bearer token from the server environment
  timeout: 10                       # optional; seconds
```

The request body is **exactly** the JSON object in `payload`, with no automatic envelope.
Strings in nested objects and arrays support `{{ }}` expressions; a value consisting of
one expression retains its JSON type (for example a numeric input remains a number).
`url` also supports expressions. A rendered URL must use HTTPS, except that HTTP is
allowed for localhost or a loopback IP; credentials and fragments in URLs are rejected.
Set the environment variable named by `token_env` on the **server or CLI process running
the workflow**, not its value in workflow YAML: its value becomes
the `Authorization: Bearer` header. The token and request body are not recorded in step
activity or output. The server's operator must also list the variable, with the hosts it may be
sent to, under `credentials.webhook_tokens` in [config.yml](cli.md); otherwise the step fails:

```yaml
credentials:
  webhook_tokens:
    STEDRA_WEBHOOK_TOKEN: [hooks.example.com]
```

The graph and inspector display the configured URL, payload and
environment-variable name, so do not put literal secrets in the YAML.

Any 2xx response completes the step with `output.status_code`. A non-2xx response,
missing token, invalid JSON payload, URL error, or network error fails the step; HTTP
responses provide `output.status_code` even on failure. The request times out after
10 seconds by default, or at the step's `timeout` when set. Redirects are not followed,
response bodies are not captured, and Stedra does not automatically retry deliveries.
Use `continue_on_error: true` to handle a failure in later steps. A manual retry or
resumed run after an interrupted delivery can send the webhook again, so receivers
should deduplicate using a stable identifier such as `{{ context.run_id }}` and step ID.

#### `gate` — ask a human

```yaml
- id: review-spec
  type: gate
  message: "Review {{ context.feature.dir }}/spec.md"
  options: [approve, reject]     # default; at least two, unique
  verdict_input: spec_verdict    # optional: an input that answers the gate in advance
  on_reject: abort               # abort | skip | retry
```

How the gate decides:

1. If `verdict_input` names an input with a non-empty value, that value is the choice.
2. Otherwise, a run in the foreground on a terminal asks the user.
3. Otherwise the run **pauses**. Resume it with the choice:
   `sted resume <run> -i spec_verdict=approve`, or
   `POST /runs/{run}/gates/review-spec {"choice": "approve"}`.

```mermaid
flowchart LR
  Choice{"Gate choice"}
  Choice -->|"anything else"| Go["Continue"]
  Choice -->|reject| Reject{"on_reject"}
  Reject -->|abort| End["Run aborted"]
  Reject -->|skip| Skip["Continue; branch<br/>on output.choice"]
  Reject -->|retry| Again["Pause at the gate again"]
  classDef decide fill:#fbe9e3,stroke:#c13a17,color:#0e0e14
  class Choice decide
```

A choice that isn't one of `options` is rejected and the gate stays paused. Choosing
`reject` applies `on_reject`:

- `abort` — the run ends with status `aborted`.
- `skip` — the gate completes with `output.choice == "reject"` and the run continues; use
  an `if` step to branch on it.
- `retry` — the run pauses at the same gate again (e.g. after someone edits the spec by
  hand); the next resume decides it anew. A pre-set verdict input is cleared on a retry,
  so the next resume must give a new answer.

Any other choice completes the gate with `output.choice` set and the run continues.

#### `questions` — wait for answers in a questions file

```yaml
- id: questions
  type: questions
  file: .intention/questions.yml   # relative to the run's working directory; may use {{ }}
  ask: true                      # default; false only counts
  holding_kinds: [setup, gap, conflict, review]   # default: every kind but approval
```

The file has the format of [the Intention Foundation questions file](intention.md#the-questions-file).
The step
looks at its pending questions:

- None pending, or `ask: false`: it completes and reports the counts.
- In the foreground on a terminal: it asks each pending question (Enter takes the
  recommendation), records the answers with `answered_by` set to the git user name, and
  completes. An approval is asked only when the git user is its approver.
- Otherwise, while a question of a holding kind is pending, the run **pauses** here. The
  run's `waiting.questions` lists what it waits for. Edit the question file in the run's
  worktree and resume with `sted resume <run>`. On resume, the step pauses again if any
  are still pending; answers already given are kept.

A malformed file fails the step with the parse error; fix it and resume.

#### `if` — branch

```yaml
- id: maybe-clarify
  type: if
  condition: "{{ inputs.clarify }}"
  then:
    - id: clarify
      command: stedra-clarify
  else:
    - id: note
      run: echo "skipping clarify"
```

#### `switch` — choose among cases

```yaml
- id: by-size
  type: switch
  expression: "{{ inputs.size }}"
  cases:
    small:
      - id: quick-plan
        command: stedra-plan
    large:
      - id: deep-plan
        command: stedra-plan
        model: claude-opus-5-5
  default:
    - id: default-plan
      command: stedra-plan
```

The expression's value is converted to text and compared with the case keys.

#### `while` and `do-while` — loop

```yaml
- id: fix-until-green
  type: do-while               # body runs at least once
  max_iterations: 3            # required
  condition: "{{ steps.test.output.exit_code != 0 }}"
  steps:
    - id: fix
      prompt: Make the failing tests pass.
    - id: test
      run: npm test
      continue_on_error: true
```

`while` checks the condition before each iteration, `do-while` after. Reaching
`max_iterations` while the condition still holds is not a failure: the loop ends and
`output.exhausted` is `true`. Each iteration of each inner step is recorded separately;
`steps.<id>` refers to the most recent one.

#### `fan-out` and `fan-in` — parallel items

```yaml
- id: per-service
  type: fan-out
  items: "{{ inputs.services | split(',') }}"
  max_concurrency: 2
  step:
    id: review-service
    prompt: "Review the {{ item }} service against the plan."
- id: collect
  type: fan-in
  wait_for: [per-service]
  output:
    count: "{{ fan_in.results | length }}"
```

A fan-out takes at most 1,000 items; a longer list fails the step.

`item` is the current item inside the fan-out's template step. All items share the
feature worktree, so file changes are recorded against the fan-out step as a whole;
actions and cost are still recorded per item. In a fan-in step, `fan_in.<step-id>` is the
list of item outputs of that fan-out and `fan_in.results` is all of them concatenated.

#### `workflow` — call another workflow

```yaml
- id: run-bugfix
  type: workflow
  workflow: bugfix
  input:
    report: "{{ inputs.report }}"
    test_command: npm test
```

The child runs in the same feature and worktree as a linked child run. Its declared
`outputs` become this step's output. Calls nest up to 16 deep; a workflow cannot call
itself directly or through others.

`type: conversation` is a reserved internal step type, not available to custom workflows.
The Intention Foundation Grill is a separate SDK session and does not create workflow runs.

### Step outputs

| Step type | `steps.<id>.output` |
|---|---|
| `command`, `prompt` | `text` (the engine's final response), `session_id` |
| `shell` | `exit_code`, `stdout`, `stderr` (when captured), `data` (with `output_format: json`) |
| `pull-request` | `state` (`opened`, `existing` or `skipped`), optional `url` or `reason` |
| `gate` | `choice` |
| `if` | `branch`: `"then"`, `"else"` or `null` |
| `switch` | `case`: the matched key, `"default"` or `null` |
| `while`, `do-while` | `iterations`, `exhausted` |
| `fan-out` | `results` (one output per item, in item order), `count` |
| `fan-in` | the evaluated `output` mapping |
| `workflow` | the child's declared outputs, plus `run_id` |
| `questions` | `answered` (answers recorded in this step), `pending`, `holding` (pending questions of a holding kind) |

Every step also exposes its tracking values (see [Tracking](#tracking)):

| Expression | Meaning |
|---|---|
| `steps.<id>.status` | `completed`, `failed`, `skipped`, … |
| `steps.<id>.cost_usd` | cost of the step including its hooks |
| `steps.<id>.tokens.input` / `.output` / `.cache_read` / `.cache_write` | token counts |
| `steps.<id>.changes.files` / `.added` / `.removed` | files changed and lines added/removed |

### Context

| Expression | Meaning |
|---|---|
| `context.run_id` | this run's id |
| `context.workflow_dir` | folder of the workflow definition |
| `context.worktree` | the worktree the run works in (the feature worktree, or the registered repo checkout for repo-scoped runs) |
| `context.repo.id`, `context.repo.name`, `context.repo.dir` | the repo; `dir` is the run's working directory |
| `context.feature.id`, `.name`, `.branch`, `.dir` | the feature; `dir` is `specs/<name>` relative to the worktree root. Null in a repo-scoped run |
| `context.constitution_exists` | whether `.stedra/memory/constitution.md` exists |
| `context.engine` | the workflow's engine (`claude`, `copilot`, `cursor`, `codex` or `antigravity`): its `engine`, else the configured default |

Shell steps, hooks and engine steps also get these environment variables:

| Variable | Value |
|---|---|
| `STEDRA_RUN_ID` | this run's id |
| `STEDRA_REPO` | the repo's name |
| `STEDRA_SCOPE` | `feature` or `repo` (the workflow's `scope`) |
| `STEDRA_FEATURE` | the feature's name; unset in a repo-scoped run |
| `STEDRA_WORKFLOW_DIR` | folder of the workflow definition |

## Hooks

Hooks run before or after steps, or around the whole run. They are declared only in the
workflow, under `hooks:`, keyed by event:

| Event | When |
|---|---|
| `before_run`, `after_run` | once, around the whole run (`after_run` only when it completes) |
| `before_step`, `after_step` | around every step |
| `before_<step-id>`, `after_<step-id>` | around one step |

```yaml
hooks:
  before_implement:
    - run: npm ci
      description: Install dependencies
  after_implement:
    - run: npm test
    - command: stedra-checklist
      optional: true
      prompt_text: Generate a release checklist?
      condition: "{{ inputs.release }}"
      priority: 20
  after_step:
    run: ./scripts/post-progress.sh
    optional: true
```

Each event takes one hook or a list. Hook fields:

| Field | Default | Meaning |
|---|---|---|
| `command` / `prompt` / `run` | — | exactly one: a skill (with optional `args`), an inline engine prompt, or a shell command |
| `optional` | `false` | a failure is recorded but doesn't fail the step |
| `prompt_text` | none | for optional hooks: question asked on a terminal before running; non-interactive runs just run the hook |
| `description` | none | label shown in traces |
| `condition` | none | expression; the hook is skipped when false |
| `priority` | `10` | lower runs first; ties keep declaration order |
| `env`, `timeout` | none | as for shell steps |
| `engine`, `model`, `reasoning_effort`, `engine_options` | inherited | for `command`/`prompt` hooks |

The order around one step:

```mermaid
flowchart LR
  A["before_step"] --> B["before_&lt;id&gt;"]
  B --> C["the step"]
  C --> D["after_&lt;id&gt;"]
  D --> E["after_step"]
```

Semantics:

- Stedra runs hooks itself (not the engine), in the feature worktree, with the same
  environment as steps.
- For a step, the order is: `before_step` hooks, then `before_<id>` hooks, the step, then
  `after_<id>`, then `after_step` (each group sorted by priority).
- A required `before` hook that fails fails the step without running it. A required
  `after` hook that fails fails the step. `after` hooks run only if the step succeeded.
- Tracking's end hook runs even when the step or one of its hooks failed, so every step
  execution gets a record.
- `after` hooks can read the step they follow as `steps.<id>` (its status and output).
- A hook whose `condition` is false, or whose `prompt_text` question is answered no, is
  recorded as `skipped`.
- Hooks' actions, tokens, cost and file changes are added to the step they surround (so
  `steps.<id>.cost_usd` includes them); traces still show each hook separately. Hook cost
  counts toward the run's `max_cost_usd`; step `limits` apply to the step only. A workflow
  without `max_cost_usd` gets the server's (`limits.default_run_cost_usd`, $50), and none can
  exceed `limits.max_run_cost_usd` ($200). Steps that run at once split what is left.
- Hooks don't run around control-flow steps themselves (`if`, `switch`, loops, `fan-out`,
  `fan-in`, `workflow`), only around the steps inside them; `before_<id>` / `after_<id>`
  naming a control-flow step is a validation error. The exception is the fan-out
  template step: its hooks run once per item and can use `item`.
- A required `before_run` hook that fails fails the run before any step runs; a required
  `after_run` hook that fails fails the run.
- On resume, hooks that already finished for the same step execution (a gate that paused)
  or for the run (`before_run`, earlier `after_run` hooks) are not run again.

## Tracking

Every workflow implicitly includes two built-in hooks (shown by `sted workflow info`):

- `stedra.track.begin` on `before_step`, always first: snapshots the worktree.
- `stedra.track.end` on `after_step`, always last: records the files changed, lines
  added and removed, engine actions, tokens and cost of the step and its hooks.

Tracking wraps every step that does work (`command`, `prompt`, `shell`, `webhook`, `gate`) and, as
a whole, every `fan-out` (its items share the worktree, so their file changes can't be
told apart). Snapshots never commit or touch your index. Files ignored by git and
Stedra's own files are excluded. Set `workflow.tracking: false` to turn tracking off.

A step's changes cover everything from just before its first hook to just after its
last: the step itself, its hooks, and any edits made by hand while a gate was waiting.
Each hook is also measured on its own, so a step record shows which hook changed what.
Fan-out items keep their own cost and actions, but their file changes are recorded on
the fan-out. A loop or `if` shows the sum of the steps inside it. Run and feature totals add up each
step's own totals, so a file changed by several steps counts once per step; the paths are
in the run's `steps/<exec id>.changes.jsonl` files.

## Limits

```yaml
workflow:
  limits: { max_cost_usd: 30 }         # whole run
steps:
  - id: implement
    command: stedra-implement
    limits: { max_cost_usd: 10, max_turns: 150 }
```

When a limit is reached Stedra stops the engine and the step fails with reason
`limit_exceeded`.

## Engines and models

`engine`, `model`, `reasoning_effort` and `engine_options` can be set on the workflow, on
an engine step, or on a hook. The most specific engine setting wins:

```mermaid
flowchart LR
  Step["Step or hook"] --> Workflow["Workflow"]
  Workflow --> Run["Run's choice<br/>item, then project"]
  Run --> Config["defaults.engine"]
  Config --> Auto["auto: first ready"]
```

Engine selection follows this order: step or hook, workflow,
the run's engine choice, then `defaults.engine` in `~/.stedra/config.yml`; if none names an
engine, `engine: auto` selects the first ready engine in this order: Claude, Copilot, Cursor,
Codex, Antigravity. For work-item runs, the run's engine choice is the explicit per-item
engine, or the project default when the item is set to `auto`. Both are config-layer choices:
workflow and step settings override them, and they take precedence over the global engine
default. Model selection follows step or hook, workflow, then `defaults.model`; `model: auto`
passes no model argument to the adapter so the selected engine chooses. An explicitly
requested engine that is unavailable falls back to the first ready engine; an explicit model
that is unavailable or cannot be verified falls back to `auto`. Stedra prints a visible notice
explaining either fallback. An unknown engine name is an error, not a fallback. `sted init
--engine` and `sted check --engine` remain strict and check the named engine. The server scans
engine capabilities before scheduling work, then refreshes every
`agent_discovery.refresh_interval_seconds` seconds (default `300`); standalone CLI processes
scan once. To explicitly switch engines, set `engine` at one of those levels (a workflow can
mix them: name the engine on the steps that differ); the CLI prints `⚙ Engine: <engine>
(<model>)` when a step first uses one and whenever it changes.

Work-item execution details in the app come from each recorded execution: the effective
engine, reported model and its own duration, cost and token metrics. A model not reported by
an execution is shown as **Unavailable**, not inferred from its workflow or configuration. Before
a step executes, the pipeline can still show its configured engine and model.
`engine_options` are passed to
the engine adapter. Their values may contain expressions; in a list, an item that is one
expression giving a list is spliced in, so tools can come from an input:

```yaml
steps:
  - id: implement
    command: stedra-implement
    engine_options:
      allowed_tools: ["{{ inputs.allowed_tools | split(',') }}"]
```

For example, give planning, implementation, and AI review or test design their own
engine and model. Replace the Codex model placeholder with a model supported by your
Codex installation. The review step can identify tests to add; the final step runs the
project's tests as a shell command, outside the AI harness:

```yaml
steps:
  - id: plan
    command: stedra-plan
    engine: claude
    model: claude-sonnet-5-5
  - id: implement
    command: stedra-implement
    engine: copilot
    model: gpt-5
  - id: review
    command: stedra-review
    engine: codex
    model: "replace-with-a-model-supported-by-your-codex-install"
  - id: test
    run: npm test
```

For Claude Code (`engine: claude`):

| `engine_options` key | Default | Meaning |
|---|---|---|
| `transport` | `cli` | `cli` runs `claude -p --output-format stream-json --verbose` with the prompt on stdin and reads its JSON lines; `sdk` drives Claude Code through the Claude Agent SDK. Both record the same trace, tokens and cost |
| `permission_mode` | `auto` | `auto` lets Claude Code decide each permission itself: it runs ordinary commands and edits without asking and blocks risky actions. Also `default`, `acceptEdits` (edits only; commands need `allowed_tools`), `plan`, `bypassPermissions` or `dontAsk` |
| `allowed_tools` | `sted` CLI only | tools allowed without asking, e.g. `["Bash(npm test)"]`; added to `Bash(sted:*)`, which Stedra's skills need. Spaces around entries and empty entries are dropped |
| `disallowed_tools` | none | tools never allowed |
| `setting_sources` | `[project]` | which Claude Code settings to load: `user`, `project`, `local` |
| `add_dirs` | none | extra directories Claude Code may access |
| `cli_path` | `claude` on PATH, else the SDK's bundled one | a specific `claude` executable |

Defaults for every run can go in `~/.stedra/config.yml`, under the options of the
workflow and the step:

```yaml
engines:
  claude:
    transport: sdk
    cli_path: /opt/claude/bin/claude
    permission_mode: acceptEdits   # if your Claude Code account can't use auto mode
```

With the `cli` transport, the final `result` line gives the step's cost, tokens, turns and
errors; if the process is stopped before it prints one (abort, timeout), the tokens seen so
far are kept and the cost is unknown. The `sdk` transport behaves the same way.

For GitHub Copilot (`engine: copilot`), Stedra runs `copilot --output-format=json` with
the prompt on stdin, in the same worktree and with the same skills (installed in
`.github/skills/` for Copilot, `.claude/skills/` for Claude Code):

| `engine_options` key | Default | Meaning |
|---|---|---|
| `permission_mode` | `allow-tools` | `allow-tools` approves every tool, but Copilot refuses paths outside the worktree, the temporary directory and `add_dirs` (a workflow whose prompts use files of its own folder adds `"{{ context.workflow_dir }}"`). `allow-all` approves every path too. `assisted` has Copilot's approval judge review each action; it can refuse ordinary edits or copies, and a refusal is final since nobody can answer. `rules` allows only `allowed_tools`; anything else is refused, since nobody can answer |
| `allowed_tools` | `sted` CLI only | tools allowed without asking, in Copilot's form (`shell(npm test)`, `shell(npm:*)`, `write`) or Claude Code's (`Bash(npm test)`, `Edit`, `Read`), which is translated; added to `shell(sted:*)` |
| `disallowed_tools` | none | tools never allowed, in either form; these win over every allow |
| `allowed_urls` | none | URLs or domains Copilot may fetch without asking |
| `add_dirs` | none | extra directories Copilot may access |
| `cli_path` | `copilot` on PATH | a specific `copilot` executable |

What differs from Claude Code:

- **Cost.** Copilot bills in AI credits, at one US cent each. Stedra records a step's
  credits as dollars, and passes `max_cost_usd` as the session's credit cap (Copilot accepts
  no cap under 30 credits, $0.30). Copilot reports tokens and credits when a step ends, so
  the live line shows no cost while it runs. On the older premium-request plans Copilot
  reports no credits and the cost stays 0.
- **Turns.** Copilot has no turn limit of its own; Stedra counts turns and stops the step
  when `max_turns` is passed.
- **Models and effort.** `model` is a Copilot model name (`copilot --model`), and
  `reasoning_effort` is one of `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, `max`.
- **Sign-in.** `sted check` confirms the CLI runs but cannot tell whether it is signed in;
  a signed-out step fails with Copilot's message.
- **Skills.** Copilot does not fill in a skill's `$ARGUMENTS`, so Stedra sends the skill's
  text with the arguments in place.

### Cursor, Codex and Antigravity

Stedra runs these three as a CLI process with the prompt on stdin, in the same worktree
and with the same skills, installed in `.agents/skills/` (which all three read). What they
have in common:

- **Skills.** None of them fills in a skill's `$ARGUMENTS`, so Stedra sends the skill's
  text with the arguments in place, as for Copilot.
- **Unattended.** Nobody can answer a permission question, so each runs in a mode where it
  does not ask (see each table). `allowed_tools` is accepted everywhere; a
  `disallowed_tools` rule an agent cannot enforce fails the step rather than being ignored.
- **Cost and turns.** None of them reports cost. Stedra records tokens and turns, the cost
  stays 0, and a `max_cost_usd` or `max_turns` that applies to a step is shown as a warning
  in the step log instead of being enforced. Use `timeout` on the step (or the run) to bound
  a step's time.
- **Activity.** Their tool calls are shown under Claude Code's names (`Bash`, `Read`,
  `Edit`, `Write` …), so the step log, the Grill and `sted trace` read the same.
- **Work-item drafting** (the New work item chat) needs `claude` or `copilot` as the
  server's default engine, because only those two can keep the chat to the attached files.
  Runs and the Grill work on all five.

For Cursor (`engine: cursor`), Stedra runs `cursor-agent -p --output-format stream-json
--trust` (or `agent`, its other name):

| `engine_options` key | Default | Meaning |
|---|---|---|
| `permission_mode` | `force` | `force` allows every tool unless the project's `.cursor/cli.json` denies it. `auto-review` lets Cursor's classifier run what it judges safe and refuse the rest. `rules` allows only what `.cursor/cli.json` allows |
| `allowed_tools` | none | accepted; `force` already allows them |
| `disallowed_tools` | none | not available per run: the step fails if set. Deny tools in `.cursor/cli.json` |
| `sandbox` | Cursor's setting | `enabled` or `disabled`: Cursor's terminal sandbox |
| `approve_mcps` | `true` | approve the project's MCP servers without asking |
| `add_dirs` | none | extra workspace directories |
| `stream_text` | `false` | stream the reply as it is written |
| `cli_path` | `cursor-agent` on PATH, else `agent` | a specific executable |

`model` is a Cursor model name (`cursor-agent --list-models`); `reasoning_effort` is sent
with it as `model[effort=…]`, so it needs a model. Sign in with `cursor-agent login` or set
`CURSOR_API_KEY`; `sted check` confirms both.

For OpenAI Codex (`engine: codex`), Stedra runs `codex exec --json -`:

| `engine_options` key | Default | Meaning |
|---|---|---|
| `sandbox` | `workspace-write` | `workspace-write` lets the step write the worktree and the Stedra home (the skills call the `sted` CLI, which keeps its state there). `read-only` writes nothing. `danger-full-access` and `bypass` (no sandbox and no approvals) are for isolated runners only |
| `network_access` | `true` | network access in the `workspace-write` sandbox, as the other engines have |
| `allowed_tools` | none | accepted; the sandbox decides |
| `disallowed_tools` | none | not available: the step fails if set. Restrict the step with `sandbox` |
| `add_dirs` | none | extra writable directories |
| `profile` | none | a profile from the Codex config |
| `config` | none | extra Codex config overrides, as a mapping (`-c key=value`) |
| `cli_path` | `codex` on PATH | a specific `codex` executable |

`model` is a Codex model name; `reasoning_effort` is one of `none`, `minimal`, `low`,
`medium`, `high`, `xhigh`, `max`, `ultra` (what a model accepts varies). Sign in with
`codex login` or set `CODEX_API_KEY`. Codex sends whole messages, so a reply is not streamed
as it is written.

For Google Antigravity (`engine: antigravity`), Stedra runs `agy --input-format
stream-json --output-format stream-json` and sends the prompt as one `user` line:

| `engine_options` key | Default | Meaning |
|---|---|---|
| `permission_mode` | `sandbox` | `sandbox` approves every tool call (`--dangerously-skip-permissions`) inside Antigravity's terminal sandbox; deny rules still apply. `skip` does the same without the sandbox. `rules` uses your Antigravity settings plus `allowed_tools`; anything that needs approval is refused, since nobody can answer |
| `allowed_tools` | none (`sted` CLI in `rules` mode) | allow rules for this run only, in Antigravity's form (`command(npm test)`, `write_file(/tmp)`) or Claude Code's (`Bash(npm test)`, `Edit`), which is translated |
| `disallowed_tools` | none | deny rules for this run only, in either form; these win over every allow |
| `add_dirs` | none | extra workspace directories |
| `agent` | none | a named Antigravity agent (`agy agents`) |
| `model_provider` | your Antigravity settings | Antigravity's `modelProvider` for this run; `gemini` signs in with `GEMINI_API_KEY` (set it for every run with `engines: {antigravity: {model_provider: gemini}}` in the server config) |
| `timeout` | none | stop the run after this long, e.g. `30m`; the step then fails |
| `stream_text` | `false` | stream the reply as it is written |
| `cli_path` | `agy` on PATH | a specific `agy` executable |

`model` is an Antigravity model (`agy models`); `reasoning_effort` is one of `low`,
`medium`, `high`, `xhigh`, `max`. Sign in once with `agy login` in a terminal (headless runs
use the saved sign-in). On a server or in a container, where there is no browser or keyring, set
`GEMINI_API_KEY` with `model_provider: gemini`, or `AGY_ADC_AUTH=true` with Google Cloud
application default credentials.
On a resumed conversation Stedra counts only the new run's tokens, not the conversation's.

`reasoning_effort` is one of `low`, `medium`, `high`, `xhigh`, `max`. A step's
`max_cost_usd`, or what is left of the run's, is passed to Claude Code as its budget, so
it stops itself when the budget runs out. A `command` step runs as the slash command
`/<skill> <args>`, the same as typing it. Stedra installs its skills into each feature
worktree and hides them from git, unless the repo commits its own copies.

## Expressions

Text fields can contain `{{ expression }}`. A field that is exactly one expression gets the
expression's typed value (a number, list, boolean…); otherwise the result is text.
Conditions (`if`, `while`, hook `condition`) may be written with or without braces.

- **Names:** `inputs`, `steps`, `context`, and inside fan-out/fan-in `item` and `fan_in`.
  Keys are letters, digits, `_` and `-`: `steps.review-spec.output.choice`.
- **Lookups:** `a.b`, `a[0]`, `a.0`, `a[inputs.key]`.
- **Literals:** `'text'`, `"text"`, `42`, `-1.5`, `true`, `false`, `null`, `[1, 2]`.
- **Comparisons:** `== != > < >= <=`, `in`, `not in` (substring for text).
- **Logic:** `and`, `or`, `not`.
- **Filters:** `value | filter` or `value | filter(arg)`, binding tighter than comparisons:

| Filter | Result |
|---|---|
| `default(x)` | `x` when the value is undefined or null |
| `join(sep)` | list joined into text (default `,`) |
| `contains(x)` | whether a list/text contains `x` |
| `map(key)` | list of `item[key]` |
| `from_json`, `to_json` | parse / serialize JSON |
| `upper`, `lower` | case |
| `split(sep)` | text split into a list (default: whitespace) |
| `length` | length of a list, mapping or text |

- **Undefined:** looking up something missing gives *undefined*. It is falsy and equals
  `null` in comparisons; `default` replaces it; rendering it into text is an error. An
  unknown top-level name (e.g. `input.spec`) is always an error.
- **Text conversion:** `true`/`false`, `null` → empty, lists and mappings → JSON.
- **Not supported:** arithmetic, function calls, string concatenation operators.

`sted workflow validate` checks every expression's syntax and that it only names
declared inputs and existing steps.

## Errors, pausing and resuming

```mermaid
stateDiagram-v2
  direction LR
  [*] --> created
  created --> running
  running --> completed
  running --> paused: gate or questions
  running --> failed: step fails
  running --> aborted: abort
  paused --> running: resume
  failed --> running: resume
  paused --> aborted: abort
  failed --> aborted: abort
```

- A step fails when its engine reports an error, a shell command exits non-zero, a limit
  or timeout is reached, or a required hook fails. The run then fails, unless the step has
  `continue_on_error: true`.
- A run pauses at a gate with no answer, or at a `questions` step with pending questions. `sted resume <run>` (optionally with
  `-i name=value`) continues a `paused` or `failed` run: steps that completed are not run
  again; the failed or paused step starts over. `--choice <option>` answers the gate
  that is waiting, even one inside a called workflow.
- `sted abort <run>` stops a running run between engine events and marks it `aborted`.
  A paused or failed run is aborted at once; an aborted run cannot be resumed.
- A run whose process died is marked `failed` the next time Stedra starts, and can be
  resumed.

## Built-in workflows

| If you want | Use |
|---|---|
| a feature from one sentence, with a check on the clarifications | `automated` |
| a small change, with the fewest steps | `quick` |
| to approve the spec and the plan before any code | `full-cycle` |
| a bug fixed, and tested until it passes | `bugfix` |

The main steps of each. Colored steps can wait for you:

```mermaid
flowchart TB
  subgraph automated
    direction LR
    a1["specify"] --> a2["clarify"] --> a3{"review"} --> a4["plan"] --> a5["implement"] --> a6["converge"] --> a7["code review"]
  end
  subgraph full["full-cycle"]
    direction LR
    f1["specify"] --> f2{"review"} --> f3["plan"] --> f4{"review"} --> f5["implement"] --> f6["converge"] --> f7["code review"]
  end
  subgraph bugfix
    direction LR
    b1["assess"] --> b2{"review"} --> b3["fix and test<br/>up to 3 tries"] --> b5["check"] --> b6["code review"]
  end
  automated ~~~ full
  full ~~~ bugfix
  classDef decide fill:#fbe9e3,stroke:#c13a17,color:#0e0e14
  class a3,a7,f2,f4,f7,b2,b6 decide
```

What each one runs, in full, and the inputs it takes:

| id | steps | inputs |
|---|---|---|
| `automated` (default) | constitution (if missing or `with_constitution`) → specify → clarify + clarify review gate (unless `skip_clarify`) → plan → find skills + install gate when any are suggested (unless `with_skills=false`) → checklist (if `with_checklist`) → tasks → analyze → implement → converge loop → verification report → code review/gate → Pull Request when complete and GitHub is configured | `spec`, `feature_name`, `with_constitution`, `with_skills`, `review_skills_verdict`, `with_checklist`, `checklist_topic`, `skip_clarify`, `review_clarify_verdict`, `reasoning`, `plan`, `code`, `allowed_tools` |
| `quick` | specify → plan → tasks → implement → converge → code review/gate → Pull Request when complete and GitHub is configured | `spec`, `feature_name`, `converge`, `allowed_tools` |
| `full-cycle` | constitution (if missing) → specify → clarify (if `clarify`) → spec review gate → plan → plan review gate → tasks → analyze → implement → converge → code review/gate → Pull Request when complete and GitHub is configured | `spec`, `feature_name`, `clarify`, `review_spec_verdict`, `review_plan_verdict`, `converge`, `allowed_tools` |
| `automated-retry` | retry the remaining work on an existing feature for up to 3 rounds, or just recheck the checklist with `verify_only=true` | `reasoning`, `code`, `allowed_tools`, `verify_only` |
| `bugfix-retry` | the fix loop again on an existing feature (3 fresh tries) → bug test (verify, when the tests pass) → convergence check → Pull Request when verification succeeds and GitHub is configured. Started with `feature=<existing name>` after a `bugfix` run failed at `converged-check` | `test_command`, `allowed_tools` |
| `bugfix` | bug assess → assessment review gate → (bug fix → test) until the tests pass, at most 3 times and only while the fix changes files → bug test → convergence check → code review/gate → Pull Request when verification succeeds and GitHub is configured | `report`, `test_command`, `feature_name`, `review_assessment_verdict`, `allowed_tools` |

The Intention Foundation Grill runs in the app's direct SDK session and is not a workflow.
`sted build` starts `defaults.workflow` with the description as its first
required string input.

In a background run, implement (and bugfix's fix step) can only run the commands you allow:
pass them as `-i allowed_tools="Bash(npm test),Bash(npm run lint)"`. Rejecting a review
gate in `full-cycle` or `automated` aborts the run.

`sted run` without a workflow starts `defaults.workflow` from `~/.stedra/config.yml`
(`automated` unless you change it). In `automated`, `reasoning`, `plan` and `code` pick the
model for the thinking steps, plan and implement; left empty they use the configured
default model. `model` and `reasoning_effort` on any step or hook may use `{{ }}`
expressions; one that renders empty falls back to the workflow's, then the config's.

By default, `automated` runs `/stedra-find-skills` right after plan, when
the stack is known and before tasks and implement, which can then use what gets
installed. It writes its suggestions to `specs/<feature>/skills.md` and installs nothing
itself. It is told to suggest skills about the stack only: the project is spec-driven, so a
skill that sets how the work is done (test-driven or behaviour-driven development, planning,
review workflows) is left out, and one named for TDD or BDD is never listed or installed
even if suggested. When it suggests at least one skill, the run stops at `skills-gate`, and the
question lists each skill it would install with what it is for:

```text
? Install these skills into this feature's worktree?
  - vercel-labs/agent-skills@web-design-guidelines: UI review rules
  - anthropics/skills@webapp-testing: browser tests with Playwright
What each one does: specs/004-dashboard/skills.md
```

`install` runs `npx skills add <owner/repo@skill> -a claude-code -y` for each listed
skill, into the feature worktree; `reject` skips it. The list comes from the lines under
`## Install` in `skills.md`, and only well-formed names are listed or passed on. When
nothing is suggested there is no question and the run carries on.
Installed files show in that step's changes; committing them is up to you. Needs
Node.js and network access; a failed install is recorded and the run carries on.

**Converge** (on by default; `-i converge=false` turns it off) runs `/stedra-converge`,
which checks the code against the spec, plan, tasks and constitution and appends what is
still missing to `tasks.md` as a new `Phase N: Convergence`. While `tasks.md` has open
tasks, `implement-gaps` runs implement on them and converge checks again, up to 3 rounds.
`automated` and `automated-retry` retry the remaining tasks if the previous attempt
closed tasks or identified a concrete way to retry a still-open task. This can include
a verification retry that makes no code changes. A task blocked on unavailable tooling or a manual check does not cause a retry by
itself. Converge does not append another task for a gap already covered by an
unchecked task; it reports the existing task ID and blocker instead.

If work remains, the build finishes with a `buggy` verification outcome, the reason and
recommended actions. It exits 1 and leaves the feature branch unmerged. Run JSON keeps
`status` as the execution state (`completed`) and reports the result separately as
`verification.outcome`. When all open tasks have valid `blocked` verification notes,
`verification.blocked` is true and the linked work item appears as `blocked` with its
tasks and next actions; mixed or missing notes leave it `buggy`. A hard step failure
still stops execution. Resolving a prerequisite does not check off tasks: retry the
verification and complete them only after the actual checks pass.
The `open-tasks` and `remaining-tasks` checks both succeed when no unchecked
tasks remain; the latter reports `no_remaining_tasks` after implementation.
They still report a failure for an unreadable checklist or another shell error;
the final `converged-check` decides the feature's verification outcome.
Older runs retain a recorded failed task scan when grep found no matches;
the work item page explains that legacy label when final verification was
`verified`, without changing the saved run history.

Workflows with known host prerequisites can declare an early shell check and gate
before implementation, so the person can prepare the host before verification.
Keep the final test and checklist check even when a gate has been approved; approval
alone never verifies the feature. Unknown prerequisites are surfaced when a check
first encounters them.

Use `sted run automated-retry --feature <name>` to retry with the required tools
available. Once you finish and record any manual checks, add `-i verify_only=true`
to recheck the checklist without running an agent. For older runs that failed at
`converged-check`, `sted resume <run-id>` reruns only the final check; use it
after clearing the blocker.

`bugfix` still fails at `converged-check` when tests fail, or when the bug test ends
with `RESULT: failed`; `partial` passes. `bugfix-retry` reruns the fix loop, bug test
and convergence check on the same feature.
Each round's steps (`converge`, `open-tasks`, `implement-gaps`) show separately in
`sted status`, with their own cost.

In `bugfix` each bug is a feature of its own: `/stedra-bug-assess` writes
`specs/<feature>/assessment.md` (verdict, severity, suspected code, proposed fix) without
changing code, and the run stops at `review-assessment` until you approve it (or pass
`-i review_assessment_verdict=approve`). `/stedra-bug-fix` then applies the fix and
records it in `fix.md`; the tests always run in their own shell step, and their output is
passed to the next fix attempt. `/stedra-bug-test` finally reruns the reproduction and
checks and writes `test.md`, ending with `RESULT: verified`, `partial` or `failed`. The
three skills also work by hand in Claude Code, in that order.

## Running and reporting

```bash
sted run <workflow|file> [-i name=value ...] [--feature NNN-name] [--repo r] [--detach]
sted status [<run>] [--status paused] [--feature f]
sted resume <run> [--choice option] [-i name=value ...] [--detach]
sted abort <run>
sted trace <run> [--step id] [--full]
sted changes <run> [--step id]
sted cost [--run r | --feature f | --repo r | --all] [--by step|run|feature|repo|day|user]
             [--since 2026-11-01] [--until 2026-12-01]
```

- Every command takes `--json`. `-i name=@file` reads an input from a file.
- In the foreground, Stedra prints a line per step and, on a terminal, asks for missing
  inputs and gate decisions (`--no-interactive` pauses at gates instead).
- `--detach` starts the run in a background process and returns at once; its output goes
  to `process.log` in the run folder.
- `run` and `resume` exit with 0 when the run completes, 1 when it fails or is aborted, and
  3 when it pauses at a gate.
- `trace` lists each step's messages, tool calls and results, with each hook's own actions
  under it. The built-in tracking hooks appear only in `--json`.
- `cost` defaults to the repository you are in (all repositories elsewhere, or with
  `--all`) and groups by run, or by step with `--run`.

## HTTP API

`sted serve [--host 127.0.0.1] [--port 8765]` serves the same operations over HTTP;
the OpenAPI document is at `/openapi.json` and interactive docs at `/docs`. Runs started
through the API execute inside the server; runs started by the CLI are visible and
resumable through it, and the other way round.

| method and path | what it does |
| --- | --- |
| `GET /health` | liveness, version, runs executing in this server |
| `GET/POST /repos`, `GET/DELETE /repos/{repo}` | list, add (`path` or `url`), show, remove |
| `GET /workflows[/{id}]` | the server's workflows (built-in and `$STEDRA_HOME/workflows`), or one with its effective hooks |
| `GET /repos/{repo}/workflows[/{id}]` | the same plus the repo's own, or one with its effective hooks |
| `GET /repos/{repo}/features[/{feature}]` | features, or one with its files, runs and totals |
| `POST /repos/{repo}/runs` | `{workflow, feature?, inputs}`: start a run (202 with `warnings`; 409 if the feature or repo is busy, or the request is invalid) |
| `POST /repos/{repo}/builds` | `{spec, workflow?, feature?, inputs?}`: as `sted build` |
| `GET/POST /repos/{repo}/grill`, `…/grill/sessions`, `…/grill/documents` | Intention Foundation Grill sessions and document preview; see [api.md](api.md#intention-foundation-grill) |
| `GET /runs?repo=&feature=&status=&since=&limit=` | root runs, newest first |
| `GET /runs/{run}` | status, waiting gate (with `waiting.questions` at a questions step), every step, totals |
| `GET /runs/{run}/steps/{exec_id}` | one step execution with hooks, files and actions |
| `GET /runs/{run}/trace?step=`, `GET /runs/{run}/changes?step=` | as `sted trace` / `changes` |
| `GET /runs/{run}/events?after=&limit=` | the event log, paged by `seq` |
| `GET /runs/{run}/events?stream=true` | Server-Sent Events until the run stops (honours `Last-Event-ID`) |
| `POST /runs/{run}/resume` | `{inputs?, choice?}` |
| `POST /runs/{run}/gates/{step}` | `{choice}`: answer the waiting gate and resume |
| `POST /runs/{run}/abort` | abort |
| `GET /costs?repo=&feature=&run=&group_by=&from=&to=` | as `sted cost` |

Set `server.token` in `config.yml` (or `STEDRA_API_TOKEN`) to require
`Authorization: Bearer <token>` on every route except `/health`. Errors are JSON
`{"detail": ...}`: 404 for an unknown repo, run or feature, 409 for a busy feature or a run
in the wrong state, 422 for bad inputs or workflows. Stopping the server marks the runs it
was executing `failed`, so they can be resumed.

