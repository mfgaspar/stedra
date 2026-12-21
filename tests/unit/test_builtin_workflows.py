"""The built-in workflows run end to end on the fake engine, with scripted skills."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from compose.core.models import RunStatus
from compose.engines.base import EngineOptions, EngineTask, Usage
from compose.engines.claude.adapter import ALWAYS_ALLOWED, build_options
from compose.engines.fake import Act, Script, edit
from compose.workflows import loader
from compose.workitems import status
from tests.unit.runner_helpers import Env

SKILL_FILES = {
    "compose-constitution": ".compose/memory/constitution.md",
    "compose-specify": "spec.md",
    "compose-clarify": "spec.md",
    "compose-plan": "plan.md",
    "compose-tasks": "tasks.md",
    "compose-analyze": None,  # reports only
    "compose-converge": None,  # nothing missing: leaves tasks.md alone
    "compose-implement": "src/feature.py",
    "compose-review": "review.md",
    "compose-pr": None,
}


def skills(task: EngineTask, cwd: Path, options: EngineOptions) -> Script:
    """What each skill writes, in the run's feature folder."""
    feature_dir = f"specs/{options.env['COMPOSE_FEATURE']}"
    target = SKILL_FILES.get(task.text)
    cost = Act(usage=Usage(input_tokens=10, output_tokens=5, cost_usd=0.01, turns=1))
    if task.text == "compose-pr":
        return Script([cost], final_text="## What changed\nThe requested work is complete.")
    if target is None:
        return Script([Act(say="No issues found."), cost])
    if not target.startswith((".compose", "src")):
        target = f"{feature_dir}/{target}"
    if task.text == "compose-review":
        return Script(
            edit(target, "# Review\n"),
            final_text="REVIEW_GATE: CLEAR",
        )
    previous = (cwd / target).read_text() if (cwd / target).exists() else ""
    return Script([*edit(target, f"{previous}{task.text} {task.args or ''}\n"), cost])


@pytest.fixture
def builtin(env: Env) -> Env:
    env.fake.scripts = skills
    return env


def workflow(name: str) -> loader.LoadedWorkflow:
    return loader.resolve(name, None)


def test_builtins_declare_work_item_scope() -> None:
    assert {
        name: workflow(name).definition.workflow.scope
        for name in ("automated", "quick", "full-cycle", "bugfix")
    } == {
        "automated": "feature",
        "quick": "feature",
        "full-cycle": "feature",
        "bugfix": "bug",
    }


def called(env: Env) -> list[str]:
    return [task.text for task, _, _ in env.fake.calls]


@pytest.mark.parametrize(
    "name", ["automated", "quick", "full-cycle", "bugfix", "bugfix-retry"]
)
def test_builtin_feature_and_bug_workflows_end_with_pull_request(name: str) -> None:
    definition = workflow(name).definition

    assert definition.stages is not None
    assert definition.stages[-1].name == "Pull Request"
    assert definition.stages[-1].steps == ["pr-description", "pull-request"]
    assert definition.steps[-2].id == "pr-description"
    assert definition.steps[-1].id == "pull-request"


async def test_quick(builtin: Env) -> None:
    run = await builtin.runner().start(
        builtin.repo, workflow("quick"), {"spec": "Add a greeting page"}
    )
    assert run.status is RunStatus.COMPLETED, run.error
    assert called(builtin) == [
        "compose-specify",
        "compose-plan",
        "compose-tasks",
        "compose-implement",
        "compose-converge",
        "compose-review",
        "compose-pr",
    ]
    specify_task = builtin.fake.calls[0][0]
    assert specify_task.args == "Add a greeting page"

    worktree = builtin.worktree(run)
    feature = worktree / "specs" / "001-add-greeting-page"
    assert {p.name for p in feature.iterdir()} == {
        "spec.md",
        "plan.md",
        "tasks.md",
        "review.md",
    }
    for step in ("specify", "plan", "tasks", "implement"):
        (row,) = builtin.exec_of(run, step)
        assert row.files_changed == 1 and row.cost_usd == pytest.approx(0.01), step

    # implement gets no extra tools unless asked
    implement_options = builtin.fake.calls[3][2]
    assert implement_options.engine_options == {"allowed_tools": [""]}
    assert build_options(worktree, implement_options).allowed_tools == ALWAYS_ALLOWED


