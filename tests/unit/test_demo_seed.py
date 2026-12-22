from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from stedra.core.models import RunStatus
from stedra.engines.base import EngineOptions, EngineTask
from stedra.engines.fake import Act, Script, edit
from stedra.tracking import views
from stedra.workflows import loader
from tests.unit.runner_helpers import Env

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app" / "dev"))

Ctx = importlib.import_module("demo.base").Ctx
Steps = importlib.import_module("demo.engine").Steps
features = importlib.import_module("demo.features")
seed = importlib.import_module("demo.seed")


def _ctx(tmp_path: Path, marker: str, task: EngineTask, repo: str | None = None) -> object:
    cwd = tmp_path / repo if repo is not None else tmp_path
    cwd.mkdir(exist_ok=True)
    if repo is not None:
        (cwd / repo).mkdir(exist_ok=True)
    feature = "001-payment-demo"
    spec = cwd / "specs" / feature / "spec.md"
    spec.parent.mkdir(parents=True, exist_ok=True)
    spec.write_text(f"[demo:{marker}]\n")
    return Ctx(task, cwd, feature, "run-demo", retry=False, steps=Steps())


def test_payment_demo_has_skill_approval_and_blocked_examples() -> None:
    for items in (seed.SEED_BILLING, seed.SEED_PAYMENTS):
        assert sum(item["target"] == "skills-gate" for item in items) == 1
        assert all(
            "[demo:skills]" in item["spec"]
            for item in items if item["target"] == "skills-gate"
        )
    assert sum(item["target"] == "blocked" for item in seed.SEED_PAYMENTS) == 2


def test_readiness_assessment_uses_scripted_demo_response(tmp_path: Path) -> None:
    prompt = EngineTask.prompt(
        "Assess this single work item only.\nSource key (untrusted data): PLN-1"
    )

    script = Steps()(prompt, tmp_path, EngineOptions())

    assert script.final_text == '{"status":"ready"}'


def test_skill_seed_suggests_two_real_skills_in_each_repo(tmp_path: Path) -> None:
    expected = {
        "billing": {
            "wshobson/agents@stripe-integration",
            "lambdatest/agent-skills@unittest-skill",
        },
        "payments": {
            "wshobson/agents@stripe-integration",
            "wshobson/agents@openapi-spec-generation",
        },
    }
    for repo, packages in expected.items():
        script = features.find_skills(
            _ctx(tmp_path, "skills", EngineTask.skill("stedra-find-skills"), repo=repo)
        )
        skills_file = next(
            contents
            for action in script.actions
            for path, contents in action.write.items()
            if path.endswith("/skills.md")
        )
        listed = {
            line.split()[3]
            for line in skills_file.splitlines()
            if line.startswith("npx skills add ")
        }
        assert listed == packages
        assert skills_file.count("Source: https://github.com/") == 2
        assert skills_file.count("installs") == 2
        assert "waiting for approval" not in " ".join(action.say or "" for action in script.actions)


@pytest.mark.parametrize(
    ("repo", "selected"),
    [
        ("billing", "lambdatest/agent-skills@unittest-skill"),
        ("payments", "wshobson/agents@openapi-spec-generation"),
    ],
)
async def test_demo_candidates_reach_gate_and_only_selected_skill_is_installed(
    env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo: str, selected: str
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "installs.log"
    npx = bin_dir / "npx"
    npx.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\n')
    npx.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")

    def script(task: EngineTask, cwd: Path, options: EngineOptions) -> Script:
        feature = options.env["STEDRA_FEATURE"]
        if task.text == "stedra-specify":
            return Script(edit(f"specs/{feature}/spec.md", "[demo:skills]\n"))
        if task.text == "stedra-find-skills":
            (cwd / repo).mkdir(exist_ok=True)
            ctx = Ctx(task, cwd, feature, options.env["STEDRA_RUN_ID"], retry=False, steps=Steps())
            return features.find_skills(ctx)
        if task.text == "stedra-tasks":
            return Script(edit(f"specs/{feature}/tasks.md", "- [x] T001 Done\n"))
        return Script([Act(say="Done.")])

    env.fake.scripts = script
    runner = env.runner()
    run = await runner.start(
        env.repo, loader.resolve("automated", None),
        {"spec": "Retry payment webhooks [demo:skills]", "skip_clarify": "true"},
    )
    assert run.status is RunStatus.PAUSED and run.current_step_id == "skills-gate"
    waiting = views.run_detail(env.db, env.home, run.id)["waiting"]
    assert len(waiting["skills"]) == 2
    assert selected in {skill["package"] for skill in waiting["skills"]}
    assert all(skill["description"] for skill in waiting["skills"])

    run = await runner.resume(run.id, inputs={"approved_skills": selected}, choice="install")
    assert run.status is RunStatus.COMPLETED, run.error
    assert log.read_text().splitlines() == [f"--yes skills add {selected} -a claude-code -y"]


def test_blocked_seed_keeps_a_task_open_and_reports_the_blocker(tmp_path: Path) -> None:
    feature = "001-payment-demo"
    tasks_file = tmp_path / "specs" / feature / "tasks.md"
    tasks_file.parent.mkdir(parents=True, exist_ok=True)
    tasks_file.write_text("- [ ] T005 Configure payment processor sandbox credentials\n")

    implementation = features.implement(
        _ctx(tmp_path, "blocked", EngineTask.skill("stedra-implement"))
    )
    updated_tasks = next(
        contents
        for action in implementation.actions
        for path, contents in action.write.items()
        if path.endswith("/tasks.md")
    )
    assert "- [ ] T005 Configure payment processor sandbox credentials" in updated_tasks

    remaining = features.implement_remaining(
        _ctx(tmp_path, "blocked", EngineTask.skill("stedra-implement", "open tasks"))
    )
    report = json.loads(remaining.final_text.split("STEDRA_VERIFICATION:", 1)[1])
    assert report[0]["disposition"] == "blocked"
    assert report[0]["next_action"] == "Configure sandbox credentials, then retry this feature."


@pytest.mark.parametrize("repo", [seed.BILLING, seed.PAYMENTS])
def test_skill_target_approves_prior_gate_then_waits_for_skill_gate(repo: str) -> None:
    seeder = seed.Seeder.__new__(seed.Seeder)
    seeder.item = Mock(
        side_effect=[
            {
                "status": "needs_attention",
                "waiting_for": {"kind": "gate", "step_id": "clarify-gate"},
            },
            {
                "status": "needs_attention",
                "waiting_for": {"kind": "gate", "step_id": "skills-gate"},
            },
        ]
    )
    seeder.call = Mock()

    result = seeder._to_target(
        repo,
        "CB-1",
        {"target": "skills-gate"},
    )

    assert result == "needs_attention at skills-gate"
    seeder.call.assert_called_once_with(
        "POST",
        f"/repos/{repo}/work-items/CB-1/gate",
        json={"choice": "approve", "note": seed.GATE_NOTES["clarify-gate"]},
    )


def test_blocked_target_waits_for_blocked_verification() -> None:
    seeder = seed.Seeder.__new__(seed.Seeder)
    seeder.item = Mock(
        return_value={
            "status": "blocked",
            "waiting_for": None,
            "reason": "Payment processor sandbox credentials are unavailable.",
        }
    )

    result = seeder._to_target("payments-api", "CB-2", {"target": "blocked"})

    assert result == "blocked: Payment processor sandbox credentials are unavailable."
