---
name: compose-tasks
description: Break the current feature's plan into an ordered, dependency-aware task list (tasks.md) grouped by user story. Use after planning, before implementing.
argument-hint: "[extra guidance, e.g. include tests]"
---

# Generate the task list

Guidance from the user (may be empty):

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

1. Run `sted feature paths --json`. Read `plan_file` and `spec_file` (both required — if
   either is missing, say which skill to run first). Read whichever exist of
   `research_file`, `data-model.md`, `contracts/` and `quickstart.md` in the feature folder,
   and the template `tasks.md` in `templates_dir`. Read the constitution at `constitution_file`
   if it exists. Read relevant committed project guidance with `sted feature context
   --purpose tasks`.
2. Take the user stories and their priorities from the spec, and the stack, structure and
   components from the plan.
3. Write tasks in phases:
   1. **Setup** — project structure and tooling the feature needs.
   2. **Foundations** — what every user story depends on. Nothing story-specific here.
   3. **One phase per user story**, in priority order. Each phase has its goal, its
      independent test, and the tasks to finish that story alone: tests (only when the
      spec, plan or user asks for tests, or the constitution requires them) before code,
      then models, services, interfaces and integration.
   4. **Polish** — documentation, cross-cutting improvements, running the quickstart.
4. Every task follows exactly: `- [ ] T001 [P] [US1] Description with exact file path`.
   - IDs run in order (`T001`, `T002`, …).
   - `[P]` only when the task has no dependency on an unfinished task and touches no file
     that another task in the same parallel group touches. Count tests, generated files,
     and shared artifacts among the files touched.
   - `[USn]` on user-story phase tasks only.
   With a memory index, add tasks for each failure mitigation that touches this feature, for
   the tests the standards (`STD-###`) require (even when the spec didn't ask for tests),
   and for any setup or configuration the feature needs. Cite the source in the
   description, e.g. `(mitigates failures/<name>.md)`.
5. In the existing `Dependencies and order` section, record each task's direct
   prerequisites by ID and identify parallel groups by task ID. Order the groups so every
   prerequisite completes before its dependents; tasks that share a file must be sequential
   or combined into one task. Include phase and story dependencies, parallel opportunities,
   and the MVP (usually user story 1 alone). Do not mark work parallel merely because it
   appears in a different story or phase.
6. Write `tasks_file`.

## Report

The task count in total and per story, the parallel opportunities, and the MVP scope.
