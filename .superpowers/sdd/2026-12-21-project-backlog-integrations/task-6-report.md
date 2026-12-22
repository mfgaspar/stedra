# Task 6 — Project connections in Setup and Import

## Status

Completed. Setup and Import now use the project-scoped backlog connection list as the complete set of selectable sources. Every returned connection appears independently, including multiple connections of the same kind, and each is labeled with its configured display name.

## Implementation

- Removed the unused static provider choices from project setup and import metadata.
- Removed provider-kind display-name fallbacks from Import; names in the connection list and backlog header now match each connection's configured name.
- Kept the selected connection ID as the backlog, imported-key, review, and import selector. Added a type comment clarifying that the API's `provider` selector carries an opaque project integration ID.
- Removed the legacy `backlog_providers` allow-list from the settings fixture. Setup tests still provide an empty legacy allow-list to verify it does not constrain the returned connections.
- Preserved import-source labels in audit descriptions independently of the removed selector choices.
- Confirmed both empty states link to `/p/:repo/settings?tab=integrations` and neither screen requests a backlog when the connection list is empty.
- Kept the shared web/Electron UI and the existing mobile import-only flow; no native-mobile or manual-creation surfaces were added. The application guide already describes these behaviors, so no documentation update was needed.

## Verification

Focused TDD first reproduced the configured-name defect (`Jira` displayed instead of the connection's `Finance tracker` name). After the fix:

- `npm test -- src/features/project-new/__tests__/ProjectSetupScreen.test.tsx src/features/work-item-new/__tests__/workItemNew.test.tsx` — passed, 71 tests.
- Those tests plus `src/features/execution/__tests__/logLines.test.ts` — passed, 82 tests.
- `npm run typecheck` — passed.
- ESLint on all changed TypeScript files — passed.
- `git diff --check` — passed.

## Self-review and concerns

Setup and Import both exercise two same-kind connections with distinct IDs and names. Tests verify the selected ID reaches backlog fetch, imported-key lookup, review, and import requests; empty connection lists render the settings link without requesting backlog data. The selected source remains the only source used through the flow.

No outstanding concerns.

Commit message: `feat: show only configured project backlogs`
