# Agent and model discovery design

## Intent

Make `auto` useful: Stedra should select an installed, authenticated coding agent
without requiring a manual default, and let that agent choose its model when the
model setting is `auto`.

## Goals

- Default `defaults.engine` and `defaults.model` to `auto`.
- Use the established engine order: Claude, Copilot, Cursor, Codex, Antigravity.
- Before each engine step, resolve the requested engine against the latest
  in-memory availability snapshot. An unavailable explicitly selected engine
  falls back to `auto`, then to the first ready engine in that order.
- Record each available engine's model IDs when its CLI exposes an authoritative,
  non-interactive listing mechanism. An unavailable or unlistable explicit model
  falls back to `auto`; `auto` omits the model argument and lets the agent choose.
- In `sted serve`, scan at startup, then refresh in a cancellable background task.
  Expose the refresh interval in `config.yml`, defaulting to 300 seconds.
- For standalone `sted run` / `sted build`, perform one discovery scan per process;
  do not keep a periodic task alive for short-lived CLI use.
- If no engine is ready, fail with actionable diagnostics. Do not retry on another
  agent after the selected agent has begun a task.

## Non-goals and anti-goals

- Do not use prompt-based model discovery or test prompts.
- Do not maintain a Stedra-curated model catalogue.
- Do not persist the availability snapshot or add model-picker UI.
- Do not silently retry partially executed work with another agent.

## Constraints and current behavior

- Engine resolution is centralized in the runner's per-step settings. Engines
  expose `check()` for installation/authentication checks, but no shared discovery
  cache exists.
- Adapters currently pass a non-empty model to their CLI and omit it when `None`.
  There is no shared model-listing API; discovery must be adapter-specific.
- The server has an application lifespan suitable for owning and cancelling the
  refresh task. CLI runs use short-lived runners.
- Checks and model listing must not block the server event loop. The initial scan
  should run engine probes concurrently; subsequent scans replace the snapshot
  atomically. The server awaits its initial refresh off the event loop before
  starting the scheduler, then refreshes at the configured interval in a
  cancellable task and awaits that task during shutdown.
- A cached result may be stale until the next refresh (up to the configured
  interval). A launch/runtime failure is reported; it does not cause a second
  attempt that could duplicate work.

## Approaches

1. **Cached live discovery (chosen):** probe each engine at startup and on a
   configurable interval; use the in-memory snapshot at each step. Query
   per-engine model metadata only through authoritative non-interactive CLI
   mechanisms, using model `auto` if no list can be obtained. This meets the
   responsiveness goal while keeping availability current within the refresh
   window.
2. **Probe on every step:** gives fresher results, but repeats version/auth/model
   checks and adds latency before every step.
3. **Curated model catalogue:** avoids CLI listing commands but can become stale
   and cannot reliably reflect account-specific model access.

The cached approach is selected for its fast per-step lookup and bounded
staleness. Prompting an LLM for a model list is excluded because it is slow,
costly, and not an authoritative capability check.

## Resolution behavior

- Preserve existing setting precedence for explicit values: step, workflow, run
  or work item, then server defaults.
- Resolve engine `auto` to the first ready engine in the fixed order. If an
  explicit engine is not ready in the current snapshot, resolve it the same way.
- Treat an unknown engine name as invalid configuration, not as an unavailable
  installed agent; do not silently substitute another engine for a typo.
- Resolve model `auto` to no model argument. If an explicit model is not in the
  discovered model list, or that CLI cannot authoritatively list models, use
  model `auto`.
- If no engine is ready, return a failure containing the per-engine check
  diagnostics and sign-in/install guidance.
- When a requested engine or model falls back, emit a visible notice naming the
  requested and selected values and the reason.
- `sted init` and `sted check` without `--engine` use discovery and the configured
  default. An explicit CLI `--engine` remains strict and reports that engine's
  readiness instead of silently selecting another.

## Configuration and implementation calls

Use an `agent_discovery` config section with
`refresh_interval_seconds: 300`; require a positive interval. The server performs
an initial scan before accepting runs, then refreshes in the background and
cancels the task at shutdown. Standalone CLI processes scan once before starting
their run. The builder may choose the exact internal snapshot types and adapter
method names, provided the ordering, fallback behavior, and error visibility
above are preserved.

No separate design decisions remain for the builder.
