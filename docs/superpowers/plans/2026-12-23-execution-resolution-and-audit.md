# Execution Resolution and Fallback Audit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pin the requested engine/model precedence, ensure execution views report stored execution facts, and make each distinct automatic fallback visible in the run and audit trail.

**Architecture:** Preserve the existing resolver order: step setting, workflow setting, work-item/run engine setting where applicable, global config default, then automatic selection. Keep requested configuration separate from the engine/model and metrics stored on each execution. Emit a system-authored, run-linked audit row for each distinct fallback and narrowly include that action in audit results for users who can view runs.

**Tech Stack:** Python, Pydantic, SQLite, FastAPI, pytest; React, TypeScript, Vitest, ESLint.

**Spec:** [../specs/2026-12-23-execution-resolution-and-audit-design.md](../specs/2026-12-23-execution-resolution-and-audit-design.md)

## Global Constraints

- Selection priority is step → workflow → config → auto.
- Per-work-item engine choice and project default are part of config, below workflow and above the global `config.yml` default.
- `model: auto` lets the selected agent choose its model.
- Unavailable explicit engine/model values preserve the existing fallback-to-auto behavior and remain visible.
- Persist engine, reported model, and usage/cost metrics on the execution record that produced them; do not infer actual execution details from configuration.
- Audit entries for these fallbacks use Stedra as actor and are visible only as the specific run-linked fallback action to users allowed to view that run.
- Do not change agent discovery order, refresh cadence, or model-listing mechanisms; add no dependencies.

## Review Focus

- A step override must beat workflow, item/config, and global defaults for both engine and model — pin in Task 1.
- A workflow engine must beat work-item and project engine settings, while those config values beat the global engine default in their established order — pin in Task 1.
- Automatic or failed model selection must never be shown as the configured model when the execution reports no model — pin in Task 1.
- Repeated identical fallback decisions in loops or retries must not flood the audit trail — pin in Task 2.
- A run viewer may see fallback audit entries but must not gain access to unrelated system audit entries or the full repo audit — pin in Task 2.

---

### Task 1: Pin Selection Precedence and Execution Facts

**Files:**
- Modify: `tests/unit/test_runner_basic.py`
- Modify: `tests/unit/test_work_items.py`
- Modify: `app/src/features/execution/__tests__/ExecutionScreen.test.tsx`
- Modify: `app/src/features/execution/__tests__/StepLog.test.tsx`
- Modify: `app/src/features/execution/pipeline.ts`
- Modify: `app/src/features/execution/StepLog.tsx`
- Modify: `docs/workflow-reference.md`
- Modify: `docs/app.md`

**Interfaces:**
- Consumes: `RunContext.engine_settings(step, scope)` from `src/stedra/runner/runner.py`; execution metrics on `StepExec` and `RunStep`.
- Produces: regression coverage and user-facing documentation for the existing precedence and execution-specific engine/model values.

- [ ] **Step 1: Add resolver precedence and execution-facts regression tests**

Add `test_engine_and_model_precedence_is_step_workflow_then_config` in `tests/unit/test_runner_basic.py`. Configure distinguishable available engines and models. Assert:
  - a step engine/model wins over workflow and config;
  - workflow engine/model wins over the work-item `run_engine` and global config;
  - with workflow unset, the work-item engine wins over the project default, which wins over global `defaults.engine`;
  - with all higher engine settings unset, global `defaults.engine` is used;
  - `model: auto` passes `None` to the adapter.

Extend `test_engine_from_item_then_repo` in `tests/unit/test_work_items.py` to assert an explicit item engine wins over the project default, and an `auto` item falls back to the project default.

- [ ] **Step 2: Add an execution-details regression**

Extend the execution metrics coverage in `app/src/features/execution/__tests__/ExecutionScreen.test.tsx` with an execution whose stored engine/model differ from the workflow/config values. Assert the execution row shows the stored engine/model and its stored token/cost metrics, not the configured values; when the execution model is `null`, assert the UI does not substitute the configured model.

Add a `StepLog` regression in `app/src/features/execution/__tests__/StepLog.test.tsx` where the workflow defines an engine/model but the completed execution records a fallback engine and `model: null`. Assert the log header shows the execution's engine and `Model: Unavailable`, not the configured model.

- [ ] **Step 3: Run the focused regressions**

