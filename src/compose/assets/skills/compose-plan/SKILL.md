---
name: compose-plan
description: Produce the technical implementation plan for the current feature (plan.md, research.md, data-model.md, contracts/, quickstart.md), checked against the project constitution.
argument-hint: "[technical direction, e.g. stack or constraints]"
---

# Plan the implementation

Technical direction from the user (may be empty):

```text
$ARGUMENTS
```

## Project guidance

The project's requirements, constraints, standards and decisions are the Intention
Foundation documents in `.intention/` on the default branch. Get them only through
`sted feature context`; never look for them under `.compose/`. The command returns the Foundation's `index.md`: a
summary of every document and when to read it. Read further documents only when the index and
the task say they matter, with `sted feature context --purpose <purpose> --document <path>`
(a path from the index, e.g. `goal/problem.md`). `.compose/templates/` holds
only output formats (spec, plan and tasks layouts), never project guidance.

## Steps

1. Run `sted feature paths --json`. Read `spec_file` (required — if it is missing, stop
   and tell the user to run `/compose-specify`), and the plan template `plan.md` in
   `templates_dir`. Run `sted feature context --purpose plan --context "<feature description>"
   --json` and use the committed Foundation documents it returns for application
   architecture, stack, decisions and conventions.
2. If the spec still has `[NEEDS CLARIFICATION]` markers on things that change the design,
   say so; in an interactive session suggest `/compose-clarify` first, otherwise proceed and
   state your assumptions.
3. Write `plan_file` from the template:
   - **Technical context**: language, dependencies, storage, testing, platform, project
     type, performance goals, constraints, scale. Follow the user's direction and the
     repository's existing choices; mark real unknowns `NEEDS CLARIFICATION`.
   - **Foundation alignment**: note any relevant conflict with committed Foundation
     requirements, architecture, decisions or conventions, and explain how the plan
     handles it. Follow the established project stack unless the user changes it.
4. **Phase 0 — research.** For every unknown and every key technology choice, decide and
   record in `research_file`: the decision, the rationale, the alternatives considered.
   Don't re-research what an accepted ADR settled: cite it. Mark a new application-level
   decision `Proposed ADR` and suggest that the user discuss recording it in the Intention
   Foundation Grill. When subagents are available, delegate only bounded, independent
   research questions where parallel work saves meaningful time. Give each agent the
   question, relevant constraints, and expected evidence; have it return findings and
   sources without editing shared artifacts. Keep coupled choices, continuous code traces,
   and trivial research in the main session. Verify and synthesize the findings yourself,
   then write `research_file` and the other plan artifacts. If subagents are unavailable,
   do the research in the main session.
   Look at the existing code to stay consistent with it. Resolve every
   `NEEDS CLARIFICATION` in the technical context.
5. **Phase 1 — design**, in the feature folder:
   - `data-model.md`: entities, fields, relationships, validation rules, state changes;
   - `contracts/`: the interfaces the feature exposes (API endpoints, CLI commands, events,
     public functions), one file per interface, in the format that fits the project;
   - when relevant Foundation documents exist: follow their data, API and UX guidance;
     note conflicts rather than silently overriding it;
   - `quickstart.md`: how to run and check the feature end to end.
   Skip a file only when it clearly doesn't apply, and say why in the plan.
6. Fill in the project structure with the real directories, and re-check Foundation
   alignment against the design.
7. Save all files. Use paths relative to the repository root inside documents.

## Report

The plan path and every file created, the key decisions, the and the Foundation alignment result.