def converging(gaps: int) -> object:
    """converge appends one open task for its first ``gaps`` rounds; implement checks
    every open task off."""
    rounds: list[int] = []

    def script(task: EngineTask, cwd: Path, options: EngineOptions) -> Script:
        tasks = f"specs/{options.env['COMPOSE_FEATURE']}/tasks.md"
        text = (cwd / tasks).read_text() if (cwd / tasks).exists() else ""
        if task.text == "compose-converge":
            rounds.append(1)
            if len(rounds) > gaps:
                return Script([Act(say="CONVERGED: the code meets the spec, plan and tasks.")])
            line = (
                f"\n## Phase {len(rounds) + 1}: Convergence\n- [ ] T9{len(rounds)} Gap (missing)\n"
            )
            return Script(edit(tasks, text + line))
        if task.text == "compose-implement" and "- [ ]" in text:
            return Script(edit(tasks, text.replace("- [ ]", "- [x]")))
        return skills(task, cwd, options)

    script.rounds = rounds  # type: ignore[attr-defined]
    return script


async def test_quick_converges_remaining_work(builtin: Env) -> None:
    builtin.fake.scripts = converging(gaps=1)  # type: ignore[assignment]
    run = await builtin.runner().start(builtin.repo, workflow("quick"), {"spec": "Add login"})
    assert run.status is RunStatus.COMPLETED, run.error
    assert called(builtin)[3:] == [
        "compose-implement",
        "compose-converge",
        "compose-implement",
        "compose-converge",
        "compose-review",
        "compose-pr",
    ]
    gaps = builtin.exec_of(run, "implement-gaps")
    assert len(gaps) == 1 and gaps[0].files_changed == 1
    tasks = builtin.worktree(run) / "specs" / "001-add-login" / "tasks.md"
    assert "- [x] T91 Gap (missing)" in tasks.read_text()
    assert [r.output and r.output["exit_code"] for r in builtin.exec_of(run, "open-tasks")] == [
        0,
        1,
    ]


async def test_converge_stops_after_three_rounds(builtin: Env) -> None:
    script = converging(gaps=10)
    builtin.fake.scripts = script  # type: ignore[assignment]
    run = await builtin.runner().start(builtin.repo, workflow("quick"), {"spec": "Add login"})
    assert run.status is RunStatus.COMPLETED, run.error
    assert len(script.rounds) == 3  # type: ignore[attr-defined]
    assert len(builtin.exec_of(run, "implement-gaps")) == 3


def stuck(task: EngineTask, cwd: Path, options: EngineOptions) -> Script:
    """converge always reports a gap; implement is refused and changes nothing."""
    tasks = f"specs/{options.env['COMPOSE_FEATURE']}/tasks.md"
    if task.text == "compose-converge":
        text = (cwd / tasks).read_text()
        return Script(edit(tasks, text + "\n## Phase 9: Convergence\n- [ ] T90 Gap\n"))
    if task.text == "compose-implement" and (cwd / tasks).exists():
        return Script([Act(say="Couldn't run the tests: the command needs approval.")])
    return skills(task, cwd, options)


@pytest.mark.parametrize(
    ("name", "step", "inputs"),
    [
        ("quick", "implement-gaps", {}),
        (
            "full-cycle",
            "implement-gaps",
            {"review_spec_verdict": "approve", "review_plan_verdict": "approve"},
        ),
        ("automated", "implement-remaining", {"skip_clarify": "true", "with_skills": "false"}),
    ],
)
async def test_converge_stops_when_implement_changes_nothing(
    builtin: Env, name: str, step: str, inputs: dict[str, str]
) -> None:
    builtin.fake.scripts = stuck
    run = await builtin.runner().start(
        builtin.repo, workflow(name), {"spec": "Add login", **inputs}
    )
    if name == "automated":
        assert run.status is RunStatus.COMPLETED
        assert run.outputs and run.outputs["verification"]["outcome"] == "buggy"
    else:
        assert run.status is RunStatus.COMPLETED, run.error
    assert called(builtin).count("compose-converge") == 1
    (gaps,) = builtin.exec_of(run, step)
    assert gaps.files_changed == 0


async def test_converge_can_be_turned_off(builtin: Env) -> None:
    inputs = {"spec": "Add login", "converge": "false"}
    run = await builtin.runner().start(builtin.repo, workflow("quick"), inputs)
    assert run.status is RunStatus.COMPLETED, run.error
    assert called(builtin)[-1] == "compose-pr"


