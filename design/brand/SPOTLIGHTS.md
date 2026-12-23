# Stedra spotlights

Six feature highlights for the website, launch posts, demos and in-app introductions. They are
ordered by what readers look for first. Voice and vocabulary follow [BRAND.md](BRAND.md).
Researched December 2026.

**Lead line:** You set the direction and the gates. Agents do the work in between.

## The spotlights

### 1. Human on the loop

**Headline:** Step in where your judgment counts.

**Copy:** Write the project guidance, choose the workflow and decide where it pauses. Agents
specify, plan and implement between those points. When a run reaches a gate, it waits for your
decision.

**Short version:** You set the gates. Runs wait for your decision.

**Show:** a run paused at a gate, with the spec, step summary and changed files beside
Approve and Reject.

### 2. Checked before it's called done

**Headline:** Done means checked against the spec.

**Copy:** The default workflow compares the implementation with its spec, plan and tasks, then
sends unfinished work back to the agent. A code review step follows. Critical or High findings stop the run until
a person decides.

**Short version:** Work is checked against its spec. Serious findings stop for a person.

**Show:** a work item with its verification result and code review report.

### 3. A record of every step

**Headline:** See what the agent did, and who approved it.

**Copy:** Open any run to see its messages, tool calls, results and changed files, step by step.
The audit trail records who started work and who answered each gate, and exports to CSV.

**Short version:** Trace every step, change and approval.

**Show:** a run's step log beside the matching gate decision in Audit.

### 4. Costs you can see and cap

**Headline:** Know what each feature cost.

**Copy:** See reported cost and tokens by step, run, feature, project or person. With Claude Code
and GitHub Copilot, you can set a spending limit on a step or a whole run, and Stedra stops the
work when it is reached.

**Short version:** Track cost by feature. Set a limit on each run.

**Show:** project spend, then the cost of each step in one run.

### 5. Your project's rules come first

**Headline:** Explain your project once.

**Copy:** Talk through goals, constraints and decisions with an agent in Intention Foundation. It
writes them up as documents in your repository. Once you commit them, later features can start
from that guidance.

**Short version:** Turn project decisions into guidance agents can use.

**Show:** a Foundation conversation with the documents it is writing.

### 6. Your choice of coding agent

**Headline:** Change the agent. Keep the workflow.

**Copy:** Run the same workflows with Claude Code, GitHub Copilot, Cursor, OpenAI Codex or Google
Antigravity. Set one default, or choose a different agent for a single step.

**Short version:** One workflow, five coding agents.

**Show:** the coding agent picker on a new work item.

## Supporting points

Use these below the six, or in demos:

- **Needs your attention:** one list of the items waiting for you, and how long each has waited.
- **Approve from your phone:** review and answer gates in the mobile web app.
- **Work in parallel:** each feature has its own branch and worktree.
- **Start from your backlog:** import from Jira, Azure DevOps or GitHub Issues. Unclear issues
  are discussed before they are imported.

## Which to lead with

| Reader | Order | Question they arrive with |
| --- | --- | --- |
| Engineering leaders | 1, 3, 4 | Can I control this, account for it and afford it? |
| Developers | 2, 5, 6 | Will the output be right, and does it fit how I work? |
| Tech leads | 1, 2, 5 | Where do I decide, and what do I have to review? |
| Security and compliance | 3, 1 | Who approved what, and can I prove it? |
| Platform teams | 6, 4, 3 | Can we standardize without locking in one vendor? |

## What readers look for

| Need | Evidence | Spotlight |
| --- | --- | --- |
| Output they can verify | Nearly half of respondents trust AI output when they can verify it easily; 6.6% trust it for important decisions (Stack Overflow 2026, 30,000+ responses) [1] | 1, 2 |
| Less almost-right code | 66% spend more time fixing almost-right AI code (Stack Overflow 2025, 49,000+ responses) [2] | 2, 5 |
| Traceability | 68% call automated tracking of AI-generated code deployment extremely important; about a third of teams have full governance (Black Duck 2026) [3] | 3 |
| Predictable cost | 43% of technical leaders are spending more on AI than budgeted (Retool 2026, 101 responses) [4] | 4 |
| Freedom to change vendor | 32% would consolidate vendors if AI costs rose 20% [4]; engineers also raise lock-in concerns [5] | 6 |
| Oversight that scales | Inspecting every line makes people the bottleneck. On the loop, they shape the specs, checks and workflow instead (Kief Morris, an essay) [6] | 1 |

**How far this goes:** these are published surveys and one essay, not interviews with Stedra users
or search and page-view data. The ranking is a judgment from that evidence. Black Duck and Retool
are vendors. Sources 1 and 3 are press reports of the surveys; check the originals before
quoting the figures publicly.

## Claims to avoid

- **"Nothing merges without your approval."** The default `automated` workflow can finish without
  a final human gate. If it opened no pull request, Stedra then fast-forwards the default branch
  when it can. Use
  `full-cycle` to add spec and plan gates, or `features: {merge: false}` to keep work on its branch.
- **"Stedra never pushes."** The README still says this, but built-in workflows can push a branch and open a pull request when
  GitHub is configured.
- **Cost and spending limits on every agent.** Cursor, Codex and Antigravity do not report cost,
  so limits are not enforced for them.
- **Measured test results in the app.** The test matrix on completed items is sample data. Keep it
  out of screenshots.
- **"Secure" or "compliant" as a blanket claim.** The isolated agent environment is a target
  design, not fully shipped. Named approvals also need sign-in to be configured.
- **"Native mobile app" or "visual workflow builder."** Neither is available.

## Sources

1. [IT Brief: Stack Overflow survey 2026](https://itbrief.co.uk/story/stack-overflow-survey-shows-developers-trust-ai-with-caveats)
2. [Stack Overflow: 2025 Developer Survey results](https://stackoverflow.blog/2025/12/29/developers-remain-willing-but-reluctant-to-use-ai-the-2025-developer-survey-results-are-here/)
3. [Techzine: Black Duck report](https://www.techzine.eu/news/devops/142099/ai-code-adoption-is-ubiquitous-but-governance-lags-far-behind/)
4. [Retool: AI cost management](https://retool.com/blog/how-tech-leaders-are-handling-ai-cost-management)
5. [The Pragmatic Engineer: impact of AI on engineers 2026](https://newsletter.pragmaticengineer.com/p/the-impact-of-ai-on-software-engineers-2026)
6. [Kief Morris: Humans and Agents in Software Engineering Loops](https://www.martinfowler.com/articles/exploring-gen-ai/humans-and-agents.html)

Product claims come from [README.md](../../README.md), [the app guide](../../docs/app.md),
[the workflow reference](../../docs/workflow-reference.md) and [the API guide](../../docs/api.md).