Run: `pytest -q tests/unit/test_runner_basic.py::test_engine_and_model_precedence_is_step_workflow_then_config`
Run: `pytest -q tests/unit/test_work_items.py::test_engine_from_item_then_repo`
Run from `app/`: `npx vitest run src/features/execution/__tests__/ExecutionScreen.test.tsx -t 'execution details use stored execution values'`
Run from `app/`: `npx vitest run src/features/execution/__tests__/StepLog.test.tsx -t 'does not substitute configured model for missing execution model'`
Expected: precedence and metric tests pass; the StepLog regression fails until execution-specific display stops falling back to workflow configuration.

- [ ] **Step 4: Implement only discrepancies exposed by the tests**

Keep the resolver's current precedence if the tests confirm it. In `pipeline.ts`, do not use literal workflow engine/model values as actual values when an execution record exists; in `StepLog.tsx`, use the effective execution engine and the execution's reported model only. Do not treat `engine_started.model` (the requested model) as an actual model; show `Unavailable` when an executed step has no reported model. Keep configured values available for steps that have not executed.

- [ ] **Step 5: Update engine/model precedence and execution detail guidance**

Update the engines-and-models section in `docs/workflow-reference.md` and the work-item/run details in `docs/app.md` to document the hierarchy, the per-item/project engine settings' config-layer position, `auto` model behavior, and that displayed engine/model/metrics describe each execution.

- [ ] **Step 6: Verify Task 1**

Run: `pytest -q tests/unit/test_runner_basic.py`
Run: `pytest -q tests/unit/test_work_items.py::test_engine_from_item_then_repo`
Run from `app/`: `npx vitest run src/features/execution/__tests__/ExecutionScreen.test.tsx`
Run from `app/`: `npx vitest run src/features/execution/__tests__/StepLog.test.tsx`
Run from `app/`: `npm run typecheck`
Expected: all selected tests and typecheck pass.

- [ ] **Step 7: Commit Task 1**

Commit the tests, any narrowly required correction, and documentation as `test: pin execution selection and provenance`.

### Task 2: Record and Scope Fallback Audit Events

**Files:**
- Modify: `src/stedra/runner/runner.py`
- Modify: `src/stedra/access/audit.py` (only if needed to compose action visibility with existing filters)
- Modify: `src/stedra/api/routes_audit.py`
- Modify: `src/stedra/access/principal.py` (only if a shared Stedra system principal is needed)
- Modify: `tests/unit/test_runner_basic.py`
- Modify: `tests/unit/test_api_access.py`
- Modify: `docs/api.md`

**Interfaces:**
- Consumes: `RunContext._selection_notice(kind, requested, effective, message)` and existing `audit.record(...)`.
- Produces: an `execution_fallback` audit row with `actor_id="stedra"`, `actor_name="Stedra"`, `repo_id`, `run_id`, optional work-item id, and detail `{kind, engine?, requested, effective, reason}`. Include `engine` for model fallback; set its `effective` to `"auto"` immediately.
- Visibility: retain existing audit restrictions except that the `execution_fallback` action is included for callers allowed to read the linked run; apply the existing action, work-item, date, and pagination filters to these rows.

- [ ] **Step 1: Add a failing runner audit test**

Add a test in `tests/unit/test_runner_basic.py` that triggers one unavailable-engine fallback and one unavailable-model fallback. Query audit entries and assert each distinct fallback produces an entry linked to the run, attributed to Stedra, with the correct requested/effective values and reason. Repeat an identical fallback through a repeated step and assert it creates no duplicate row.

- [ ] **Step 2: Run the runner audit test and verify it fails**

Run: `pytest -q tests/unit/test_runner_basic.py -k fallback_audit`
Expected: FAIL because fallback currently emits run notices only.

- [ ] **Step 3: Implement audit recording at fallback selection**

Extend the existing fallback-notice path in `RunContext._selection_notice` to record the fallback once per existing deduplication key. Keep the existing run notice. Use a Stedra system actor, include run/repo/work-item linkage when present, and keep model effective behavior as `auto` rather than waiting for the actual model.

- [ ] **Step 4: Add failing audit visibility tests**

