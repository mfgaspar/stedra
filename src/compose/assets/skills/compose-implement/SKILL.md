---
name: compose-implement
description: Implement the current feature by working through tasks.md phase by phase, checking off each task as it is done. Use after tasks (and ideally analyze).
argument-hint: "[scope, e.g. a phase or user story]"
---

# Implement the feature

Optional scope from the user (e.g. "only user story 1"):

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

1. Run `sted feature paths --json`. Read `tasks_file` and `plan_file` (both required —
   name the missing skill and stop if not). Read `data-model.md`, `contracts/`,
   `   research_file` and `quickstart.md` in the feature folder when they exist. Run
   `sted feature context --purpose implement --context "<feature description>" --json`
   and use its committed Foundation documents as the project's requirements and conventions.
2. **Checklists.** If `checklists_dir` has checklists, count unchecked items per file. If
   any are incomplete: in an interactive session, show the table and ask whether to
   continue; in a headless run (e.g. `COMPOSE_RUN_ID` is set), continue and mention it in
   the report.
3. **Project setup.** Make sure ignore files fit the stack in the plan (e.g. `.gitignore`
   entries for build output and dependencies). Add only what is missing.
4. Work through the tasks in phase order, within the requested scope:
   - follow the task-level dependencies and parallel groups in `tasks_file`; never start a
     task before its prerequisites are complete;
   - use available subagents for a parallel group only when its tasks are ready, have
     non-overlapping file ownership (including tests and shared artifacts), and the work is
     substantial enough to benefit from delegation. Assign each agent only its group's
     bounded tasks and files. If tasks share files, need each other's output, or are too
     small or tightly coupled to delegate, execute them sequentially in the main session;
   - keep task-list updates and shared artifacts under the main agent's ownership. After a
     parallel group finishes, integrate its results, run relevant checks, and update the
     completed tasks before starting dependent groups. If a task fails, leave it unchecked
     and do not start its dependents; unrelated ready tasks may continue;
   - when subagents are unavailable, execute the same dependency-ordered work in the main
     session;
   - when tests are part of the tasks, write them first and see them fail;
   - follow the plan's structure and decisions and relevant committed Foundation documents;
   - after finishing each task, mark it `- [x]` in `tasks_file` immediately.
5. After each phase, run the project's tests and checks if it has them, and fix failures
   before moving on. If a task cannot be done, stop that line of work, leave it unchecked,
   and explain why — don't skip silently.
6. At the end, confirm every task in scope is checked, the tests pass, and the feature
   matches the spec's acceptance scenarios. Run the steps in `quickstart.md` if practical.

Do not commit, push or open pull requests unless the user asks; leave the changes in the
working tree.

## Report

Tasks completed (and any left, with reasons), tests run and their result, files changed,
and anything the user should check by hand.

If asked for the `COMPOSE_VERIFICATION:` report, add one plain-text line with that prefix
followed by a JSON array, for example:

```text
COMPOSE_VERIFICATION: [{"task_id":"T027","disposition":"blocked","reason":"Safari.app is not accessible here","next_action":"Run the quickstart in Safari.app and record the results"}]
```

List only tasks still unchecked. Use `retryable` only after identifying a concrete
next attempt with tools that are available now, such as retrying a timed-out check or
using an available runner. Otherwise use `blocked` and explain what the user must do
or provide. Do not mark an unperformed or failed check as passed.