async def test_quick_allowed_tools(builtin: Env) -> None:
    inputs = {"spec": "Add search", "allowed_tools": "Bash(npm test), Bash(npm run lint)"}
    run = await builtin.runner().start(builtin.repo, workflow("quick"), inputs)
    assert run.status is RunStatus.COMPLETED, run.error
    options = {task.text: opts for task, _, opts in builtin.fake.calls}
    claude = build_options(builtin.worktree(run), options["compose-implement"])
    assert claude.allowed_tools == [*ALWAYS_ALLOWED, "Bash(npm test)", "Bash(npm run lint)"]
    assert build_options(Path("."), options["compose-plan"]).allowed_tools == ALWAYS_ALLOWED


def review_with_status(marker: str, *, write_report: bool = True) -> object:
    def script(task: EngineTask, cwd: Path, options: EngineOptions) -> Script:
        if task.text != "compose-review":
            return skills(task, cwd, options)
        feature_dir = f"specs/{options.env['COMPOSE_FEATURE']}"
        actions = edit(f"{feature_dir}/review.md", "# Review\n") if write_report else []
        return Script(actions, final_text=marker)

    return script


@pytest.mark.parametrize(
    ("marker", "write_report"),
    [
        ("unexpected output", True),
        ("REVIEW_GATE: CLEAR", False),
        ("REVIEW_GATE: CLEAR\nREVIEW_GATE: BLOCKED", True),
    ],
)
async def test_review_contract_fails_closed(
    builtin: Env, marker: str, write_report: bool
) -> None:
    builtin.fake.scripts = review_with_status(marker, write_report=write_report)  # type: ignore[assignment]
    run = await builtin.runner().start(
        builtin.repo, workflow("quick"), {"spec": "Add login"}
    )
    assert run.status is RunStatus.FAILED
    (result,) = builtin.exec_of(run, "review-result")
    assert result.status.value == "failed"
    assert builtin.exec_of(run, "review-gate-check") == []


@pytest.mark.parametrize(
    ("choice", "expected_status"),
    [("approve", RunStatus.COMPLETED), ("reject", RunStatus.ABORTED)],
)
async def test_blocked_review_pauses_for_approval(
    builtin: Env, choice: str, expected_status: RunStatus
) -> None:
    builtin.fake.scripts = review_with_status("REVIEW_GATE: BLOCKED")  # type: ignore[assignment]
    runner = builtin.runner()
    run = await runner.start(builtin.repo, workflow("quick"), {"spec": "Add login"})
    assert run.status is RunStatus.PAUSED and run.current_step_id == "review-approval"
    report = builtin.worktree(run) / "specs" / "001-add-login" / "review.md"
    assert report.exists()

    run = await runner.resume(run.id, choice=choice)
    assert run.status is expected_status


async def test_full_cycle_pauses_at_both_reviews(builtin: Env) -> None:
    runner = builtin.runner()
    run = await runner.start(builtin.repo, workflow("full-cycle"), {"spec": "Export to CSV"})
    assert run.status is RunStatus.PAUSED
    assert run.current_step_id == "review-spec"
    assert called(builtin) == ["compose-constitution", "compose-specify"]  # no clarify
    gate_messages = [e["message"] for e in builtin.events if e["type"] == "gate_waiting"]
    assert gate_messages == ["Review specs/001-export-csv/spec.md before planning."]

    run = await runner.resume(run.id, choice="approve")
    assert run.status is RunStatus.PAUSED and run.current_step_id == "review-plan"
    assert called(builtin)[-1] == "compose-plan"

    run = await runner.resume(run.id, choice="approve")
    assert run.status is RunStatus.COMPLETED, run.error
    assert called(builtin)[2:] == [
        "compose-plan",
        "compose-tasks",
        "compose-analyze",
        "compose-implement",
        "compose-converge",
        "compose-review",
        "compose-pr",
    ]
    (constitution,) = builtin.exec_of(run, "constitution")
    assert constitution.status.value == "completed"


