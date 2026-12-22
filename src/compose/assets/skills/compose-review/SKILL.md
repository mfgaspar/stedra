---
name: compose-review
description: Reviews a completed feature or bug change against its spec, plan, and tasks; assesses code quality and delivery risk, writes review.md, and flags critical or high findings before a pull request.
argument-hint: "[optional review focus; does not narrow required coverage]"
---

# Review code and quality before a pull request

Optional focus from the user:

```text
$ARGUMENTS
```

The focus may add attention, but never narrows review of the implementation, convergence
changes, requirements, plan decisions, or tasks.

This is a read-only review. Do not edit implementation code, tests, `spec.md`, `plan.md`,
or `tasks.md`. Write the report only to `review.md` in the current feature folder. Do not
commit, push, open a pull request, or claim a check passed without evidence.

## Review

1. Run `sted feature paths --json`. Read `spec_file`, `plan_file`, and `tasks_file`;
   if any is missing, report the missing artifact and stop without a clear review status.
   Read the filled constitution if present. Get applicable project requirements and
   conventions with `sted feature context --purpose implement`.
2. Establish the reviewed change from the current feature worktree: inspect
   `git status --short`, the diff against the worktree's current `HEAD`, and every
   untracked changed file. Review the final changes made during implementation and
   convergence, not just the latest step. If the change boundary or base cannot be
   established, state the limitation and lower confidence; do not silently review an
   unrelated or incomplete diff.
3. Build a coverage map for every requirement and success criterion, each applicable
   acceptance scenario and edge case, every plan decision, and every task including
   checked tasks. A checked box is not proof. For each, cite the matching implementation
   or the remaining gap. Include security and other applicable MUST/SHOULD guidance.
4. Review relevant tests before implementation details. Assess whether they exercise
   behavior and meaningful edge cases, and whether the recorded verification evidence
   supports the change. Do not claim to have run tests unless you actually did; do not
   run commands that can mutate the worktree.
5. Assess changed code across:
   - **Correctness:** requirements, edge cases, error paths, and regressions.
   - **Readability and simplicity:** naming, control flow, unnecessary complexity, and
     dead code.
   - **Architecture:** boundaries, existing patterns, duplication, and type contracts.
   - **Security:** validation, authorization, secrets, and untrusted data flows.
   - **Performance:** avoidable work, unbounded operations, and hot-path costs.
6. Report only actionable, evidence-backed findings. Check relevant callers, guards, and
   tests before including a finding. Distinguish pre-existing issues from regressions.
   For structural findings, propose a concrete remedy. Order correctness and security
   issues first. Use severity **Critical**, **High**, **Medium**, or **Low**; only
   Critical and High block the workflow. Zero findings is valid.

## Scores

Give all four requested integer scores from 0 to 100. Scores are reasoned assessments,
not measured test results. State confidence (High, Medium, or Low) and cite the evidence
and limitations behind each score.

Use these exact metric labels in `review.md`: `Code quality score`, `Overall risk score`,
`Blast radius score`, and `Production disruption risk score`.

Use the same five bands for every score: **0–19**, **20–39**, **40–59**, **60–79**, and
**80–100**. For **Code quality**, describe the bands from weakest to strongest. For
**Overall risk**, **Blast radius**, and **Production disruption risk**, describe them
from lowest to highest. Explain the bands in the report. Assess overall risk from the
findings and risk dimensions; do not calculate it as an arithmetic average.

- **Code quality:** overall quality across correctness, readability, architecture,
  security, and performance; higher is better.
- **Overall risk:** likelihood and impact of material defects in the reviewed change;
  higher is worse.
- **Blast radius:** plausible scope of consumers, data, or services affected if the
  reviewed change fails; higher is wider.
- **Production disruption risk:** plausible likelihood and severity of operational
  disruption if the change is released; higher is worse.

The last two are static-review estimates, not deployment or telemetry measurements. If
the repository does not establish production topology, usage, rollout, rollback, or
telemetry, state what is unknown and lower confidence accordingly. Still give a score
for each dimension, with its limited evidence stated plainly.

## `review.md` report

Write a concise but complete report with:

1. Reviewed change boundary and confidence.
2. Spec, plan, and task coverage, including unchecked tasks and any mismatch between
   checked tasks and implementation.
3. Findings with severity, category, evidence (file and line or behavior), impact, and
   a concrete remedy. Mark whether each finding is a regression or pre-existing.
4. Verification evidence and limitations; distinguish checks recorded by implementation
   from checks independently performed in this review.
5. All four scores, their bands, direction, confidence, rationale, and operational
   unknowns.
6. A clear summary of blocking findings.

Finish the skill response with exactly one of these lines, on its own and with no
additional text after it:

- `REVIEW_GATE: CLEAR` — no Critical or High findings remain.
- `REVIEW_GATE: BLOCKED` — one or more Critical or High findings remain.

This skill adapts general review practices from
[addyosmani/agent-skills code-review-and-quality](https://github.com/addyosmani/agent-skills/blob/main/skills/code-review-and-quality/SKILL.md);
the review instructions here are original Stedra guidance.
