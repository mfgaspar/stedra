# Execution Resolution and Fallback Audit Design

## Intent

Make agent/model selection precedence predictable, show what actually ran rather than
what configuration requested, and make automatic fallbacks discoverable in the audit
trail. This is for Stedra users reviewing how a run was executed and why.

## Current behavior

- Engine resolution is step → workflow → per-work-item choice or project default →
  `config.yml` → discovery `auto`. The per-item/project settings are the config layer
  and are below the workflow setting.
- Model resolution is step → workflow → `config.yml` → `auto`; `auto` leaves model
  selection to the agent.
- Engine/model and usage metrics are stored on step and hook execution records. Engine
  details use these execution records; the engine's reported model replaces the requested
  model when available.
- Fallback notices are run events, but no audit entry is created. Regular users see
  their own audit rows; Superusers and Admins can see repo-wide rows.

## Goals

- Apply the agreed priority to both engine and model: step → workflow → config → auto.
- Preserve and test that per-work-item engine choice and project default are part of the
  config layer, below workflow settings and above the global `config.yml` default.
- Keep unavailable explicit choices on the existing fallback-to-auto path; `auto` for a
  model continues to omit a model choice so the selected agent decides.
- Persist engine, reported model, and usage/cost metrics against the execution that
  produced them. Execution detail surfaces must use those stored facts, not infer actual
  execution details from configuration.
- Keep configured values distinguishable from actual values in any UI that shows both.
- Record each distinct engine/model fallback for a run in the audit trail, with a run
  link and enough detail to explain the requested value, effective behavior/value, and
  reason. For model fallback, record `auto` as the effective behavior immediately; the
  eventual agent-reported model remains on the execution record.
- Attribute these audit entries to Stedra, not to the person who started the run, and
  make these specific run-linked entries visible to users who are allowed to view the
  associated run. Do not expose unrelated system audit entries.
- Keep the existing run notice for immediate feedback and avoid duplicate audit rows for
  repeated identical fallback decisions within a run.

## Non-goals and anti-goals

- Do not change agent discovery order, discovery cadence, or model-listing mechanisms.
- Do not make an unavailable choice silently switch to a lower-priority configured value;
  preserve the existing fallback-to-auto behavior.
- Do not attribute a system-selected fallback to a human actor.
- Do not expand visibility of other system-generated audit entries or the full repo audit.
- Do not replace per-execution metrics with run/work-item configuration values.
- Do not change workflow schemas or add a new per-run model selector.

## Approaches

### Resolution precedence

1. Keep the current resolver: work-item engine below workflow and above global
   `config.yml` defaults. **Chosen:** this is already the requested config-layer
   interpretation and will be pinned with regression tests.
2. Move the work-item engine above the workflow. This would conflict with the requested
   order and is not chosen.

### Fallback audit attribution and visibility

1. Record a system-authored audit event and expose only these run-linked fallback rows to
   users who can view the run. This preserves truthful provenance and limits the
   visibility expansion to the requested event. **Chosen.**
2. Attribute the audit row to the person who started the run. This preserves current
   actor-based audit visibility, but incorrectly implies that the person performed the
   automatic fallback.

## Design

### Resolution

Resolve engine and model independently using these tiers:

1. Step setting.
2. Workflow setting.
3. Config layer.
4. Automatic selection.

For engine config, the config layer consists of the explicit work-item engine choice,
then the project default engine, then the global `config.yml` engine default. An
`auto`/unset work-item or project value falls through to the next config value. If all
are unset/`auto`, use discovery's established agent order. For model config, use the
global `config.yml` model default; `auto` means pass no explicit model and let the
selected agent choose.

An unavailable explicit engine or unverifiable/unavailable explicit model follows the
existing automatic fallback behavior and produces a run notice. The configured
preference and the effective choice remain separate concepts.

### Execution facts and presentation

Store the effective engine and agent-reported model, plus tokens, cost, duration, and
other available metrics, on the step or hook execution record that produced them. Do
not overwrite run/work-item configuration with execution results. Execution details
must read from execution records. If a surface also shows a configured preference, label
it as configured; do not present it as the actual agent/model for a completed execution.
When the agent does not report a model, show it as unavailable rather than substituting
the requested configuration value.

### Audit trail

For each distinct fallback decision in a run, write one audit entry using a Stedra system
actor, action `execution_fallback`, and the associated `repo_id`, `work_item_id` (when
present), and `run_id`. Its detail identifies the fallback kind (`engine` or `model`),
requested value, effective behavior/value, and concise reason. Engine auto-discovery
resolves to a known selected engine, so record that engine. Model fallback records the
effective behavior `auto` immediately; it does not wait for execution completion or
rewrite the audit row with the agent-reported model. That actual model is stored with
the execution. The run notice remains available in the live run log; the audit row is
the durable record.

Audit readers who can view the linked run may see these `execution_fallback` records,
even when they are not allowed to read the complete repo audit. Other system events keep
the current visibility rules. The audit API and UI should provide a clear Stedra actor
label, readable action label, useful summary/detail fields, and CSV export without
misrepresenting the actor as a person or API-token owner.

## Constraints

- Preserve backward compatibility with existing run/step/hook records and API payloads.
- Use the current database audit record and run event mechanisms; no new dependencies.
- Keep fallbacks visible and explicit, with no silent defaults.
- Preserve the current execution-specific metrics and actual engine/model metadata where
  already recorded; fix only gaps or misleading presentation.
- Update the relevant app/API guide where the shipped precedence or audit visibility
  convention changes.

## Acceptance criteria

- Tests prove step settings override workflow, config-layer values, and auto for both
  engine and model; workflow settings override work-item/global config; global config is
  used when higher levels are unset; auto defers to automatic selection.
- Tests prove an unavailable explicit choice follows automatic fallback, with configured
  and effective values kept distinct.
- Tests prove execution records retain the actual engine/model and metrics, and execution
  details render the recorded execution values rather than configuration.
- Tests prove one audit entry per distinct fallback decision is linked to the run and
  correctly identifies Stedra as actor.
- Tests prove a user allowed to view the linked run can read the fallback audit row,
  while unrelated system audit rows and repo-wide audit remain protected by existing
  permissions.
- Focused backend and frontend tests, typecheck, and relevant lint checks pass.
