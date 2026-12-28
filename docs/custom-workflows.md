# Writing workflows and hooks

A workflow is a YAML file that lists steps for Stedra to run against one feature. This
guide builds one up step by step; the [workflow reference](workflow-reference.md) lists
every field.

Start in the local clone of the GitHub repository that should own the workflow. Run
`sted init` there once to register the repository and prepare its skills and templates;
this does not create a remote GitHub repository.

```mermaid
flowchart LR
  Steps["1. Chain skills"] --> Gate["2. Add a gate"]
  Gate --> Tools["3. Allow your tools"]
  Tools --> Hooks["4. Add hooks"]
  Hooks --> Loop["5. Loop until green"]
```

## 1. Start from the skills

Save this as `.stedra/workflows/ship-it/workflow.yml` in your repo:

```yaml
schema_version: "1.0"
workflow:
  id: ship-it
  name: Ship it
  version: 1.0.0
  description: Spec, plan, tasks and implementation for a small change.
inputs:
  spec:
    type: string
    required: true
    prompt: Describe the change
steps:
  - id: specify
    command: stedra-specify
    input:
      args: "{{ inputs.spec }}"
  - id: plan
    command: stedra-plan
  - id: tasks
    command: stedra-tasks
  - id: implement
    command: stedra-implement
```

Check it and run it:

```bash
sted workflow validate .stedra/workflows/ship-it
sted run ship-it -i spec="Show the build number in the footer"
```

A workflow in `.stedra/workflows/` is found by id from anywhere in the repo, and a repo's
`quick`, `full-cycle` or `bugfix` replaces the built-in one. To use a workflow in every
repo, put it in `~/.stedra/workflows/<id>/` (`$STEDRA_HOME/workflows/`) or install it
with `sted workflow add --user <folder|file|url>`; a repo's copy still wins. You can also run a file
directly (`sted run ./ship-it.yml`) or install one from elsewhere
(`sted workflow add <folder|file|url>`).

`command` steps run a skill on the engine, exactly as typing `/stedra-plan` in Claude
Code. `input.args` is what follows the slash command. On Copilot (`engine: copilot`) the
same skill runs with the same arguments.

## 2. Add a review gate and a model

```yaml
schema_version: "1.0"
workflow:
  id: ship-it
  name: Ship it
  version: 1.1.0
  model: claude-sonnet-5-5
  limits:
    max_cost_usd: 15
inputs:
  spec: {type: string, required: true}
  plan_verdict: {type: string, default: ""}
steps:
  - id: specify
    command: stedra-specify
    input: {args: "{{ inputs.spec }}"}
  - id: plan
    command: stedra-plan
  - id: review-plan
    type: gate
    message: "Read {{ context.feature.dir }}/plan.md: go ahead?"
    options: [approve, reject]
    on_reject: abort
    verdict_input: plan_verdict
  - id: tasks
    command: stedra-tasks
  - id: implement
    command: stedra-implement
    model: claude-opus-5-5
    limits: {max_cost_usd: 10}
```

```mermaid
flowchart LR
  Plan["plan"] --> Review{"review-plan"}
  Review -->|approve| Tasks["tasks"]
  Tasks --> Implement["implement"]
  Review -->|reject| Abort["Run aborted"]
  classDef decide fill:#fbe9e3,stroke:#c13a17,color:#0e0e14
  class Review decide
```

- The run pauses at `review-plan` until someone answers:
  `sted resume <run> --choice approve`, the API's `POST /runs/{run}/gates/review-plan`,
  or the prompt on a terminal. `-i plan_verdict=approve` answers it in advance.