In `tests/unit/test_api_access.py`, create linked fallback and unrelated system audit rows. Assert an ordinary authenticated run viewer sees the fallback rows, does not see unrelated system rows, and still cannot see another person's ordinary audit row. Assert `repo`, `user`, `action`, `work_item`, date, and cursor filters remain effective for fallback rows, including an explicit Stedra actor filter.

- [ ] **Step 5: Run the audit visibility tests and verify they fail**

Run: `pytest -q tests/unit/test_api_access.py -k 'fallback_audit or audit_visibility'`
Expected: FAIL because `/audit` currently filters non-Superusers to their own actor rows.

- [ ] **Step 6: Implement narrowly scoped audit visibility**

Update the audit query route/helper to include only `execution_fallback` rows visible through the existing run-read policy, while preserving all current access and filter behavior for other actions. Ensure `user=` filtering does not accidentally expose unrelated actor rows or remove the intended fallback rows unless an explicit actor filter excludes Stedra.

- [ ] **Step 7: Document the audit contract**

Update the `Audit` section in `docs/api.md` with the `execution_fallback` action, Stedra attribution, detail fields, model `auto` semantics, and narrow visibility exception.

- [ ] **Step 8: Verify Task 2**

Run: `pytest -q tests/unit/test_runner_basic.py tests/unit/test_api_access.py`
Expected: all selected backend tests pass.

- [ ] **Step 9: Commit Task 2**

Commit implementation, tests, and API documentation as `feat: audit engine and model fallbacks`.

### Task 3: Present Fallback Audit Records in the UI

**Files:**
- Modify: `app/src/features/audit/meta.ts`
- Modify: `app/src/features/audit/describe.ts`
- Modify: `app/src/features/audit/__tests__/describe.test.ts`
- Modify: `app/src/features/audit/__tests__/AuditScreen.test.tsx`
- Modify: `app/src/features/audit/AuditFiltersBar.tsx` (only if the system-actor filter needs explicit registration)
- Modify: `docs/app.md`

**Interfaces:**
- Consumes: backend `execution_fallback` audit shape and `actor_id="stedra"`.
- Produces: readable action, Stedra actor label, requested/effective/reason details, and an action filter option; preserves existing audit table, mobile cards, details disclosure, and CSV behavior.

- [ ] **Step 1: Add failing audit description tests**

In `app/src/features/audit/__tests__/describe.test.ts`, assert `execution_fallback` has a readable action label, a concise summary naming the fallback kind and effective behavior/value, and labeled detail fields for the requested value and reason.

- [ ] **Step 2: Run the audit description test and verify it fails**

Run from `app/`: `npx vitest run src/features/audit/__tests__/describe.test.ts`
Expected: FAIL because the action and Stedra actor are not currently recognized.

- [ ] **Step 3: Add a failing audit-screen visibility/presentation test**

In `app/src/features/audit/__tests__/AuditScreen.test.tsx`, serve a Stedra-authored fallback row and assert the row displays the Stedra actor label, readable fallback summary, and expandable details; assert the action is available in filters.

- [ ] **Step 4: Run the audit-screen regression and verify it fails**

Run from `app/`: `npx vitest run src/features/audit/__tests__/AuditScreen.test.tsx`
Expected: FAIL until the new action and actor are represented in the audit UI.

- [ ] **Step 5: Implement audit presentation**

Register `stedra` as a system actor labelled “Stedra”; add `execution_fallback` to the action labels and filter options; add readable summaries and detail labels for `kind`, `requested`, `effective`, and `reason`. Reuse existing audit components and styling.

- [ ] **Step 6: Update the app guide**

Update the Audit row in `docs/app.md` to describe the narrowly visible run-linked fallback entries without implying that other repo-wide audit rows are visible to regular users.

- [ ] **Step 7: Verify Task 3**

Run from `app/`: `npx vitest run src/features/audit/__tests__/describe.test.ts src/features/audit/__tests__/AuditScreen.test.tsx`
Run from `app/`: `npm run typecheck`
Run from `app/`: `npx eslint src/features/audit/meta.ts src/features/audit/describe.ts src/features/audit/__tests__/describe.test.ts src/features/audit/__tests__/AuditScreen.test.tsx src/features/audit/AuditFiltersBar.tsx`
Expected: selected tests, typecheck, and ESLint pass.

- [ ] **Step 8: Commit Task 3**

Commit UI, tests, and app documentation as `feat: show execution fallbacks in audit`.
