"""A person's pause (between steps) and a run's own engine."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from stedra.core import store
from stedra.core.config import Config, DefaultsConfig
from stedra.core.models import ExecStatus, Run, RunStatus
from stedra.engines.fake import FakeEngine
from stedra.engines.registry import EngineRegistry
from stedra.runner import runner as runner_module
from stedra.runner.errors import RunError
from stedra.runner.runner import Runner
from stedra.tracking import views
from tests.unit.runner_helpers import Env

THREE_STEPS = """
workflow: {id: three, name: Three}
steps:
  - {id: one, run: "sleep 0.5"}
  - {id: two, run: "echo two"}
  - {id: three, run: "echo three"}
"""


async def _pause_during(env: Env, runner: Runner, run: Run, step_id: str, by: str = "Ana") -> Run:
    """Execute ``run``, ask for a pause once ``step_id`` has started, and wait for the run."""
    task = asyncio.create_task(runner.execute(run.id))
    for _ in range(500):
        await asyncio.sleep(0.02)
        if env.exec_of(run, step_id):
            break
    assert env.exec_of(run, step_id), f"{step_id} never started"
    asked = runner.request_pause(run.id, by)
    assert asked.status is RunStatus.RUNNING and asked.pause_requested
    return await asyncio.wait_for(task, timeout=10)


def _flag(env: Env, run: Run) -> int:
    row = env.db.execute("SELECT pause_requested FROM runs WHERE id = ?", (run.id,)).fetchone()
    return int(row[0])


async def test_pause_stops_before_next_step(env: Env) -> None:
    runner = env.runner()
    run = runner.create_run(env.repo, env.workflow(THREE_STEPS))
    paused = await _pause_during(env, runner, run, "one")

    assert paused.status is RunStatus.PAUSED
    state = env.files(run).read_state()
    assert (state.paused_at, state.paused_by) == ("two", "Ana")
    assert env.exec_of(run, "one")[0].status is ExecStatus.COMPLETED
    assert env.exec_of(run, "two") == []
    assert _flag(env, run) == 0
    events = env.files(run).read_events()
    assert {"type": "pause_requested", "by": "Ana"}.items() <= next(
        e for e in events if e["type"] == "pause_requested"
    ).items()
    pause = next(e for e in events if e["type"] == "run_paused")
    assert (pause["by"], pause["at"]) == ("Ana", "two")
    brief = views.run_brief(env.db, store.get(env.db, Run, run.id), env.home)  # type: ignore[arg-type]
    assert brief["paused_by"] == "Ana"


async def test_resume_after_pause_finishes(env: Env) -> None:
    runner = env.runner()
    run = runner.create_run(env.repo, env.workflow(THREE_STEPS))
    await _pause_during(env, runner, run, "one")
    with pytest.raises(RunError, match="is not waiting at a gate"):
        runner.prepare_resume(run.id, choice="approve")  # a person's pause is no gate

    done = await runner.resume(run.id)
    assert done.status is RunStatus.COMPLETED, done.error
    assert env.files(run).read_state().paused_by is None
    for step_id in ("one", "two", "three"):
        assert len(env.exec_of(run, step_id)) == 1
    detail = views.run_detail(env.db, env.home, run.id)
    assert detail["paused_by"] is None


async def test_pause_inside_do_while_resumes_to_completion(env: Env) -> None:
    wf = env.workflow(
        """
        workflow: {id: loop, name: Loop}
        steps:
          - id: again
            type: do-while
            max_iterations: 2
            condition: "true"
            steps:
              - {id: slow, run: "sleep 0.5"}
              - {id: quick, run: "echo quick"}
          - {id: after, run: "echo after"}
        """
    )
    runner = env.runner()
    run = runner.create_run(env.repo, wf)
    paused = await _pause_during(env, runner, run, "slow")

    assert paused.status is RunStatus.PAUSED, paused.error
    state = env.files(run).read_state()
    assert state.paused_by == "Ana"
    assert state.paused_at is not None and state.paused_at.endswith("quick")
    assert env.exec_of(run, "quick") == []
    assert env.exec_of(run, "again")[0].status is ExecStatus.PAUSED

    done = await runner.resume(run.id)
    assert done.status is RunStatus.COMPLETED, done.error
    assert [e.iteration for e in env.exec_of(run, "slow")] == [1, 2]  # not re-run
    assert [e.iteration for e in env.exec_of(run, "quick")] == [1, 2]
    loops = env.exec_of(run, "again")
    assert len(loops) == 1 and loops[0].output == {"iterations": 2, "exhausted": True}
    assert len(env.exec_of(run, "after")) == 1


async def test_pause_inside_called_workflow(env: Env) -> None:
    child_dir = env.repo_path / ".stedra" / "workflows" / "child"
    child_dir.mkdir(parents=True)
    (child_dir / "workflow.yml").write_text(
        """
workflow: {id: child, name: Child}
steps:
  - {id: slow, run: "sleep 0.5"}
  - {id: quick, run: "echo quick"}