async def test_full_cycle_with_answers_clarify_and_constitution(
    builtin: Env, run_git: object
) -> None:
    memory = builtin.repo_path / ".compose" / "memory"
    memory.mkdir(parents=True)
    (memory / "constitution.md").write_text("# Principles\n")
    subprocess.run(["git", "add", "."], cwd=builtin.repo_path, check=True)
    subprocess.run(["git", "commit", "-qm", "constitution"], cwd=builtin.repo_path, check=True)

    inputs = {
        "spec": "Dark mode",
        "clarify": "yes",
        "review_spec_verdict": "approve",
        "review_plan_verdict": "approve",
    }
    run = await builtin.runner().start(builtin.repo, workflow("full-cycle"), inputs)
    assert run.status is RunStatus.COMPLETED, run.error
    assert called(builtin) == [
        "compose-specify",
        "compose-clarify",
        "compose-plan",
        "compose-tasks",
        "compose-analyze",
        "compose-implement",
        "compose-converge",
        "compose-review",
        "compose-pr",
    ]
    assert builtin.exec_of(run, "constitution") == []
    spec = builtin.worktree(run) / "specs" / "001-dark-mode" / "spec.md"
    assert spec.read_text() == "compose-specify Dark mode\ncompose-clarify \n"


async def test_full_cycle_rejected_spec_aborts(builtin: Env) -> None:
    inputs = {"spec": "Risky idea", "review_spec_verdict": "reject"}
    run = await builtin.runner().start(builtin.repo, workflow("full-cycle"), inputs)
    assert run.status is RunStatus.ABORTED
    assert "review-spec" in (run.error or "")
    assert "compose-plan" not in called(builtin)


async def test_automated_is_the_default_workflow(builtin: Env) -> None:
    created = builtin.runner().create_run(builtin.repo, None, {"spec": "Add a wishlist"})
    assert created.workflow_id == "automated"


async def test_automated_pauses_at_clarify_then_runs_to_the_end(builtin: Env) -> None:
    runner = builtin.runner()
    inputs = {"spec": "Export to CSV", "with_skills": "false"}
    run = await runner.start(builtin.repo, workflow("automated"), inputs)
    assert run.status is RunStatus.PAUSED and run.current_step_id == "clarify-gate"
    assert called(builtin) == ["compose-constitution", "compose-specify", "compose-clarify"]

    run = await runner.resume(run.id, choice="approve")
    assert run.status is RunStatus.COMPLETED, run.error
    assert called(builtin)[3:] == [
        "compose-plan",
        "compose-tasks",
        "compose-analyze",
        "compose-implement",
        "compose-converge",
        "compose-review",
        "compose-pr",
    ]
    assert builtin.fake.calls[1][0].args == "Export to CSV"
    # no model inputs: every step falls back to the configured default model
    assert {opts.model for _, _, opts in builtin.fake.calls} == {"default-model"}


async def test_automated_options_models_and_convergence(builtin: Env) -> None:
    builtin.fake.scripts = converging(gaps=1)  # type: ignore[assignment]
    inputs = {
        "spec": "Add login",
        "skip_clarify": "true",
        "with_skills": "false",
        "with_checklist": "true",
        "checklist_topic": "security",
        "reasoning": "claude-haiku-5-5",
        "plan": "claude-opus-5-5",
        "code": "claude-sonnet-5-5",
        "allowed_tools": "Bash(npm test)",
    }
    run = await builtin.runner().start(builtin.repo, workflow("automated"), inputs)
    assert run.status is RunStatus.COMPLETED, run.error
    calls = [(task.text, task.args, opts.model) for task, _, opts in builtin.fake.calls]
    assert [(text, model) for text, _, model in calls] == [
        ("compose-constitution", "claude-haiku-5-5"),
        ("compose-specify", "claude-haiku-5-5"),
        ("compose-plan", "claude-opus-5-5"),
        ("compose-checklist", "claude-haiku-5-5"),
        ("compose-tasks", "claude-haiku-5-5"),
        ("compose-analyze", "claude-haiku-5-5"),
        ("compose-implement", "claude-sonnet-5-5"),
        ("compose-converge", "claude-haiku-5-5"),
        ("compose-implement", "claude-sonnet-5-5"),
        ("compose-review", "claude-haiku-5-5"),
        ("compose-pr", "claude-haiku-5-5"),
    ]
    assert calls[3][1] == "security"
    remaining = builtin.exec_of(run, "implement-remaining")
    assert len(remaining) == 1 and remaining[0].model == "claude-sonnet-5-5"
    implement_options = next(
        options for task, _, options in builtin.fake.calls if task.text == "compose-implement"
    )
    claude = build_options(builtin.worktree(run), implement_options)
    assert claude.allowed_tools == [*ALWAYS_ALLOWED, "Bash(npm test)"]


