# AI Software Factory: feature landscape and Stedra coverage

**Research snapshot:** 26 December 2026  
**Purpose:** Identify the capabilities developers and engineering teams are asking for in AI-assisted software delivery, then assess what Stedra ships today.

## Executive summary

There is no single agreed definition of an **AI Software Factory**. This report uses the term for a connected system that takes work from intent and repository context through implementation, verification, human review, and software delivery—with controls and evidence at each stage.

The research points to a product opportunity broader than “generate code faster.” Developers want AI that understands the project and task, fits existing engineering work, can be configured and constrained, and makes its output easier to verify. Trust, context, and integration recur across research; cost visibility, tool permissions, delivery-state visibility, and persistent memory also appear in individual feature requests. The requests are directional evidence, not market-wide prevalence estimates.

**Stedra is strongest in governed, spec-driven implementation:** reusable project guidance, clarified work items, configurable workflows, coding-agent choice, review gates, tests, run evidence, audit history, and parallel Git workspaces. The largest gaps versus a fuller factory are first-class CI/PR lifecycle feedback, richer context and policy controls, comprehensive security isolation as a standard product capability, and production deployment/operations. Stedra has no native mobile client; its mobile surface is a responsive web companion.

## What the research says people want

### Strongest signals

1. **Project-aware context that users can inspect and control.** JetBrains Research interviewed 35 developers split across current users, former users, and non-users of IDE assistants. Its needs taxonomy includes project-wide and business context, and specifically calls for being able to set, view, and edit context. The report cautions that themes were recorded as present or absent, not counted, so it does not establish prevalence. [JetBrains Research: *What developers want, and what gets built*](https://kairos.jetbrains.com/research/articles/what-developers-want-and-what-gets-built)

2. **Useful controls, not just a more capable model.** A separate JetBrains study presented 33 possible assistant settings to 56 professional developers. In that sample, 72.6% of usefulness ratings were positive, while respondents said 35.6% of the corresponding controls existed in their tools. High unmet-demand items included confidence/quality indicators, suppressing low-confidence suggestions, response-length preferences, and self-checking against licenses, linters, or house style. The sample is small and consists of experienced assistant users; these percentages should not be generalized to all developers. [JetBrains Research: *The control board developers would build*](https://kairos.jetbrains.com/research/articles/the-control-board-developers-would-build) and [the associated paper](https://arxiv.org/abs/2607.09215)

3. **Trustworthy verification and human control.** Stack Overflow's 2025 survey reports that 84% of respondents use or plan to use AI tools in development, but 46% distrust the accuracy of AI output versus 33% who trust it; only 3% report high trust. This is broad evidence of an adoption/trust tension—not a direct feature-priority question. It supports treating tests, review, provenance, and explicit uncertainty as core product needs rather than assuming generated code is ready. [Stack Overflow Developer Survey 2025, AI section](https://survey.stackoverflow.co/2025/ai)

4. **Integration into the full engineering workflow.** In the JetBrains interviews, internal and external system integration was identified as an unmet need, with examples including CI/CD, issue trackers, and review platforms. Official product documentation from GitHub and Devin also describes tasks spanning repository understanding, planning, code changes, tests, pull requests, review, and CI. Those vendor descriptions show how suppliers position their products; they do **not** prove that customers universally demand every capability. [JetBrains Research](https://kairos.jetbrains.com/research/articles/what-developers-want-and-what-gets-built), [GitHub Copilot documentation](https://docs.github.com/en/copilot/concepts/copilot-surfaces/copilot-on-github), [Devin SDLC guide](https://docs.devin.ai/essential-guidelines/sdlc-integration)

5. **Privacy, security, and control over where code goes.** JetBrains' interviews found privacy concerns across adopter, churner, and non-user groups, including local/on-prem execution and the ability to identify AI-written code for later audit. Its study describes these as themes in qualitative interviews, not quantified demand. DORA's 2025 report likewise frames AI as amplifying an organization's existing strengths and weaknesses, emphasizing the surrounding engineering system rather than the tool alone. [JetBrains Research](https://kairos.jetbrains.com/research/articles/what-developers-want-and-what-gets-built), [DORA 2025 report](https://dora.dev/research/2025/dora-report/)

### Concrete feature requests (illustrative, not representative)

First-party issue trackers expose specific operational pain points. They are useful examples of what individual users asked for, not evidence of how common those requests are:

- **Persistent project memory:** a Continue issue proposes structured project context that persists across sessions and tracks decisions and progress. It was later closed as “not planned,” which is important: a request is not proof of an accepted roadmap item. [Continue issue #4615](https://github.com/continuedev/continue/issues/4615)
- **Granular permissions and approvals:** an OpenHands issue asks for enable/disable/ask policies per MCP tool, because a connected server may expose both read and destructive operations. The issue states it was created by an AI agent on a user's behalf, so treat it as a reported request, not an independently verified survey response. [OpenHands issue #18446](https://github.com/OpenHands/OpenHands/issues/18446)
- **Usage and cost history:** an OpenHands issue asks for token totals and cost trends across sessions, beyond per-session usage. The discussion itself notes some per-session visibility already existed. [OpenHands issue #12648](https://github.com/OpenHands/OpenHands/issues/12648)
- **Truthful delivery status:** an OpenHands issue asks to distinguish agent completion from code changes, commits, pull-request state, CI checks, review, and merge status. Its core concern is that a completed conversation does not mean the software is ready to merge. [OpenHands issue #19030](https://github.com/OpenHands/OpenHands/issues/19030)

### Practical feature taxonomy

The following is a synthesis for product planning, not a ranked survey result. **Foundation** capabilities reduce friction and make work contextually correct. **Trust and operations** capabilities let teams verify, govern, and budget work. **Factory completion** capabilities connect implementation to release and post-release feedback.

| Tier | Feature expectation | What it should do |
|---|---|---|
| Foundation | Intent and durable project context | Turn goals into explicit, testable work; preserve architecture, conventions, constraints, and decisions across tasks. |
| Foundation | Context visibility and control | Show what project/task context the agent used; let users edit, scope, or exclude it; preserve provenance for important claims. |
| Foundation | Workflow fit and integrations | Work with existing repositories, issue trackers, documentation, CI, code review, and team practices rather than requiring a parallel process. |
| Foundation | Plan-to-implementation automation | Break work into reviewable steps, implement changes, run appropriate checks, and iterate on failures. |
| Trust and operations | Verification and evidence | Produce test/lint/build results, change summaries, review findings, and evidence linked to the run; distinguish verified facts from assumptions. |
| Trust and operations | Human oversight and bounded autonomy | Pause at meaningful decisions; support least-privilege tool access, scoped approvals, and explicit limits on consequential actions. |
| Trust and operations | Configuration and choice | Let teams control workflows, models, project instructions, and task behavior without hiding settings across unrelated surfaces. |
| Trust and operations | Security, privacy, and auditability | Protect source and secrets, isolate execution, record actions and decisions, and provide deployment/data-handling controls. |
| Trust and operations | Usage and cost governance | Show usage and cost by task/team over time, expose limits, and make unavailable or estimated measurements explicit. |
| Factory completion | Delivery lifecycle | Track branch/commit/PR state, review, checks, conflicts, merge, and deployment separately from agent-run status. |
| Factory completion | Release and operations feedback | Integrate deployment, production health, incidents, and telemetry so follow-up work is informed by runtime evidence. |
| Adoption | Reliable, learnable interaction | Make the system predictable, responsive, understandable, and easy to learn; provide usable defaults and help without requiring prompt-engineering expertise. |
| Adoption | Accessible surfaces | Fit developers' existing working surfaces and support status/review from complementary clients. The research establishes IDE integration as relevant; mobile is a product choice, not a universal requirement. |

## Stedra coverage

**Assessment rules:** “Covered” means the shipped product guide documents the capability as a normal product behavior. “Partial” means a meaningful portion exists but is limited, conditional, or not a complete lifecycle. “Not covered” means the application guide explicitly excludes it or documents it as unavailable. “Unclear” means the available shipped-product documentation is not sufficient to confirm a default capability. This is a documentation-based product assessment, not a source-code or runtime audit.

| Feature expectation | Coverage | What Stedra ships / what remains |
|---|---|---|
| Intent, specifications, and project context | **Covered** | Intention & Foundation produces publishable project guidance; work-item drafting reads committed guidance and relevant source; features and bugs can be clarified before work starts. See [Intention & Foundation](app.md#intention-and-foundation) and [New work item](app.md#new-work-item). |
| Persistent context across work | **Covered** | Project guidance is committed for later work to use, and Foundation is resumable. This is structured project context, not an automatic, continuously maintained memory of every decision across every external coding assistant. See [What you get](stedra.md#what-you-get) and [Architecture](stedra.md#architecture). |
| Visible and editable context scope | **Partial** | Guidance documents can be reviewed, presets selected, custom guidance chosen, and work-item attachments added. The guide does not document a comprehensive per-run context manifest, source citations for every model claim, confidence thresholds, or user-visible controls for all context retrieval. See [Documents beside the conversation](app.md#documents-beside-the-conversation) and [Attachments](app.md#attachments). |
| Backlog and repository integration | **Partial** | Jira Cloud, Azure DevOps, GitHub Issues, and webhooks can supply issues; imports are read-only and capped at 500. A configured workflow can push a pull request to GitHub. This is useful intake/delivery plumbing, not broad bidirectional synchronization across trackers, docs, CI, and review systems. See [Backlog integrations](app.md#backlog-integrations) and [Git workspaces](stedra.md#architecture). |
| Planning, implementation, and test loops | **Covered** | Workflows can specify, plan, implement, test, converge, and review. Supported test runners provide saved machine-readable evidence; failed bug-fix/test loops can be retried. See [Work item lifecycle](stedra.md#what-you-get) and [Run details](app.md#run-details). |
| Verification and run evidence | **Covered** | Run history captures workflow steps, events, changed files, traceability data, and supported-framework test reports. Missing measurements are labeled rather than inferred. A test matrix's sample counts are explicitly not measured test results. See [Run details](app.md#run-details) and [Traceability](app.md#traceability). |
| Human review and approvals | **Covered** | Configurable gates pause runs for a Tech lead decision, and reviewers see evidence before approving or rejecting. See [Gate review](app.md#gate-review). |
| Fine-grained tool authorization | **Partial** | Project settings include allowed tools and workflows can define gates, but the product guide does not establish per-tool, per-call MCP approval policies with profile-level narrowing like the OpenHands request. See [Project settings](app.md#project-settings) and [OpenHands issue #18446](https://github.com/OpenHands/OpenHands/issues/18446). |
| Workflow and agent customization | **Partial** | Admins can edit/publish YAML workflows, projects select Feature/Bug defaults, and teams can select among supported coding agents. A graph is read-only and the Visual Builder is disabled. See [Workflows](app.md#workflows) and [What you get](stedra.md#what-you-get). |
| Parallel development | **Covered** | Feature work uses separate branches and worktrees, supporting safer parallel task execution. See [Git workspaces](stedra.md#architecture). |
| Cost and usage controls | **Partial** | Per-step/run cost and tokens are shown when the agent reports them; unavailable values are explicit. Spending limits are supported for Claude Code and GitHub Copilot, not documented as a universal central budget or historical cost dashboard. See [Run details](app.md#run-details) and [What you get](stedra.md#what-you-get). |
| Audit, roles, and team oversight | **Covered** | The app has project roles, server health/settings, a filtered audit trail with CSV export, and cross-project activity/usage views. See [Audit and settings](app.md#audit-and-settings) and [Who it is for](stedra.md#who-it-is-for). |
| Security and execution isolation | **Partial / deployment-dependent** | Roles, allowed tools, secrets configuration, review gates, and separate worktrees are documented. The secure-environment guide describes a stronger isolated runner architecture and calls out the distinction between target design, current support, and remaining gaps; do not interpret that guide as proof that every deployment gets an ephemeral, default-deny sandbox. See [Secure environment architecture](secure-environment.md). |
| PR, CI, and delivery-state feedback | **Partial** | A completed feature can be merged locally or pushed as a pull request when the workflow and GitHub integration are configured. Branch assessment checks fast-forward/conflicts but explicitly does not certify CI, review, or deployment safety. First-class, continuously refreshed PR/check/review/merge status is not established by the guide. See [Architecture](stedra.md#architecture) and [Current branch assessment](app.md#current-branch-assessment). |
| Deployment and production operations | **Not covered as a first-class factory capability** | Stedra explicitly says it is not a substitute for release controls or production observability. Optional deployment/telemetry evidence may depend on configuration; the documentation does not describe an integrated release and production-feedback loop. See [Who it is for](stedra.md#who-it-is-for) and [Current branch assessment](app.md#current-branch-assessment). |
| IDE and multi-surface experience | **Partial** | Stedra ships a browser application, Electron desktop app, and responsive mobile-web companion. It does not document an IDE-native client or seamless cross-client continuation of the same agent session. See [Architecture](stedra.md#architecture) and [Mobile companion](app.md#mobile-companion). |
| Native mobile | **Not covered** | The responsive mobile companion ships; native mobile is explicitly future-facing only. See [Stedra design system](../design/DESIGN.md#product-surfaces). |
| Onboarding and learning | **Partial** | The app includes a handbook, a quickstart, and guided tours; it does not document a shareable prompt library or broader structured assistant-skills curriculum. See [In-app documentation](app.md#in-app-documentation). |

## Product implications

1. **Protect the strongest differentiator.** Stedra already connects durable project guidance, explicit specifications, human gates, tests, and audit evidence. These directly address the context-and-trust concerns in the research. Improve visibility and consistency around the context and evidence rather than positioning the product as autonomous code generation.
2. **Make delivery state a distinct, first-class concept.** Surface repository, branch, PR lifecycle, CI, review, and merge status separately from workflow-run status. The existing branch assessment is valuable but explicitly does not answer whether CI passed or deployment is safe.
3. **Clarify security guarantees by deployment mode.** Separate features that ship by default from controls requiring operator configuration or the target secure-runner architecture. Avoid implying that worktrees alone are execution sandboxes.
4. **Close governance gaps incrementally.** Consider per-run cost history and budgets, richer context manifests, scoped tool permissions, and more granular workflow authoring. The literature supports these as plausible opportunities, but the anecdotes do not establish their relative market size.
5. **Keep mobile/native investment evidence-led.** The current responsive companion already supports monitoring and gate decisions on small screens; the researched sources do not establish native mobile as a broad AI-factory requirement.

## Method and limitations

- **Research date:** 26 December 2026. External material was reviewed on that date.
- **Evidence hierarchy:** primary research publications and survey results inform broader themes; public issue trackers illustrate concrete requests; first-party vendor documentation is used only to show supplier positioning or product patterns, not user demand.
- **No invented prevalence:** the JetBrains interview study is qualitative and does not count theme frequency. Its control-board study has 56 professional respondents. Stack Overflow's survey is broader, but asks about AI usage and trust rather than a comprehensive AI Software Factory feature wishlist. Public GitHub issues are self-selected anecdotes; one cited OpenHands request was filed by an AI agent on behalf of a user.
- **Synthesis boundary:** the feature taxonomy and priority tiers are an analytical synthesis for a hypothetical full software factory. They are not a statistically ranked feature list, and “AI Software Factory” has no single standardized market definition.
- **Coverage boundary:** Stedra status is assessed against the repository's shipped product guides, including [Application guide](app.md), [Stedra overview](stedra.md), and [Design system](../design/DESIGN.md). A mentioned integration or target architecture is not counted as a universally shipped capability unless the docs establish that behavior.

## Sources

### Developer research and surveys

- [JetBrains Research, *What developers want, and what gets built*](https://kairos.jetbrains.com/research/articles/what-developers-want-and-what-gets-built) — qualitative interviews with adopters, churners, and non-users, plus a forecast exercise.
- [JetBrains Research, *The control board developers would build*](https://kairos.jetbrains.com/research/articles/the-control-board-developers-would-build) — survey of 56 professional developers about assistant settings; includes methods and limitations.
- [Koshchenko et al., *Configurable AI Coding Assistants: Designing For Developers Who Like to Be in Control*](https://arxiv.org/abs/2607.09215) — research paper underlying the JetBrains control-board study.
- [Stack Overflow Developer Survey 2025, AI section](https://survey.stackoverflow.co/2025/ai) — usage, sentiment, and trust results.
- [DORA 2025 report](https://dora.dev/research/2025/dora-report/) — research on AI-assisted software development and the role of organizational systems.

### Public feature requests

- [Continue issue #4615: Memory Bank for enhanced context management](https://github.com/continuedev/continue/issues/4615)
- [OpenHands issue #18446: Tool-level approvals for MCP servers](https://github.com/OpenHands/OpenHands/issues/18446)
- [OpenHands issue #12648: Token usage visibility](https://github.com/OpenHands/OpenHands/issues/12648)
- [OpenHands issue #19030: Repository and pull-request status](https://github.com/OpenHands/OpenHands/issues/19030)

### First-party product documentation (market-positioning examples only)

- [GitHub Copilot on GitHub.com and GitHub Mobile](https://docs.github.com/en/copilot/concepts/copilot-surfaces/copilot-on-github)
- [Devin: SDLC integration](https://docs.devin.ai/essential-guidelines/sdlc-integration)
