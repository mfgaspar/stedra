# Task 7 Implementation Report

**Status:** Complete
**Commit:** `2244329 docs: document project-owned backlog integrations`

## Delivered

- The demo seeder now creates or updates the **Planning API** webhook as a project-owned
  connection on `billing-engine-v2`; it is no longer a server-global hook.
- The regular demo server starts the local fixture and routes only the fixed
  `https://planning.example.test/api/issues` demo URL to it. This adapter is confined to
  `app/dev/demo`; production HTTPS, DNS, and outbound-address validation remain unchanged.
  `--seed-only` saves the project connection without starting the fixture.
- Updated demo setup documentation and the API, CLI, app, and in-app handbook guides to explain
  provider setup, `secret_env` references, complete-only source visibility, cloud-adapter
  boundaries, webhook limits, and migrating retired `server.backlog_hooks` settings.
  Corrected stale sample-backlog descriptions.
- Regenerated `docs/openapi.json`; it includes the project integration CRUD and test-connection
  endpoints.
- Added tests for seeded project ownership, fixture transport isolation and live demo backlog
  retrieval, plus documentation assertions. The new assertions were run before implementation
  and failed as expected.

## Validation

- `uv run pytest -q tests/unit/test_db.py tests/unit/test_api_access.py tests/unit/test_dashboard.py tests/unit/test_integrations.py tests/unit/test_backlog_integrations.py tests/unit/test_demo_webhook.py tests/unit/test_release_docs.py` — **131 passed**
- `npm test -- src/features/settings/__tests__/RepoSettingsScreen.test.tsx src/features/project-new/__tests__/ProjectSetupScreen.test.tsx src/features/work-item-new/__tests__/workItemNew.test.tsx src/features/documentation/__tests__/DocumentationScreen.test.tsx` — **4 files, 103 tests passed**
- `npm run typecheck` — **passed**
- `uv run ruff check` on changed Python source and test files — **passed**
- `git diff --check` — **passed**
- Release-doc validation confirmed the committed OpenAPI copy matches the generated schema and all relative documentation links resolve.
- Worktree was clean after commit.

## Self-review and concerns

The fixture adapter is restricted to the exact demo URL and is installed/restored only by the
demo server. A test confirms that a loopback HTTP URL still fails through the production request
validator. Documentation no longer describes sample backlog providers or the retired global
hook as supported. No outstanding concerns; the unrelated skill-runner failures noted in the
brief were not pursued.

## Fix round 1/5

**Status:** Complete
**Commit:** A separate fix commit follows the original Task 7 commit `2244329`.

### Delivered

- Added an explicit `409` response description to the work-item import route's OpenAPI metadata:
  `Backlog integration is incomplete.`
- Regenerated `docs/openapi.json`; the import operation now lists the documented `409`.
- Added a release-doc assertion for the published response and an API test confirming an incomplete
  project connection returns `409` with the existing response detail.

### Validation

- `uv run pytest -q tests/unit/test_release_docs.py::test_import_openapi_documents_incomplete_connection_response tests/unit/test_dashboard.py::test_import_rejects_incomplete_project_connection`
  — **1 passed, 1 failed as expected before implementation**; the OpenAPI assertion failed because
  the response was missing, while the API behavior test passed.
- `uv run python -c "import json; from compose.api.app import create_app; print(json.dumps(create_app().openapi(), indent=2, sort_keys=True))" > docs/openapi.json`
  — **passed**; generated OpenAPI includes response `409`.
- `uv run pytest -q tests/unit/test_release_docs.py tests/unit/test_dashboard.py` — **44 passed**
- `uv run ruff check src/compose/api/routes_dashboard.py tests/unit/test_dashboard.py tests/unit/test_release_docs.py`
  — **passed**
- `git diff --check` — **passed**

### Self-review and concerns

The route already returned `409` for incomplete project connections; the fix documents that
existing behavior without changing runtime semantics. The published JSON is verified against the
generated OpenAPI schema by `test_openapi_copy_is_current`. No outstanding concerns.
