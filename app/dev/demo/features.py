"""The fake engine's scripts for the feature and bug workflows' skills (specify … converge,
assess, fix, test)."""

from __future__ import annotations

import textwrap

from stedra.engines.fake import Act, Script
from demo import base
from demo.base import TEST_COMMAND, Ctx
from demo.repos import CONSTITUTION


def constitution(c: Ctx) -> Script:
    body = CONSTITUTION
    return Script(
        [c.read_file("README.md"), c.write(".stedra/memory/constitution.md", body), c.cost()],
        final_text="Constitution written.",
    )


def specify(c: Ctx) -> Script:
    spec_text = (c.task.args or c.title()).strip()
    title = c.title()
    body = textwrap.dedent(f"""\
        # Feature Specification: {title}

        **Feature branch**: `{c.feature}`
        **Status**: Draft

        ## Input

        {spec_text}

        ## User Scenarios

        ### Story 1: Finance operations (P1)
        As a finance operator I want {title.lower()} so that invoices stay correct and
        auditable without manual spreadsheet work.

        **Acceptance**
        1. Given an active subscription, when the billing period closes, then the invoice
           reflects the change exactly once.
        2. Given a replayed event, when it is processed again, then nothing is charged twice.

        ## Functional Requirements

        - **FR-001**: The billing engine MUST apply the rule at invoice finalisation.
        - **FR-002**: Amounts MUST be computed in integer minor units (cents).
        - **FR-003**: Every change MUST be written to the invoice audit log.
        - **FR-004**: The behaviour MUST be covered by unit tests.

        ## Success Criteria

        - **SC-001**: No rounding difference above 1 cent across 10,000 sample invoices.
        - **SC-002**: Finalising an invoice stays under 50 ms at p95.
        """)
    return Script(
        [
            *c.think("Reading the request and the codebase to scope the feature."),
            c.read_file("README.md"),
            c.grep("def |class "),
            c.say(f"Creating the specification for **{title}** in `{c.dir}/spec.md`."),
            c.write(f"{c.dir}/spec.md", body),
            c.say("Spec drafted: 2 user stories, 4 functional requirements, 2 success criteria."),
            c.cost(0.05, 0.25),
        ],
        final_text=f"Spec written to {c.dir}/spec.md",
    )


def clarify(c: Ctx) -> Script:
    rel = f"{c.dir}/spec.md"
    spec = c.read(rel)
    clar = textwrap.dedent("""
        ## Clarifications

        ### Session 1
        - Q: Which currency precision applies? → A: ISO 4217 minor units per currency.
        - Q: Do credit notes count towards the invoice total? → A: Yes, as negative lines.
        - Q: What happens on a replayed webhook? → A: Idempotent by event id; ignored.
        """)
    return Script(
        [
            c.read_file(rel),
            c.say("Found 3 ambiguities worth settling before planning."),
            c.edit(rel, "## User Scenarios", clar + "\n## User Scenarios", spec + clar),
            c.say("Recorded 3 clarifications in the spec. Please review them at the gate."),
            c.cost(0.03, 0.15),
        ],
        final_text="3 clarifications recorded",
    )


def plan(c: Ctx) -> Script:
    body = textwrap.dedent(f"""\
        # Implementation Plan: {c.title()}

        **Branch**: `{c.feature}` | **Spec**: [spec.md](spec.md)

        ## Technical Context

        - **Language**: Python 3.12, standard library only
        - **Storage**: PostgreSQL (invoices, line_items, audit_log)
        - **Testing**: unittest (`{TEST_COMMAND}`)
        - **Constraints**: integer cents everywhere; idempotent event handling

        ## Design

        1. New module `billing/{c.module}.py` with a pure function per rule.
        2. `billing/invoice.py` calls it when an invoice is finalised.
        3. Every applied rule appends an entry to the invoice audit log.

        ## Project Structure

        ```
        billing/
          {c.module}.py      # new
          invoice.py         # finalise() calls the new rule
        tests/
          test_{c.module}.py # new
        ```
        """)
    return Script(
        [
            *c.think("Planning against the existing billing modules."),
            c.read_file(f"{c.dir}/spec.md"),
            c.bash(
                "ls billing tests",
                "billing:\n__init__.py\ninvoice.py\nmoney.py\n"
                "proration.py\ntax.py\nwebhooks.py\n\ntests:\n__init__.py\n"
                "test_invoice.py\ntest_proration.py",
            ),
            c.read_file("billing/invoice.py"),
            c.write(f"{c.dir}/plan.md", body),
            c.say("Plan ready: one new module, one call site, unit tests."),
            c.cost(0.08, 0.35),
        ],
        final_text="Plan written",
    )