"""
    )
    wf = env.workflow(
        """
        workflow: {id: parent, name: Parent}
        steps:
          - {id: call, type: workflow, workflow: child}
          - {id: after, run: "echo after"}
        """
    )
    runner = env.runner()
    run = runner.create_run(env.repo, wf)
    task = asyncio.create_task(runner.execute(run.id))
    for _ in range(500):
        await asyncio.sleep(0.02)
        if env.db.execute("SELECT 1 FROM step_execs WHERE step_id = 'slow'").fetchone():
            break
    runner.request_pause(run.id, "Ana")
    paused = await asyncio.wait_for(task, timeout=10)

    assert paused.status is RunStatus.PAUSED, paused.error
    assert env.files(run).read_state().paused_by == "Ana"
    assert env.db.execute("SELECT 1 FROM step_execs WHERE step_id = 'quick'").fetchone() is None

    done = await runner.resume(run.id)
    assert done.status is RunStatus.COMPLETED, done.error
    slow = env.db.execute("SELECT COUNT(*) FROM step_execs WHERE step_id = 'slow'").fetchone()
    assert slow[0] == 1


async def test_pause_then_gate_keeps_gate(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = env.runner()
    gate_execute = runner_module.LEAF_EXECUTORS["gate"]

    async def asked_then_gate(rc: Any, step: Any, row: Any, scope: Any) -> Any:
        runner.request_pause(rc.run.id, "Ana")  # asked for after the step started
        return await gate_execute(rc, step, row, scope)

    monkeypatch.setitem(runner_module.LEAF_EXECUTORS, "gate", asked_then_gate)
    wf = env.workflow(
        """
        workflow: {id: g, name: G}
        steps:
          - {id: review, type: gate, message: "ok?"}
          - {id: after, run: "echo after"}
        """
    )
    run = runner.create_run(env.repo, wf)
    paused = await runner.execute(run.id)

    assert paused.status is RunStatus.PAUSED
    state = env.files(run).read_state()
    assert (state.paused_at, state.paused_by) == ("review", None)
    assert _flag(env, run) == 0
    waiting = views.waiting_gate(env.home, paused)
    assert waiting is not None and waiting["message"] == "ok?"

    monkeypatch.setitem(runner_module.LEAF_EXECUTORS, "gate", gate_execute)
    done = await runner.resume(run.id, choice="approve")
    assert done.status is RunStatus.COMPLETED, done.error


async def test_pause_finished_run_refused(env: Env) -> None:
    runner = env.runner()
    run = await runner.start(env.repo, env.workflow(THREE_STEPS))
    assert run.status is RunStatus.COMPLETED
    with pytest.raises(RunError, match=f"Run {run.id} is completed; only a running run can be"):
        runner.request_pause(run.id, "Ana")


async def test_pause_created_run_pauses_at_once(env: Env) -> None:
    runner = env.runner()
    run = runner.create_run(env.repo, env.workflow(THREE_STEPS))
    paused = runner.request_pause(run.id, "Ana")

    assert paused.status is RunStatus.PAUSED
    assert store.get(env.db, Run, run.id).status is RunStatus.PAUSED  # type: ignore[union-attr]
    assert env.files(run).read_state().paused_by == "Ana"
    assert env.exec_of(run, "one") == []
    with pytest.raises(RunError, match="is paused; only a running run can be paused"):
        runner.request_pause(run.id, "Ana")

    done = await runner.resume(run.id)
    assert done.status is RunStatus.COMPLETED, done.error
    assert env.files(run).read_state().paused_by is None


async def test_run_engine_overrides_default(env: Env) -> None:
    second = FakeEngine(name="fake2")
    runner = Runner(
        env.db,
        env.home,
        engines=EngineRegistry({"fake": env.fake, "fake2": second}),
        config=Config(defaults=DefaultsConfig(engine="fake", model="default-model")),
    )
    wf = env.workflow("workflow: {id: e, name: E}\nsteps: [{id: ask, prompt: hello}]\n")
    run = runner.create_run(env.repo, wf, engine="fake2")
    assert run.engine == "fake2"
    done = await runner.execute(run.id)

    assert done.status is RunStatus.COMPLETED, done.error
    assert env.exec_of(run, "ask")[0].engine == "fake2"
    assert len(second.calls) == 1 and env.fake.calls == []
    assert views.run_brief(env.db, done)["engine"] == "fake2"

    auto = runner.create_run(env.repo, wf, engine="auto")
    assert auto.engine is None
    assert store.get(env.db, Run, auto.id).engine is None  # type: ignore[union-attr]


async def test_stale_pause_flag_does_not_pause_a_new_execution(env: Env) -> None:
    """A pause asked for while the run wasn't executing (say, just as it failed) is not
    carried into its next execution."""
    runner = env.runner()
    run = runner.create_run(env.repo, env.workflow(THREE_STEPS.replace("sleep 0.5", "true")))
    env.db.execute("UPDATE runs SET pause_requested = 1 WHERE id = ?", (run.id,))
    done = await runner.execute(run.id)
    assert done.status is RunStatus.COMPLETED, done.error
    assert _flag(env, run) == 0
