---
name: compose-analyze
description: Read-only consistency check of the current feature's spec, plan and tasks against each other and the constitution; reports gaps, contradictions and coverage. Use before implementing.
argument-hint: "[areas to focus on]"
---

# Analyze consistency (read-only)

Optional focus:

```text
$ARGUMENTS
```

**Do not modify any file.** This skill only reports.

## Project guidance

The project's requirements, constraints, standards and decisions are the Intention
Foundation documents in `.intention/` on the default branch. Get them only through
`sted feature context`; never look for them under `.compose/`. The command returns the Foundation's `index.md`: a
summary of every document and when to read it. Read further documents only when the index and
the task say they matter, with `sted feature context --purpose <purpose> --document <path>`
(a path from the index, e.g. `goal/problem.md`). `.compose/templates/` holds
only output formats (spec, plan and tasks layouts), never project guidance.

## Steps

1. Run `sted feature paths --json`. Read `spec_file`, `plan_file` and `tasks_file` (all
   three required — if one is missing, name the skill that creates it and stop). Run
   `sted feature context --purpose analyze --context "<feature description>" --json`
   and use the committed Foundation documents it returns.
2. Build an inventory: requirements (`FR-…`) and success criteria from the spec, user
   stories with their acceptance scenarios, the plan's decisions and structure, and every
   task with the requirement or story it serves.
3. Look for:
   - **Duplication** — requirements that say the same thing.
   - **Ambiguity** — vague adjectives without measures ("fast", "secure"), leftover
     placeholders and `[NEEDS CLARIFICATION]` markers.
   - **Underspecification** — requirements with no measurable outcome, stories without
     acceptance scenarios, tasks referring to things defined nowhere.
   - **Foundation conflicts** — a spec, plan or task violates relevant committed
     requirements, constraints, standards or decisions. Report the source path and impact,
     and identify missing tasks for any required mitigation.
   - **Coverage gaps** — requirements with no task, tasks tied to no requirement or story,
     non-functional requirements with no task.
   - **Inconsistency** — terminology drift, entities in the plan missing from the spec (or
     the reverse), task order contradicting dependencies, conflicting technology choices.
4. Rate each finding: CRITICAL (constitution violation, or a core requirement with no
   coverage), HIGH (conflict or ambiguity that would change what is built), MEDIUM, LOW.
   Report at most 50 findings, most severe first.

## Report

A findings table (ID, category, severity, location, summary, recommendation); a coverage
table (requirement → tasks); Foundation issues; and metrics (requirements, tasks,
coverage percentage, critical count). End with next actions: fix CRITICAL issues before
`/compose-implement`, and say which skill to rerun for each. Offer to suggest concrete edits,
but don't apply them.