def find_skills(c: Ctx) -> Script:
    if c.mode == "skills":
        if c.pkg == "billing":
            query = "stripe unittest"
            candidates = [
                (
                    "wshobson/agents@stripe-integration",
                    "Stripe subscription billing and idempotent webhook handling",
                    "14.4K",
                ),
                (
                    "lambdatest/agent-skills@unittest-skill",
                    "Python unittest patterns for billing rule tests",
                    "244",
                ),
            ]
        else:
            query = "stripe openapi"
            candidates = [
                (
                    "wshobson/agents@stripe-integration",
                    "Stripe payment webhooks, retries and idempotency",
                    "14.4K",
                ),
                (
                    "wshobson/agents@openapi-spec-generation",
                    "OpenAPI 3.1 contracts for payment endpoints",
                    "17.8K",
                ),
            ]
        details = "\n".join(
            f"- `{package.split('@')[1]}`: {reason} ({installs} installs). "
            f"Source: https://github.com/{package.split('@')[0]}; "
            f"details: https://skills.sh/{package.replace('@', '/')}."
            for package, reason, installs in candidates
        )
        commands = "\n".join(
            f"npx skills add {package} # {reason}" for package, reason, _ in candidates
        )
        body = (
            f"# Suggested skills\n\nSearched skills.sh for {query} support.\n\n"
            f"{details}\n\n## Install\n\n{commands}\n"
        )
        return Script(
            [
                c.bash(
                    f"npx --yes skills find {query}",
                    "\n".join(
                        f"{package.split('@')[1]}  {reason}"
                        for package, reason, _ in candidates
                    ),
                ),
                c.write(f"{c.dir}/skills.md", body),
                c.say(
                    "Two skills fit this plan. Review their purpose and source at the skills gate."
                ),
                c.cost(0.02, 0.06),
            ],
            final_text="Two skills suggested for review",
        )
    body = textwrap.dedent("""\
        # Suggested skills

        Searched for skills about Python, unittest and billing domains.

        - `python-testing-patterns`: idioms for unittest suites (1.2k installs, skills.sh).
          Not suggested: the project's own conventions already cover it.

        ## Install
        """)
    return Script(
        [
            c.bash(
                "npx --yes skills find python unittest", "python-testing-patterns  1.2k installs"
            ),
            c.write(f"{c.dir}/skills.md", body),
            c.say("No skill is worth installing for this plan."),
            c.cost(0.02, 0.06),
        ],
        final_text="No skills to install",
    )


def checklist(c: Ctx) -> Script:
    body = (
        "# Requirements checklist\n\n"
        "- [x] CHK001 Amounts in minor units\n- [x] CHK002 Idempotency\n"
    )
    return Script(
        [c.read_file(f"{c.dir}/spec.md"), c.write(f"{c.dir}/checklists/requirements.md", body),
         c.cost(0.02, 0.08)]
    )  # fmt: skip