async def test_automated_rejected_clarify_aborts(builtin: Env) -> None:
    inputs = {"spec": "Risky idea", "review_clarify_verdict": "reject"}
    run = await builtin.runner().start(builtin.repo, workflow("automated"), inputs)
    assert run.status is RunStatus.ABORTED
    assert "compose-plan" not in called(builtin)


def fixer(passes_on: int | None, verdict: str = "verified") -> object:
    attempts: list[str] = []

    def script(task: EngineTask, cwd: Path, options: EngineOptions) -> Script:
        feature_dir = f"specs/{options.env['COMPOSE_FEATURE']}"
        if task.text == "compose-bug-assess":
            return Script(edit(f"{feature_dir}/assessment.md", "Verdict: valid\n"))
        if task.text == "compose-bug-fix":
            attempts.append(task.args or "")
            n = len(attempts)
            fixed = passes_on is not None and n >= passes_on
            return Script(edit("attempt.txt", f"{n}\n{'fixed' if fixed else 'broken'}\n"))
        if task.text in {"compose-review", "compose-pr"}:
            return skills(task, cwd, options)
        assert task.text == "compose-bug-test"
        report = f"Checks run; see test.md.\nRESULT: {verdict}"
        return Script(
            [*edit(f"{feature_dir}/test.md", f"Result: {verdict}\n"), Act(say=report)],
            final_text=report,
        )

    script.attempts = attempts  # type: ignore[attr-defined]
    return script


TEST_COMMAND = (
    "grep -q fixed attempt.txt || { echo FAILED attempt $(head -1 attempt.txt); exit 1; }"
)
BUG = {"report": "Crash on empty input", "test_command": TEST_COMMAND}


async def test_bugfix_waits_for_the_assessment_review(builtin: Env) -> None:
    builtin.fake.scripts = fixer(passes_on=1)  # type: ignore[assignment]
    runner = builtin.runner()
    run = await runner.start(builtin.repo, workflow("bugfix"), BUG)
    assert run.status is RunStatus.PAUSED and run.current_step_id == "review-assessment"
    assert called(builtin) == ["compose-bug-assess"]
    assert builtin.fake.calls[0][0].args == "Crash on empty input"
    feature = builtin.worktree(run) / "specs" / "001-crash-empty-input"
    assert (feature / "assessment.md").exists()

    run = await runner.resume(run.id, choice="approve")
    assert run.status is RunStatus.COMPLETED, run.error
    assert called(builtin) == [
        "compose-bug-assess",
        "compose-bug-fix",
        "compose-bug-test",
        "compose-review",
        "compose-pr",
    ]
    assert (feature / "test.md").exists()
    assert (feature / "review.md").exists()


async def test_bugfix_rejected_assessment_changes_nothing(builtin: Env) -> None:
    builtin.fake.scripts = fixer(passes_on=1)  # type: ignore[assignment]
    inputs = {**BUG, "review_assessment_verdict": "reject"}
    run = await builtin.runner().start(builtin.repo, workflow("bugfix"), inputs)
    assert run.status is RunStatus.ABORTED
    assert called(builtin) == ["compose-bug-assess"]


async def test_bugfix_loops_until_tests_pass(builtin: Env) -> None:
    script = fixer(passes_on=2)
    builtin.fake.scripts = script  # type: ignore[assignment]
    inputs = {**BUG, "review_assessment_verdict": "approve"}
    run = await builtin.runner().start(builtin.repo, workflow("bugfix"), inputs)
    assert run.status is RunStatus.COMPLETED, run.error

    attempts = script.attempts  # type: ignore[attr-defined]
    assert len(attempts) == 2
    assert "(not run yet)" in attempts[0] and TEST_COMMAND in attempts[0]
    assert "FAILED attempt 1" in attempts[1]
    tests = builtin.exec_of(run, "test")
    assert [(t.iteration, t.output and t.output["exit_code"]) for t in tests] == [(1, 1), (2, 0)]
    verify = next(
        task for task, _, _ in builtin.fake.calls if task.text == "compose-bug-test"
    )
    assert "exited with code 0" in (verify.args or "")


