# Intention Foundation

The Intention Foundation is the project's set of guidance documents under `.intention/`.
Create and update them in one shared **Grill** conversation with the server's configured
coding agent: Claude Code or Copilot through their SDKs, or Cursor, Codex or Antigravity
through their CLIs. Open **Intention Foundation** from the project dashboard at
`/p/:repo/foundation`.

The Grill is a coding-agent session, not a workflow run. Start with an intention, then discuss
the project in the conversation. The agent asks focused questions and updates useful documents
as decisions become clear. A document panel beside the conversation shows the current
Foundation files and their contents. You can start another Grill session after the current
session has no queued or running turns.

## Document guidance

Choose a preset as a starting selection, or choose **Custom** to edit the included documents in
the Guidance sliding sheet opened by **Review documents**. The Workspace document list stays in
the side panel. The selection is not a completion checklist or an allowlist. Included and
not-included paths are shown in separate groups; selecting a path switches the same sheet to its
read-only preview when content exists, and **Back to Guidance** returns to the list. Paths whose
`.intention/` files already exist in the current workspace are marked **Covered**, regardless of
whether they are included in the selected guidance. Apply saves a Custom selection for the current
session, and the next Grill turns use it. A new session starts from a named preset unless you
apply a new Custom selection.

In **Optional** coverage, included documents are priorities, not an allowlist: the agent should
create only documents that fit the project and may still create an essential document outside the
selection. In **Mandatory** coverage, every included document is required; not-included documents
are not required but may still be created when useful. Changing the selection never deletes
existing documents.

Question coverage is a separate per-session choice. **Optional** is the default and keeps the
adaptive conversation above. **Mandatory** requires the documents currently included by the
preset or Custom selection, rather than all 21 shipped templates. Each meaningful section in
those documents is grounded in project evidence, explicitly marked not applicable with a reason,
or recorded as an unknown in Open Questions with why it matters and how to investigate it.
Unknowns do not block the conversation. The choice is fixed for the session, and its internal
coverage map is not shown as a checklist. The Grill captures application-level capabilities and
boundaries; detailed functional requirements for individual features remain in their feature
specifications.

Paths below are relative to `.intention/`.

### Lean

**Include:**

`goal/problem.md`, `goal/stakeholders.md`, `goal/requirements.md`,
`goal/open-questions.md`, `solution/solution.md`,
`solution/architecture.md`, `product/prd.md`, `product/ux-standards.md`,
`data/data-model.md`, `ops/setup-guide.md`,
`summary.md`.

**Omit from this reference:** `goal/glossary.md`, `failures/fmea.md`,
`product/ai-behaviour.md`, `contracts/api.md`,
`contracts/integrations.md`, `engineering/conventions.md`,
`quality/test-strategy.md`, `engineering/security-standards.md`,
`ops/delivery.md`, `engineering/agent-guardrails.md`.

### Minimum

**Include:** `goal/problem.md`, `goal/requirements.md`.

**Omit from this reference:** `goal/stakeholders.md`, `goal/open-questions.md`,
`goal/glossary.md`, `solution/solution.md`,
`failures/fmea.md`, `solution/architecture.md`,
`product/prd.md`, `product/ux-standards.md`, `product/ai-behaviour.md`,
`contracts/api.md`, `contracts/integrations.md`, `data/data-model.md`,
`ops/setup-guide.md`, `engineering/conventions.md`, `quality/test-strategy.md`,
`engineering/security-standards.md`, `ops/delivery.md`,
`engineering/agent-guardrails.md`, `summary.md`.

### Shipped defaults

**Include:** `goal/problem.md`, `goal/stakeholders.md`, `goal/requirements.md`,
`goal/open-questions.md`, `solution/solution.md`,
`solution/architecture.md`, `product/prd.md`,
`product/ux-standards.md`, `contracts/api.md`, `data/data-model.md`,
`ops/setup-guide.md`, `engineering/conventions.md`, `quality/test-strategy.md`,
`engineering/agent-guardrails.md`, `summary.md`.

**Omit from this reference:** `goal/glossary.md`, `failures/fmea.md`,
`product/ai-behaviour.md`, `contracts/integrations.md`,
`engineering/security-standards.md`, `ops/delivery.md`.

### All

Include all 21 document templates in the reference.

## Working with documents

- The agent keeps `.intention/index.md` current: a short project overview and one row per
  document (what it settles, when to read it). Feature and bug workflows load only that index
  (plus the constitution) through `compose feature context`; the coding agent then reads
  other documents it needs with `--document <path>`. A project without an index falls back to
  the manifest's documents for each stage, and `--all` forces that.

- Templates are shipped in `.compose/templates/intention/`. The agent should read the
  relevant template before creating a document and preserve its structure and front matter.
- Existing `.intention/` content is context to preserve, not a reason to rewrite everything.
  Surface conflicts with settled decisions instead of silently replacing them.
- Uploaded files are read-only source material. They can inform decisions but should not be
  copied wholesale into Foundation documents.
- Grill work takes place in an isolated project worktree on a
  `intention-foundation/grill-…` branch. The panel shows that worktree while a session is
  active; the default branch remains unchanged.
- When a turn completes with documents written, the chat says so under the changed files and the
  **Publish to main** button blinks for 5 seconds (once per new change, not when reopening).
- While the session has documents main does not (`unpublished` in the session view), the
  documents panel keeps a warning that they are not on main yet, until they are published.
- Each document in the panel shows its lines added and removed against the default branch; a document main does not have yet also carries a **New** tag, which goes away once the agent edits it again. Unchanged documents show nothing.
- **Publish to main** (in the documents panel) commits the session's `.intention/` and `.compose/memory/` (constitution) changes and
  merges the session branch into the default branch, locally. Nothing is pushed. It needs the
  project folder to have the default branch checked out and no turn running; on a conflict the
  merge is aborted and the default branch is left untouched.
- A new Grill session starts from the default branch and carries forward the `.intention/`
  documents from the latest prior Grill worktree, including documents that have not been
  committed. Other workspace changes are not carried forward, and the previous worktree is
  left unchanged.
- Grill turns, activity, attachments, and usage are persisted. A turn interrupted by a server
  restart is marked for reconciliation rather than silently replayed.

The responsive mobile companion can inspect the conversation and documents; authoring is
available in the desktop and web layouts.