def tasks(c: Ctx) -> Script:
    m = c.module
    body = textwrap.dedent(f"""\
        # Tasks: {c.title()}

        ## Phase 1: Setup
        - [ ] T001 Create `billing/{m}.py` with the public function signature
        - [ ] T002 [P] Create `tests/test_{m}.py` with fixtures for a monthly subscription

        ## Phase 2: Core
        - [ ] T003 Implement the rule in integer cents (FR-002)
        - [ ] T004 Call it from `billing/invoice.py` on finalise (FR-001)
        - [ ] T005 Append an audit log entry for every applied rule (FR-003)

        ## Phase 3: Polish
        - [ ] T006 Unit tests for the edge cases in the clarifications (FR-004)
        """)
    if c.mode == "blocked":
        body = body.replace(
            "- [ ] T005 Append an audit log entry for every applied rule (FR-003)",
            "- [ ] T005 Configure payment processor sandbox credentials",
        )
    return Script(
        [
            c.read_file(f"{c.dir}/plan.md"),
            c.write(f"{c.dir}/tasks.md", body),
            c.say("6 tasks in 3 phases; T002 can run in parallel."),
            c.cost(0.03, 0.12),
        ],
        final_text="6 tasks written",
    )


def analyze(c: Ctx) -> Script:
    return Script(
        [
            c.read_file(f"{c.dir}/spec.md"),
            c.read_file(f"{c.dir}/plan.md"),
            c.read_file(f"{c.dir}/tasks.md"),
            c.say(
                "| ID | Severity | Finding |\n|---|---|---|\n"
                "| A1 | LOW | SC-002 (latency) has no task; acceptable for now |\n\n"
                "No critical or high issues. Coverage: 4/4 requirements have tasks."
            ),
            c.cost(0.02, 0.10),
        ],
        final_text="No critical issues",
    )


def _module_code(c: Ctx, note: str = "") -> str:
    return textwrap.dedent(f'''\
        """{c.title()}: the rule applied when an invoice is finalised."""

        from __future__ import annotations


        def apply(cents: int, *, quantity: int = 1) -> int:
            """The amount after the rule, in integer cents.{note}"""
            if quantity < 0:
                raise ValueError("quantity must not be negative")
            return cents * quantity
        ''')


def _module_test(c: Ctx) -> str:
    return textwrap.dedent(f"""\
        import unittest

        from {c.pkg}.{c.module} import apply


        class {c.module.title().replace("_", "")}Test(unittest.TestCase):
            def test_applies_in_cents(self) -> None:
                self.assertEqual(apply(1250, quantity=2), 2500)

            def test_rejects_negative_quantity(self) -> None:
                with self.assertRaises(ValueError):
                    apply(100, quantity=-1)
        """)


def implement(c: Ctx) -> Script:
    if c.task.args and "open tasks" in c.task.args:
        return implement_remaining(c)
    rel = f"{c.dir}/tasks.md"
    task_text = c.read(rel)
    acts = [
        *c.think("Working through tasks.md phase by phase."),
        c.read_file(rel),
        c.read_file("billing/money.py"),
        c.write(f"{c.pkg}/{c.module}.py", _module_code(c)),
        c.say("T001, T003 done: the rule is in place."),
        c.write(f"tests/test_{c.module}.py", _module_test(c)),
    ]
    if c.mode == "slow":
        acts += slow_acts(c)
    if c.mode == "fail":
        acts += [
            c.bash(TEST_COMMAND, "Ran 9 tests in 0.004s\n\nOK"),
            c.say("Wiring the rule into invoice finalisation."),
            c.cost(0.1, 0.3),
        ]
        return Script(
            acts,
            fail="Engine error: API overloaded (529) after 3 retries; the session ended early",
        )
    done = task_text.replace("- [ ]", "- [x]")
    if c.mode in ("unconverged", "blocked"):
        # Leave one task open so the convergence loop can show its outcome.
        done = done.replace("- [x] T005", "- [ ] T005")
    invoice = c.read("billing/invoice.py")
    if invoice:
        hook = f"    # finalise applies billing.{c.module}\n"
        marker = "    invoice.final = True"
        hooked = invoice.replace(marker, hook + marker, 1)
        acts.append(c.edit("billing/invoice.py", marker, hook + marker, hooked))
    acts += [
        c.bash(TEST_COMMAND, "Ran 9 tests in 0.004s\n\nOK"),
        c.edit(rel, "- [ ]", "- [x]", done),
        c.say(
            "All tasks implemented and tests pass."
            if c.mode not in ("unconverged", "blocked")
            else (
                "T005 is blocked: payment processor sandbox credentials are unavailable."
                if c.mode == "blocked"
                else "T005 (audit log) is blocked: the audit table has no schema yet."
            )
        ),
        c.cost(0.15, 0.4),
    ]  # fmt: skip
    return Script(acts, final_text="Implementation done")


