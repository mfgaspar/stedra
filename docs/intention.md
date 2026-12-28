# Intention Foundation

The Intention Foundation is what your project has already decided: its goals, limits, vocabulary
and standards, written down so every later feature can use them. It lives as documents under
`.intention/`.

You build it by talking. In one shared **Grill** conversation, the server's coding agent asks
focused questions and updates the documents as decisions become clear. Open **Intention &
Foundation** from the project dashboard (`/p/:repo/foundation`).

## How a session works

```mermaid
flowchart LR
  Start["Describe the intention"] --> Ask["Agent asks a question"]
  Ask --> Answer["You answer"]
  Answer --> Write["Agent updates documents"]
  Write --> Ask
  Write --> Publish["Publish to main"]
  Publish --> Use["Later work uses them"]
  classDef decide fill:#fbe9e3,stroke:#c13a17,color:#0e0e14
  class Answer,Publish decide
```

A document panel beside the conversation shows the current files and what changed in them. The Grill
is a coding-agent session, not a workflow run. It works with every coding agent Stedra supports. You
can start another session once the current one has no queued or running turns.

## Document guidance

Before you start, pick which documents matter for this project. The choice is a starting point, not a completion checklist or an allowlist.

| Document | Minimum | Lean | Shipped defaults | All |
|---|:-:|:-:|:-:|:-:|
| `goal/problem.md` | ✓ | ✓ | ✓ | ✓ |
| `goal/stakeholders.md` | – | ✓ | ✓ | ✓ |
| `goal/requirements.md` | ✓ | ✓ | ✓ | ✓ |
| `goal/open-questions.md` | – | ✓ | ✓ | ✓ |
| `goal/glossary.md` | – | – | – | ✓ |
| `solution/solution.md` | – | ✓ | ✓ | ✓ |
| `solution/architecture.md` | – | ✓ | ✓ | ✓ |
| `failures/fmea.md` | – | – | – | ✓ |
| `product/prd.md` | – | ✓ | ✓ | ✓ |
| `product/ux-standards.md` | – | ✓ | ✓ | ✓ |
| `product/ai-behaviour.md` | – | – | – | ✓ |
| `contracts/api.md` | – | – | ✓ | ✓ |
| `contracts/integrations.md` | – | – | – | ✓ |
| `data/data-model.md` | – | ✓ | ✓ | ✓ |
| `ops/setup-guide.md` | – | ✓ | ✓ | ✓ |
| `ops/delivery.md` | – | – | – | ✓ |
| `engineering/conventions.md` | – | – | ✓ | ✓ |
| `engineering/security-standards.md` | – | – | – | ✓ |
| `engineering/agent-guardrails.md` | – | – | ✓ | ✓ |
| `quality/test-strategy.md` | – | – | ✓ | ✓ |
| `summary.md` | – | ✓ | ✓ | ✓ |
| **Total** | 2 | 11 | 15 | 21 |

Paths are relative to `.intention/`. To choose your own set, select **Custom** in the sheet that
**Review documents** opens, then **Apply selection**; the next turns use it. Documents that already
exist are marked **Covered**. Changing the selection never deletes a document.

## Question coverage

Coverage says how thorough the conversation should be. It is fixed for the session.

| | Optional | Mandatory |
|---|---|---|
| Included documents | priorities; the agent writes the ones that fit | all required |
| Other documents | written when essential | written when useful |
| Each section | as deep as the project needs | answered from evidence, marked not applicable with a reason, or listed as an open question |

**Optional** is the default. **Mandatory** requires the documents currently included by the preset
or Custom selection, rather than all 21 shipped templates. An unknown does not block the
conversation: it is recorded in Open Questions with why it matters and how to find out. The agent's
internal coverage map is not shown as a checklist.

Keep the Foundation about the whole application. Detailed requirements for one feature belong in
that feature's specification.

## Publishing

Session work stays on its own branch, `intention-foundation/grill-…`, in its own worktree. Until you
publish, the default branch is unchanged and workflows don't see the new documents. The panel keeps
a warning while there is something to publish.

```mermaid
flowchart LR
  Session["Session branch"] -->|Publish to main| Check{"Merges cleanly?"}
  Check -->|Yes| Main["In your local main"]
  Check -->|No| Same["Main left untouched"]
  Main --> Context["Feature and bug workflows<br/>can read them"]
```

**Publish to main** commits the session's `.intention/` and constitution (`.stedra/memory/`)
changes and merges them locally. Nothing is pushed. The project folder must have the default branch
checked out, and no turn may be running.

In the document list, each file shows its lines added and removed against the default branch. A
document the default branch doesn't have yet is also tagged **New**.

## How later work uses the documents

The agent keeps `.intention/index.md`: a short project overview, with one row per document saying
what it settles and when to read it. Feature and bug workflows load only that index and the
constitution, then read the documents they need. This keeps context small.

By hand, `sted feature context` prints what a stage would load. Run it from an initialized local
clone of the project (`sted init`; see the [CLI setup guide](cli.md#setup)). Add
`--document <path>` for one document. Without an index, each stage loads the documents the manifest
lists for it; `--all` forces that.

## Good to know

- **Existing documents are respected.** The agent adds to them and points out conflicts with settled
  decisions; it does not silently replace them.
- **Uploads are read-only source material.** They inform decisions and are not copied wholesale into
  documents.
- **New sessions carry on.** They start from the default branch plus the latest session's
  `.intention/` documents, published or not. Other changes stay in the earlier session.
- **Restarts are safe.** Conversation, activity, attachments and usage are saved. A turn cut off by a
  server restart is marked for you to check; it is not replayed.
- **On a phone,** you can hold the conversation and read the documents in the web app.
- **Templates** are in `.stedra/templates/intention/`. The agent keeps their structure.