async def test_bugfix_gives_up_after_three_tries(builtin: Env) -> None:
    script = fixer(passes_on=None)
    builtin.fake.scripts = script  # type: ignore[assignment]
    inputs = {**BUG, "review_assessment_verdict": "approve"}
    run = await builtin.runner().start(builtin.repo, workflow("bugfix"), inputs)
    assert len(script.attempts) == 3  # type: ignore[attr-defined]
    tests = builtin.exec_of(run, "test")
    assert [t.output and t.output["exit_code"] for t in tests] == [1, 1, 1]
    # three failed tries: the run fails at converged-check and never reaches verify
    assert run.status is RunStatus.FAILED
    assert builtin.exec_of(run, "converged-check")[-1].status.value == "failed"
    assert builtin.exec_of(run, "verify") == []


@pytest.mark.parametrize("name", ["bugfix", "bugfix-retry"])
async def test_bugfix_failed_verification_fails_at_converged_check(builtin: Env, name: str) -> None:
    """The tests pass but compose-bug-test says ``RESULT: failed``: the run fails at
    converged-check (so its work item is Buggy and Retry runs bugfix-retry)."""
    runner = builtin.runner()
    inputs: dict[str, str] = {**BUG, "review_assessment_verdict": "approve"}
    feature = None
    if name == "bugfix-retry":
        builtin.fake.scripts = fixer(passes_on=None)  # type: ignore[assignment]
        first = await runner.start(builtin.repo, workflow("bugfix"), inputs)
        assert first.status is RunStatus.FAILED
        feature = builtin.db.execute(
            "SELECT name FROM features WHERE id = ?", (first.feature_id,)
        ).fetchone()[0]
        inputs = {"test_command": "true"}
    builtin.fake.scripts = fixer(passes_on=1, verdict="failed")  # type: ignore[assignment]
    run = await runner.start(builtin.repo, workflow(name), inputs, feature=feature)
    assert run.status is RunStatus.FAILED
    assert called(builtin)[-1] == "compose-bug-test"
    check = builtin.exec_of(run, "converged-check")[-1]
    assert check.status.value == "failed"
    assert status.unconverged(builtin.db, run)


async def test_bugfix_partial_verification_completes(builtin: Env) -> None:
    builtin.fake.scripts = fixer(passes_on=1, verdict="partial")  # type: ignore[assignment]
    inputs = {**BUG, "review_assessment_verdict": "approve"}
    run = await builtin.runner().start(builtin.repo, workflow("bugfix"), inputs)
    assert run.status is RunStatus.COMPLETED, run.error


async def test_bugfix_stops_when_the_fix_changes_nothing(builtin: Env) -> None:
    attempts = fixer(passes_on=None)

    def refused_after_first(task: EngineTask, cwd: Path, options: EngineOptions) -> Script:
        """The first fix attempt edits a file; later ones are refused and change nothing."""
        if task.text == "compose-bug-fix" and (cwd / "attempt.txt").exists():
            return Script([Act(say="Couldn't edit anything: the change needs approval.")])
        return attempts(task, cwd, options)  # type: ignore[operator]

    builtin.fake.scripts = refused_after_first
    inputs = {**BUG, "review_assessment_verdict": "approve"}
    run = await builtin.runner().start(builtin.repo, workflow("bugfix"), inputs)
    assert run.status is RunStatus.FAILED
    assert called(builtin).count("compose-bug-fix") == 2
    assert [t.output and t.output["exit_code"] for t in builtin.exec_of(run, "test")] == [1, 1]


SKILLS_MD = """# Suggested skills

- web-design-guidelines (vercel-labs/agent-skills, 120K installs)

## Install

npx skills add vercel-labs/agent-skills@web-design-guidelines # UI review rules
npx skills add anthropics/skills@webapp-testing
npx skills add obra/superpowers@test-driven-development # write the test first
npx skills add someone/skills@TDD
npx skills add someone/bdd-workflow # behaviour first
npx skills add evil/x; touch pwned
"""


def skill_finder(task: EngineTask, cwd: Path, options: EngineOptions) -> Script:
    if task.text == "compose-find-skills":
        return Script(edit(f"specs/{options.env['COMPOSE_FEATURE']}/skills.md", SKILLS_MD))
    return skills(task, cwd, options)


