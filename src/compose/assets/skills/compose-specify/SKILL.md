---
name: compose-specify
description: Turn a feature description into a specification (specs/NNN-name/spec.md) on its own feature branch. Use to start a new feature from a plain-language description.
argument-hint: "<what the feature should do>"
---

# Write the feature specification

The feature description:

```text
$ARGUMENTS
```

If the description is empty, stop and ask the user what the feature should do.

## Project guidance

The project's requirements, constraints, standards and decisions are the Intention
Foundation documents in `.intention/` on the default branch. Get them only through
`sted feature context`; never look for them under `.compose/`. The command returns the Foundation's `index.md`: a
summary of every document and when to read it. Read further documents only when the index and
the task say they matter, with `sted feature context --purpose <purpose> --document <path>`
(a path from the index, e.g. `goal/problem.md`). `.compose/templates/` holds
only output formats (spec, plan and tasks layouts), never project guidance.

## Steps

1. **Create or locate the feature.** Run:

   ```bash
   sted feature new --json "<the feature description>"
   ```

   Add `--name <short-name>` when a 2–4 word short name is obvious and better than the
   default. The JSON gives `name`, `branch`, `feature_dir`, `spec_file`, `templates_dir`
   and `created`. Inside a sted workflow run this returns the run's feature and creates
   nothing, which is expected. Use these paths for everything below; never invent them.
2. Load `spec.md` from `templates_dir` and keep its section order and headings.
   Run `sted feature context --purpose specify --context "$ARGUMENTS" --json` and use
   the committed Foundation documents it returns. They establish the product's purpose,
   users, goals, constraints and relevant ideas. Don't ask about facts they already settle;
   record conflicts with the feature request explicitly. The spec's own `FR-###` IDs start
   at `FR-001`.
3. Understand the description: actors, actions, data, constraints, and what success looks
   like. Fill the template:
   - **User stories** in priority order. Each must be independently valuable and testable,
     with Given/When/Then acceptance scenarios.
   - **Functional requirements**, each specific and testable (`FR-001` …).
   - **Key entities** when the feature involves data.
   - **Success criteria**: measurable and technology-agnostic (time, rate, count,
     satisfaction), never "the API responds in 200 ms using Redis".
   - **Edge cases, assumptions and out of scope.**
4. Say what and why, never how: no languages, frameworks, APIs, database names or code.
   Write for a business reader.
5. **Unknowns.** Make an informed guess where a reasonable default exists and record it under
   Assumptions. Use `[NEEDS CLARIFICATION: question]` only where the answer changes the
   scope, security or user experience significantly and no default is reasonable — at most
   three markers, the most important first.
6. Write the result to `spec_file`.
7. **Check the quality** of what you wrote and fix what fails (up to three passes):
   - no implementation details; every requirement is testable and unambiguous;
   - success criteria are measurable and technology-agnostic;
   - every user story has acceptance scenarios; edge cases and scope are stated.
   Save this checklist as `checklists/requirements.md` in the feature folder, with each item
   checked or annotated with what is still missing.
8. If clarification markers remain, list each question with two or three suggested answers
   and what each implies. When someone can answer (an interactive session), ask them, then
   update the spec. When no one can answer (a headless run, e.g. `COMPOSE_RUN_ID` is set),
   leave the markers in place for the clarify step.

## Report

The feature name and branch, the spec path, the checklist result, and open questions.
