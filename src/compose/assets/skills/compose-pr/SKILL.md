---
name: compose-pr
description: Prepare a concise, evidence-based pull request description for completed Stedra feature and bug workflows.
argument-hint: "[optional emphasis for the pull request description]"
---

Prepare the Markdown body for the final Pull Request stage. Do not edit files, commit, push,
merge, or create a pull request; the workflow's typed `pull-request` step owns publication.

Optional emphasis from the user:

```text
$ARGUMENTS
```

Use the emphasis only to adjust which completed details are foregrounded; do not omit
material changes or verification limitations.

Run `sted feature paths --json` to locate the feature's work-item documents. Review the
actual diff, those documents, and validation evidence available from this run. Use the
repository's `GLOSSARY.md` when it exists. Keep the body focused on
what a reviewer needs to understand:

## What changed

Describe the behavior or outcome, not a list of commit messages. Include a small call-flow,
file outline, or diff sketch only when it makes a non-obvious change clearer.

## Validation

List only checks that actually ran and their observed results. If the run contains no
verification evidence, say so plainly. Never invent passing tests, screenshots, metrics,
before/after behavior, or links.

## Review considerations

Call out material compatibility, data, deployment, or operational concerns only when the
diff provides evidence for them. State whether the change is straightforward to roll back
or has an irreversible effect, and describe its likely scope without exaggeration.

Return the body only, with no preamble or enclosing code fence. Keep prose brief and use
the project's terms.