- `on_reject` is `abort`, `skip` (carry on) or `retry` (pause again for a new answer).
- `limits.max_cost_usd` on the workflow caps the whole run (the server's default is $50); on a
  step, just that step.
  The engine is stopped when a cap is reached and the step fails; resume after raising it.

## 3. Let implement run your tools

In a background run nobody can answer Claude Code's permission prompts. Stedra runs Claude
Code in auto mode (`permission_mode: auto`), where Claude Code approves or blocks each
action itself, so implement can run your tests and build without a list. To pin exactly
what runs, set another `permission_mode` (`acceptEdits` allows edits only) and list the
commands in `engine_options.allowed_tools`, fixed or from an input. Copilot has the same
three choices under other names (`assisted`, `allow-tools` or `allow-all`, `rules`) and takes the same
`allowed_tools` list:

```yaml
schema_version: "1.0"
workflow:
  id: ship-it
  name: Ship it
  version: 1.2.0
inputs:
  spec: {type: string, required: true}
  allowed_tools:
    type: string
    default: "Bash(npm test),Bash(npm run lint)"
steps:
  - id: specify
    command: stedra-specify
    input: {args: "{{ inputs.spec }}"}
  - id: implement
    command: stedra-implement
    engine_options:
      allowed_tools: ["{{ inputs.allowed_tools | split(',') }}"]
```

`sted` itself is always allowed, because the skills call it.

## 4. Add hooks

Hooks run before or after steps, or around the whole run, and are declared once at the top
of the workflow. Stedra runs them itself, in the feature worktree. Their cost, tokens and
file changes are added to the step they surround, and traces show each one separately.

```yaml
schema_version: "1.0"
workflow:
  id: ship-it
  name: Ship it
  version: 1.3.0
inputs:
  spec: {type: string, required: true}
  release: {type: boolean, default: false}
hooks:
  before_run:
    run: git diff --quiet HEAD
    description: Refuse to start on uncommitted changes
  before_implement:
    run: npm ci
    description: Install dependencies
  after_implement:
    - run: npm test
      description: Tests must pass
    - command: stedra-checklist
      args: release readiness
      optional: true
      condition: "{{ inputs.release }}"
      prompt_text: Write a release checklist?
  after_step:
    run: ./scripts/notify.sh "$STEDRA_RUN_ID" done
    optional: true
    priority: 50
steps:
  - id: specify
    command: stedra-specify
    input: {args: "{{ inputs.spec }}"}
  - id: plan
    command: stedra-plan
  - id: tasks
    command: stedra-tasks
  - id: implement
    command: stedra-implement
```

Around `implement`, that workflow runs in this order:

```mermaid
flowchart LR
  B["before_implement<br/>npm ci"] --> S["implement"]
  S --> A["after_implement<br/>npm test, checklist"]
  A --> E["after_step<br/>notify.sh"]
```

- A hook that fails fails its step, unless it is `optional`. A failing `before_` hook stops
  the step from running; `after_` hooks run only when the step succeeded.
- `condition` skips a hook when false; `prompt_text` asks first on a terminal (a
  background run just runs it).
- Lower `priority` runs first (default 10).
- `npm test` above counts toward `implement`: if the tests fail, implement fails and
  `sted resume` runs implement (and its hooks) again.

## 5. Loop until the tests pass

```yaml
schema_version: "1.0"
workflow:
  id: make-it-green
  name: Make it green
  version: 1.0.0
inputs:
  goal: {type: string, required: true}
  test_command: {type: string, default: "npm test"}
steps:
  - id: attempt
    type: do-while
    max_iterations: 4
    condition: "{{ steps.test.output.exit_code != 0 }}"
    steps:
      - id: change
        prompt: |
          {{ inputs.goal }}
          Last test output:
          {{ steps.test.output.stdout | default("(none yet)") }}
      - id: test
        type: shell
        strict: true
        env: {TEST_COMMAND: "{{ inputs.test_command }}"}
        run: sh -c "$TEST_COMMAND"
        capture: true
        continue_on_error: true
  - id: report
    type: if
    condition: "{{ steps.test.output.exit_code == 0 }}"
    then:
      - id: done
        type: shell
        run: echo "green after {{ steps.attempt.output.iterations }} attempt(s)"
    else:
      - id: give-up
        type: shell
        run: echo "still failing" && exit 1
```

```mermaid
flowchart LR
  Change["change<br/>agent edits"] --> Test["test"]
  Test -->|"fails, up to 4 tries"| Change
  Test -->|passes| Done["done"]
  Test -->|still failing| GiveUp["give-up<br/>run fails"]
```

- `prompt` steps send inline text instead of a skill.
- `capture: true` keeps a shell step's stdout and stderr in `steps.<id>.output`;
  `continue_on_error` lets the loop look at a failure instead of stopping on it.
- `strict: true` with `env` passes input values to the shell without pasting them into
  the command line, which is safer for text people type.

## 6. See what happened

```bash
sted status <run>                  # per step: status, time, cost, tokens, files, lines
sted trace <run> --step implement  # messages and tool calls, hooks nested
sted changes <run>                 # what each step (and each hook) changed
sted cost --run <run>              # per step, hooks included
```

## Tips

- `sted workflow info <id>` shows the hooks that will run, the built-in tracking hooks
  included.
- A run keeps the exact definition it started with, so editing a workflow never changes a
  run that is under way or paused.
- Steps share one worktree. Stedra normally commits the feature branch once, when the run
  stops; the built-in `pull-request` step is an exception and commits before pushing the
  branch to GitHub. For another per-step commit, add a `shell` step or hook
  (`git add -A && git commit -m ...`).
- Use `{{ context.feature.dir }}` for the feature's specs folder, and `steps.<id>.cost_usd`
  or `steps.<id>.changes.files` to branch on what a step did.