def slow_acts(c: Ctx) -> list[Act]:
    """A long implement/fix: 2-5 minutes of steady work (forever with --idle)."""
    acts: list[Act] = []
    files = ["billing/invoice.py", "billing/tax.py", "billing/proration.py", "billing/money.py"]
    rounds = c.rng.randint(30, 60)
    for i in range(rounds):
        kind = i % 4
        if kind == 0:
            acts.append(c.read_file(files[i % len(files)]))
        elif kind == 1:
            acts.append(c.grep(c.rng.choice(["cents", "currency", "invoice", "refund", "def "])))
        elif kind == 2:
            acts.append(c.say(f"Step {i // 4 + 1}: reconciling the line items with the ledger."))
        else:
            acts.append(c.bash(TEST_COMMAND, f"Ran {9 + i // 4} tests in 0.00{i % 9}s\n\nOK"))
        acts[-1].sleep = round(c.rng.uniform(2.0, 5.0), 2)
        if i % 8 == 7:
            acts.append(c.cost(0.01, 0.05))
    if base.IDLE:
        acts.append(c.say("Waiting for the long-running migration to finish…"))
        acts.append(Act(sleep=10**8))
    return acts


def implement_remaining(c: Ctx) -> Script:
    rel = f"{c.dir}/tasks.md"
    text = c.read(rel)
    if c.mode == "blocked" and not c.retry:
        return Script(
            [
                c.read_file(rel),
                c.say("The payment processor sandbox is unavailable; leaving T005 open."),
                c.cost(0.05, 0.2),
            ],
            final_text=(
                'STEDRA_VERIFICATION: [{"task_id":"T005","disposition":"blocked",'
                '"reason":"Payment processor sandbox credentials are unavailable.",'
                '"next_action":"Configure sandbox credentials, then retry this feature."}]'
            ),
        )
    if c.mode == "unconverged" and not c.retry:
        n = c.steps.bump(c.run_id + ":impl")
        return Script(
            [
                c.read_file(rel),
                c.write(f"{c.pkg}/{c.module}.py", _module_code(c, f" Attempt {n}.")),
                c.bash("psql -c '\\d audit_log'", 'Did not find any relation named "audit_log".',
                       error=True),
                c.say("Could not finish T005: the audit_log table doesn't exist in this "
                      "environment. Leaving it open."),
                c.cost(0.05, 0.2),
            ],
            final_text="Open tasks remain",
        )  # fmt: skip
    return Script(
        [
            c.read_file(rel),
            c.write(f"{c.pkg}/{c.module}.py", _module_code(c, " Audited.")),
            c.edit(rel, "- [ ]", "- [x]", text.replace("- [ ]", "- [x]")),
            c.say("Closed the remaining open tasks."),
            c.cost(0.05, 0.2),
        ],
        final_text="Remaining tasks done",
    )


def converge(c: Ctx) -> Script:
    rel = f"{c.dir}/tasks.md"
    text = c.read(rel)
    acts = [c.read_file(f"{c.dir}/spec.md"), c.read_file(rel), c.grep("audit")]
    if c.mode == "blocked" and not c.retry:
        acts += [
            c.say("T005 cannot be completed until payment processor sandbox access is configured."),
            c.cost(0.04, 0.15),
        ]
        return Script(acts, final_text="1 task blocked")
    if c.mode == "unconverged" and not c.retry:
        n = c.steps.bump(c.run_id + ":converge")
        line = (
            f"\n## Phase {3 + n}: Convergence\n"
            f"- [ ] T9{n} Write the audit log entry (FR-003 missing)\n"
        )
        acts += [
            c.say("FR-003 isn't met: nothing writes to the audit log on finalise."),
            c.edit(rel, "", line, text + line),
            c.cost(0.04, 0.15),
        ]
        return Script(acts, final_text="1 gap found")
    acts += [
        c.say("CONVERGED: the code meets the spec, plan and tasks."),
        c.cost(0.03, 0.1),
    ]
    return Script(acts, final_text="CONVERGED")