@pytest.fixture
def fake_npx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An npx on PATH that records its arguments instead of installing anything."""
    bin_dir = tmp_path / "fake-bin"
    bin_dir.mkdir()
    log = tmp_path / "npx.log"
    npx = bin_dir / "npx"
    npx.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\n')
    npx.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    return log


# find-skills runs by default: no with_skills input
AUTOMATED_SKILLS = {"spec": "Add a dashboard", "skip_clarify": "true"}


async def test_automated_skips_skills_when_opted_out(builtin: Env) -> None:
    inputs = {"spec": "Add a dashboard", "skip_clarify": "true", "with_skills": "false"}
    run = await builtin.runner().start(builtin.repo, workflow("automated"), inputs)
    assert run.status is RunStatus.COMPLETED, run.error
    assert "compose-find-skills" not in called(builtin)
    (scan,) = builtin.exec_of(run, "open-tasks")
    assert scan.status.value == "completed"
    assert scan.output and scan.output["stdout"] == ""
    assert builtin.exec_of(run, "implement-remaining") == []


async def test_automated_finds_skills_after_plan_and_waits(builtin: Env, fake_npx: Path) -> None:
    builtin.fake.scripts = skill_finder  # type: ignore[assignment]
    runner = builtin.runner()
    run = await runner.start(builtin.repo, workflow("automated"), AUTOMATED_SKILLS)
    assert run.status is RunStatus.PAUSED and run.current_step_id == "skills-gate"
    assert called(builtin)[-2:] == ["compose-plan", "compose-find-skills"]
    find = builtin.fake.calls[-1][0]
    assert "Do not install anything" in (find.args or "")
    assert "this project is spec-driven" in (find.args or "")
    assert not fake_npx.exists()
    # the question names what would be installed, and nothing else
    (listed,) = builtin.exec_of(run, "skills-list")
    assert listed.output and listed.output["stdout"] == (
        "  - vercel-labs/agent-skills@web-design-guidelines: UI review rules\n"
        "  - anthropics/skills@webapp-testing"
    )
    assert listed.output["stdout"] in (run.error or "")

    run = await runner.resume(run.id, choice="install")
    assert run.status is RunStatus.COMPLETED, run.error
    assert called(builtin).index("compose-tasks") > called(builtin).index("compose-find-skills")
    installs = fake_npx.read_text().splitlines()
    assert installs == [
        "--yes skills add vercel-labs/agent-skills@web-design-guidelines -a claude-code -y",
        "--yes skills add anthropics/skills@webapp-testing -a claude-code -y",
    ]  # the malformed line and the test-driven skills never reach npx
    assert not (builtin.worktree(run) / "pwned").exists()
    (install,) = builtin.exec_of(run, "skills-install")
    assert install.status.value == "completed"


async def test_automated_installs_only_approved_skills(builtin: Env, fake_npx: Path) -> None:
    builtin.fake.scripts = skill_finder  # type: ignore[assignment]
    runner = builtin.runner()
    run = await runner.start(builtin.repo, workflow("automated"), AUTOMATED_SKILLS)
    assert run.status is RunStatus.PAUSED
    run = await runner.resume(
        run.id,
        inputs={"approved_skills": "anthropics/skills@webapp-testing"},
        choice="install",
    )
    assert run.status is RunStatus.COMPLETED, run.error
    assert fake_npx.read_text().splitlines() == [
        "--yes skills add anthropics/skills@webapp-testing -a claude-code -y"
    ]


async def test_automated_asks_nothing_when_no_skill_is_suggested(builtin: Env) -> None:
    """The default scripts suggest nothing, so there is no gate to stop at."""
    run = await builtin.runner().start(builtin.repo, workflow("automated"), AUTOMATED_SKILLS)
    assert run.status is RunStatus.COMPLETED, run.error
    assert "compose-find-skills" in called(builtin)
    assert builtin.exec_of(run, "skills-gate") == []


async def test_automated_rejected_skills_are_not_installed(builtin: Env, fake_npx: Path) -> None:
    builtin.fake.scripts = skill_finder  # type: ignore[assignment]
    inputs = {**AUTOMATED_SKILLS, "review_skills_verdict": "reject"}
    run = await builtin.runner().start(builtin.repo, workflow("automated"), inputs)
    assert run.status is RunStatus.COMPLETED, run.error
    assert builtin.exec_of(run, "skills-install") == []
    assert not fake_npx.exists()
    assert "compose-implement" in called(builtin)




AUTOMATED = {"spec": "Add login", "skip_clarify": "true", "with_skills": "false"}


def failed_step(env: Env, run: object) -> str | None:
    rows = [r for r in env.exec_of(run, "converged-check")]  # type: ignore[arg-type]
    return rows[-1].step_id if rows and rows[-1].status.value == "failed" else None


async def test_automated_reports_buggy_when_tasks_open(builtin: Env) -> None:
    builtin.fake.scripts = stuck  # converge adds a gap, implement ticks nothing
    run = await builtin.runner().start(builtin.repo, workflow("automated"), AUTOMATED)
    assert run.status is RunStatus.COMPLETED
    assert run.outputs and run.outputs["verification"]["outcome"] == "buggy"
    (check,) = builtin.exec_of(run, "converged-check")
    assert check.output and check.output["stdout"].startswith("open_tasks\n")


async def test_automated_completes_when_tasks_done(builtin: Env) -> None:
    builtin.fake.scripts = converging(gaps=1)  # type: ignore[assignment]
    run = await builtin.runner().start(builtin.repo, workflow("automated"), AUTOMATED)
    assert run.status is RunStatus.COMPLETED, run.error
    (check,) = builtin.exec_of(run, "converged-check")
    assert check.status.value == "completed"


async def test_bugfix_fails_unconverged_when_tests_fail(builtin: Env) -> None:
    builtin.fake.scripts = fixer(passes_on=None)  # type: ignore[assignment]
    inputs = {**BUG, "test_command": "false", "review_assessment_verdict": "approve"}
    run = await builtin.runner().start(builtin.repo, workflow("bugfix"), inputs)
    assert run.status is RunStatus.FAILED
    assert failed_step(builtin, run) == "converged-check"
    (check,) = builtin.exec_of(run, "converged-check")
    assert check.output and "unconverged: tests still fail" in check.output["stderr"]
    assert "compose-bug-test" not in called(builtin)


async def test_bugfix_completes_when_tests_pass(builtin: Env) -> None:
    builtin.fake.scripts = fixer(passes_on=1)  # type: ignore[assignment]
    inputs = {**BUG, "test_command": "true", "review_assessment_verdict": "approve"}
    run = await builtin.runner().start(builtin.repo, workflow("bugfix"), inputs)
    assert run.status is RunStatus.COMPLETED, run.error
    assert called(builtin)[-1] == "compose-pr"


def test_retry_workflows_validate() -> None:
    for name in ("automated-retry", "bugfix-retry"):
        loaded = workflow(name)
        assert loaded.id == name and loaded.source == "builtin"
        assert loaded.definition.workflow.execution_scope == "feature"
    assert workflow("bugfix-retry").definition.inputs["test_command"].required
    assert {"reasoning", "code", "allowed_tools"} <= set(
        workflow("automated-retry").definition.inputs
    )


async def test_automated_retry_runs_only_converge(builtin: Env) -> None:
    builtin.fake.scripts = stuck
    runner = builtin.runner()
    first = await runner.start(builtin.repo, workflow("automated"), AUTOMATED)
    assert first.outputs and first.outputs["verification"]["outcome"] == "buggy"
    feature = builtin.db.execute(
        "SELECT name FROM features WHERE id = ?", (first.feature_id,)
    ).fetchone()[0]
    builtin.fake.calls.clear()
    builtin.fake.scripts = converging(gaps=0)  # type: ignore[assignment]
    run = await runner.start(builtin.repo, workflow("automated-retry"), {}, feature=feature)
    assert run.feature_id == first.feature_id
    assert run.status is RunStatus.COMPLETED, run.error
    assert "compose-specify" not in called(builtin)
    assert called(builtin) == ["compose-converge", "compose-implement"]
    assert builtin.exec_of(run, "converged-check")[-1].status.value == "completed"


async def test_bugfix_retry_runs_fix_loop_then_verify(builtin: Env) -> None:
    builtin.fake.scripts = fixer(passes_on=None)  # type: ignore[assignment]
    runner = builtin.runner()
    inputs = {**BUG, "test_command": "false", "review_assessment_verdict": "approve"}
    first = await runner.start(builtin.repo, workflow("bugfix"), inputs)
    assert first.status is RunStatus.FAILED
    feature = builtin.db.execute(
        "SELECT name FROM features WHERE id = ?", (first.feature_id,)
    ).fetchone()[0]
    builtin.fake.calls.clear()
    builtin.fake.scripts = fixer(passes_on=1)  # type: ignore[assignment]
    retry = {"test_command": "true", "allowed_tools": "Bash(npm test)"}
    run = await runner.start(builtin.repo, workflow("bugfix-retry"), retry, feature=feature)
    assert run.status is RunStatus.COMPLETED, run.error
    assert called(builtin) == ["compose-bug-fix", "compose-bug-test", "compose-pr"]
