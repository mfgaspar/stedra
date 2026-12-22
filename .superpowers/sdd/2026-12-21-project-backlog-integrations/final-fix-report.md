# Project Backlog Integrations — Final Fix Report

Reviewed head: `270664104a7f78a238b7ba920fa8d6bcdc16ee4a`

Branch: `sdd/project-backlog-integrations`

## Findings addressed

1. **Secret reference namespace.** Shared server-side validation now accepts only syntactically
   valid environment-variable names beginning `COMPOSE_INTEGRATION_`. Create and update routes
   reject references such as `COMPOSE_API_TOKEN`; runtime resolution and completeness checks use
   the same validation, including webhook integrations. Errors explain the required prefix
   without echoing a submitted credential or resolving an unrelated server variable. Missing
   correctly prefixed values remain manageable and incomplete.
2. **Provider filters.** Jira accepts an optional bounded `jql_filter`; Azure DevOps accepts an
   optional bounded `wiql_query` condition; GitHub accepts `state: open | closed | all` and
   defaults to `open`. The Jira/Azure conditions remain grouped within the configured project,
   fixed cloud hosts and adapter paging/output limits remain unchanged, and GitHub pull requests
   remain excluded. Settings forms expose the new controls and retain defaults when filters are
   omitted. API, UI, and handbook documentation was updated.

## Verification

Commands were run from the worktree root unless noted.

### Backend tests

Command:

```bash
cd .worktrees/project-backlog-integrations && uv run pytest -q tests/unit/test_db.py tests/unit/test_api_access.py tests/unit/test_dashboard.py tests/unit/test_integrations.py tests/unit/test_backlog_integrations.py tests/unit/test_demo_webhook.py tests/unit/test_release_docs.py
```

Output:

```text
143 passed in 39.34s
```

### App tests

Command:

```bash
cd .worktrees/project-backlog-integrations/app && npm test -- --run src/features/settings/__tests__/RepoSettingsScreen.test.tsx src/features/project-new/__tests__/ProjectSetupScreen.test.tsx src/features/work-item-new/__tests__/workItemNew.test.tsx src/features/documentation/__tests__/DocumentationScreen.test.tsx
```

Output:

```text
Test Files  4 passed (4)
Tests      104 passed (104)
Duration   6.79s
```

### Type checks and lint

Commands and results:

- `cd .worktrees/project-backlog-integrations/app && npm run typecheck` — passed
  (`tsc -b --noEmit`, exit code 0).
- `cd .worktrees/project-backlog-integrations/app && npx eslint src/features/settings/IntegrationForm.tsx src/features/settings/IntegrationsPanel.tsx src/features/settings/__tests__/RepoSettingsScreen.test.tsx src/api/types.ts src/ui/index.ts src/test/msw/handlers.ts`
  — passed, no diagnostics.
- `cd .worktrees/project-backlog-integrations && uv run ruff check src/compose/workitems/integrations src/compose/api/routes_integrations.py tests/unit/test_backlog_integrations.py tests/unit/test_integrations.py tests/unit/test_dashboard.py tests/unit/test_db.py tests/unit/test_release_docs.py && uv run mypy src/compose/workitems/integrations src/compose/api/routes_integrations.py`
  — `All checks passed!`; `Success: no issues found in 8 source files`.
- `cd .worktrees/project-backlog-integrations && git diff --check` — passed with no output.

## Notes

- `cd .worktrees/project-backlog-integrations/app && npm run lint -- --no-warn-ignored src/features/settings/IntegrationForm.tsx src/features/settings/IntegrationsPanel.tsx src/features/settings/__tests__/RepoSettingsScreen.test.tsx src/api/types.ts src/ui/index.ts`
  exited 0 with one warning in unchanged `app/src/features/grill/GrillScreen.tsx:136:9`
  (`react-hooks/exhaustive-deps`); targeted ESLint on changed app files is clean.
- `cd .worktrees/project-backlog-integrations && uv run ruff format --check src/compose/workitems/integrations src/compose/api/routes_integrations.py tests/unit/test_backlog_integrations.py tests/unit/test_integrations.py tests/unit/test_dashboard.py tests/unit/test_db.py tests/unit/test_release_docs.py`
  exited 1 with `10 files would be reformatted`. The suggestions include pre-existing formatting
  in unrelated sections; no wholesale formatting was applied to avoid unrelated changes. Ruff
  lint and mypy pass.
- One new commit was created after the fixes; its hash is included in the completion response.