# ---------------------------------------------------------------------- bug skills


def assess(c: Ctx) -> Script:
    report = (c.task.args or "").strip()
    body = textwrap.dedent(f"""\
        # Bug assessment: {c.title()}

        ## Input

        {report}

        ## Reproduction
        1. Create a monthly subscription for 1000 cents.
        2. Cancel after 1 day of a 3-day period.
        3. Observe the prorated amount on the credit note.

        ## Root cause (likely)
        `billing/proration.py` divides before multiplying in one branch, so the remainder is
        lost and rounding goes the wrong way.

        ## Proposed fix
        Multiply first, round half-even once, and add a regression test.

        ## Risk
        Low: one function, covered by `tests/test_proration.py`.
        """)
    return Script(
        [
            *c.think("Reproducing the report against the code."),
            c.grep("round|cents"),
            c.read_file("billing/proration.py"),
            c.bash("git log --oneline -5 -- billing/proration.py",
                   "a1b2c3d Proration for mid-cycle upgrades\n9f8e7d6 Initial billing engine"),
            c.write(f"{c.dir}/assessment.md", body),
            c.say(f"Assessment written to `{c.dir}/assessment.md`. Please review it."),
            c.cost(0.04, 0.2),
        ],
        final_text="Assessment written",
    )  # fmt: skip


def bug_fix(c: Ctx) -> Script:
    n = c.steps.bump(c.run_id + ":fix")
    test = f"tests/test_regression_{c.feature.split('-')[0]}.py"
    broken = c.mode == "unconverged" and not c.retry
    if c.pkg == "billing":
        target, expected = "billing/proration.py", 334 if broken else 333
        call = "prorate_cents(1000, days_used=1, days_in_period=3)"
        imports = "from billing.proration import prorate_cents"
    else:
        target, expected = "payments/api.py", 501 if broken else 500
        call = 'charge(500, "card")["amount"]'
        imports = "from payments.api import charge"
    regression = textwrap.dedent(f"""\
        import unittest

        {imports}


        class RegressionTest(unittest.TestCase):
            # {c.feature}, attempt {n}
            def test_regression(self) -> None:
                self.assertEqual({call}, {expected})
        """)
    acts = [
        c.read_file(f"{c.dir}/assessment.md"),
        c.read_file(target),
        c.write(test, regression),
    ]
    if c.mode == "slow":
        acts += slow_acts(c)
    if c.mode == "fail":
        acts.append(c.say("Applying the fix to billing/proration.py."))
        return Script(acts, fail="Engine error: the session exceeded its max turns (40)")
    source = c.read(target)
    acts += [
        c.edit(target, "def ", "def ",
               source.rstrip("\n") + f"\n# reviewed for {c.feature} (attempt {n})\n"),
        c.say("Regression test added and the fix applied." if not broken else
              f"Adjusted rounding; the regression test still expects {expected}."),
        c.cost(0.06, 0.3),
    ]  # fmt: skip
    return Script(acts, final_text="Fix applied")


def bug_test(c: Ctx) -> Script:
    # Ends like the real skill: converged-check fails the run on "RESULT: failed". It only
    # runs once the tests pass (a [demo:unconverged] bug fails at converged-check before it).
    return Script(
        [
            c.bash(TEST_COMMAND, "Ran 6 tests in 0.003s\n\nOK"),
            c.read_file(f"{c.dir}/assessment.md"),
            c.say("Verified: the regression test passes and nothing else broke."),
            c.cost(0.02, 0.1),
        ],
        final_text="The regression test passes and nothing else broke.\n\nRESULT: verified",
    )
