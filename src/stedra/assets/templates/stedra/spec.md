# Feature specification: [FEATURE TITLE]

**Feature**: `[NNN-short-name]`
**Created**: [DATE]
**Status**: Draft
**Input**: "[the description as given]"
**Serves**: [fidelity goals and rules that apply, e.g. G-002; NFR-001, STD-003 — or "no .intention/"]

<!--
  A specification says WHAT the feature does and WHY, for the people who will use and
  approve it. It does not say HOW it is built: no languages, frameworks, APIs or code.
  Remove guidance comments like this one once the section is filled in.
-->

## User scenarios and testing *(mandatory)*

<!--
  User stories in priority order (P1 = most important). Each one must be independently
  valuable: if only that story were built, it would still be a useful, testable slice.
-->

### User story 1 — [short title] (Priority: P1)

[The journey in plain language.]

**Why this priority**: [the value it delivers and why it comes first]

**Independent test**: [how this story alone can be checked and what it proves]

**Acceptance scenarios**:

1. **Given** [starting state], **When** [action], **Then** [observable outcome]
2. **Given** [starting state], **When** [action], **Then** [observable outcome]

---

### User story 2 — [short title] (Priority: P2)

[The journey in plain language.]

**Why this priority**: [value]

**Independent test**: [how it is checked on its own]

**Acceptance scenarios**:

1. **Given** [starting state], **When** [action], **Then** [observable outcome]

---

### Edge cases

- What happens when [boundary condition]?
- How does the system handle [error or unusual input]?

## Requirements *(mandatory)*

### Functional requirements

- **FR-001**: The system MUST [specific, testable capability].
- **FR-002**: Users MUST be able to [key interaction].
- **FR-003**: The system MUST [NEEDS CLARIFICATION: what is unclear and why it matters]

### Key entities *(include when the feature involves data)*

- **[Entity]**: [what it represents, its key attributes, how it relates to others]

## Success criteria *(mandatory)*

<!-- Measurable and technology-agnostic: outcomes a user or the business can observe. -->

- **SC-001**: [e.g. "A new user completes sign-up in under 2 minutes"]
- **SC-002**: [e.g. "95% of searches return results in under 1 second"]

## Assumptions

- [Reasonable defaults chosen where the description was silent.]

## Out of scope

- [What this feature deliberately does not do.]
