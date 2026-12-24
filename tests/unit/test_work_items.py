"""Work items: records, actions, and statuses derived from their runs.

The built-in ``automated``/``bugfix`` (and retry) workflows are shadowed by small ones in the
test repo, so each test runs in well under a second on the fake engine.
"""

from __future__ import annotations

import asyncio
import textwrap
from pathlib import Path

import pytest

from stedra.access import settings
from stedra.access.models import RepoSettings
from stedra.api.app import Server
from stedra.core import store
from stedra.core.config import Config, DefaultsConfig
from stedra.core.models import Run, RunStatus
from stedra.engines.fake import Script, edit
from stedra.engines.registry import EngineRegistry
from stedra.runner.state import RunFiles
from stedra.workitems import service, status
from stedra.workitems.models import WorkItem
from stedra.workitems.service import WorkItemError
from tests.unit.runner_helpers import Env

QUICK = """
workflow: {id: automated, name: Automated}
inputs:
  spec: {type: string, required: true}
  with_checklist: {type: boolean, default: false}
  skip_clarify: {type: boolean, default: false}
  allowed_tools: {type: string, default: ""}
steps:
  - {id: one, run: "echo one"}
  - {id: two, run: "echo two"}
"""

GATED = """
workflow: {id: automated, name: Automated}
inputs:
  spec: {type: string, required: true}
steps:
  - {id: one, run: "echo one"}
  - id: loop
    type: do-while
    max_iterations: 2
    condition: "true"
    steps:
      - {id: inner-a, run: "echo a"}
      - {id: inner-b, run: "echo b"}
  - {id: review, type: gate, message: "Ship it?", options: [approve, reject]}
  - {id: last, run: "echo last"}
"""

ASKS = """
workflow: {id: automated, name: Automated}
inputs:
  spec: {type: string, required: true}
steps:
  - {id: draft, prompt: draft}
  - {id: ask, type: questions, file: .intention/questions.yml}
"""

SLOW = """
workflow: {id: automated, name: Automated}
inputs:
  spec: {type: string, required: true}
steps:
  - {id: one, run: "[ -f GO ] || sleep 0.4"}
  - {id: two, run: "echo two"}
  - {id: three, run: "echo three"}
"""

UNCONVERGED = """
workflow: {id: automated, name: Automated}
inputs:
  spec: {type: string, required: true}
  allowed_tools: {type: string, default: ""}
steps:
  - {id: implement, run: "echo implement"}
  - {id: converged-check, run: "echo 'unconverged: open tasks remain' >&2; exit 1"}
"""

RETRY = """
workflow: {id: automated-retry, name: Retry}
inputs:
  reasoning: {type: string, default: ""}
  code: {type: string, default: ""}
  allowed_tools: {type: string, default: ""}
steps:
  - {id: converged-check, run: "echo ok"}
"""

BUGFIX = """
workflow: {id: bugfix, name: Bug fix}
inputs:
  report: {type: string, required: true}
  test_command: {type: string, required: true}
  allowed_tools: {type: string, default: ""}
steps:
  - {id: test, run: "echo {{ inputs.test_command }}"}
"""

REPO_ONLY = """
workflow: {id: repo-only, name: Repo only, scope: repo}
steps:
  - {id: noop, run: "true"}
"""

FEATURE_ONLY = """
workflow: {id: feature-only, name: Feature only, scope: feature}
inputs:
  spec: {type: string, required: true}
steps:
  - {id: one, run: "echo feature"}
"""

BUG_ONLY = """
workflow: {id: bug-only, name: Bug only, scope: bug}
inputs:
  report: {type: string, required: true}
steps:
  - {id: one, run: "echo bug"}
"""

BOTH_TYPES = """
workflow: {id: both-types, name: Both types, scope: both}
inputs:
  spec: {type: string, required: true}
steps:
  - {id: one, run: "echo either"}
"""

GAP = {"id": "Q-001", "kind": "gap", "question": "Which roles?", "recommended": "3"}


def _install(env: Env, body: str, wf_id: str = "automated") -> None:
    folder = env.repo_path / ".stedra" / "workflows" / wf_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "workflow.yml").write_text(textwrap.dedent(body))


@pytest.fixture
def server(env: Env) -> Server:
    config = Config(defaults=DefaultsConfig(engine="fake", model="default-model"))
    return Server(env.home, env.db, EngineRegistry({"fake": env.fake}), config)


def _item(env: Env, **fields: object) -> WorkItem:
    values: dict[str, object] = {"type": "feature", "title": "Todo app", "spec": "build todo"}
    values.update(fields)
    return service.create(env.db, env.repo, by="Ana", **values)  # type: ignore[arg-type]


def _fresh(env: Env, item: WorkItem) -> WorkItem:
    found = service.get(env.db, item.id)
    assert found is not None
    return found


async def _settled(server: Server, item: WorkItem) -> Run:
    """Wait for the item's latest run to stop executing here."""
    run_id = item.run_ids[-1]
    task = server.tasks.get(run_id)
    if task is not None:
        await asyncio.wait_for(task, timeout=20)
    run = store.get(server.db, Run, run_id)
    assert run is not None
    return run


async def _started(server: Server, env: Env, **fields: object) -> WorkItem:
    item = await service.start(server, _item(env, **fields), by="Ana")
    await _settled(server, item)
    return _fresh(env, item)


def _status(env: Env, item: WorkItem) -> status.Status:
    return status.derive(env.db, env.home, _fresh(env, item))


# ------------------------------------------------------------------ records


def test_create_assigns_cb_ids(env: Env) -> None:
    first = _item(env)
    second = _item(env, type="bug", title="Crash", spec="it crashes", priority="P0")
    assert (first.id, first.number) == ("CB-1", 1)
    assert (second.id, second.number) == ("CB-2", 2)
    stored = _fresh(env, second)
    assert stored.type == "bug" and stored.priority == "P0"
    assert (stored.start_mode, stored.engine, stored.source) == ("manual", "auto", "manual")
    assert stored.created_by == "Ana" and stored.run_ids == [] and stored.feature_id is None
    view = service.view(env.db, env.home, first)
    assert (view["key"], view["label"]) == ("CB-1", "feat/")
    assert service.view(env.db, env.home, second)["label"] == "fix/"


def test_source_url_round_trips_and_legacy_items_default_to_none(env: Env) -> None:
    imported = _item(
        env,
        source="jira",
        source_key="ENG-1",
        source_url="https://jira.example.test/browse/ENG-1",
    )
    legacy = _item(env, source="jira", source_key="ENG-2")

    assert _fresh(env, imported).source_url == "https://jira.example.test/browse/ENG-1"
    assert _fresh(env, legacy).source_url is None


def test_create_rejects_blank_spec(env: Env) -> None:
    with pytest.raises(ValueError, match="spec"):
        _item(env, spec="   ")
    with pytest.raises(ValueError, match="title"):
        _item(env, title="")
    with pytest.raises(ValueError, match="inputs"):
        _item(env, inputs={"with_skills": True})
    with pytest.raises(ValueError, match="inputs"):
        _item(env, inputs={"with_checklist": "yes"})
    with pytest.raises(ValueError, match="Unknown inputs: skip_clarify"):
        _item(env, inputs={"skip_clarify": True})  # the workflow's, not the work item API's
    with pytest.raises(ValueError, match="Unknown inputs: with_constitution"):
        _item(env, inputs={"with_constitution": True})
    with pytest.raises(ValueError):
        _item(env, priority="P9")
    assert service.items(env.db, env.repo.id) == []


def test_status_pending_before_start(env: Env) -> None:
    item = _item(env, start_mode="auto")
    got = _status(env, item)
    assert (got.status, got.reason, got.waiting_for, got.run) == ("queued", None, None, None)


def test_status_needs_attention_after_refused_auto_start(env: Env) -> None:
    item = _item(env, start_mode="auto")
    item.start_error = "The Intention Foundation doesn't pass"
    store.update(env.db, item)
    got = _status(env, item)
    assert (got.status, got.reason) == (
        "needs_attention",
        "The Intention Foundation doesn't pass",
    )


async def test_status_started_while_running(env: Env, server: Server) -> None:
    _install(env, SLOW)
    item = await service.start(server, _item(env), by="Ana")
    assert _status(env, item).status == "started"
    run = await _settled(server, item)
    assert run.status is RunStatus.COMPLETED
    assert run.started_by == "Ana"


async def test_status_needs_attention_at_gate(env: Env, server: Server) -> None:
    _install(env, GATED)
    item = await _started(server, env)
    got = _status(env, item)
    assert got.status == "needs_attention"
    assert got.waiting_for == {"kind": "gate", "step_id": "review", "role": "tech_lead"}


async def test_status_needs_attention_at_question(env: Env, server: Server) -> None:
    _install(env, ASKS)
    env.fake.scripts = {"draft": Script(edit(".intention/questions.yml", _questions(GAP)))}
    item = await _started(server, env)
    got = _status(env, item)
    assert got.status == "needs_attention", got.run and got.run.error
    assert got.waiting_for == {"kind": "question", "step_id": "ask", "role": "member"}


def _questions(*items: dict[str, object]) -> str:
    import yaml

    return yaml.safe_dump({"questions": list(items)}, sort_keys=False)


async def test_status_stopped_after_pause(env: Env, server: Server) -> None:
    _install(env, SLOW)
    item = await service.start(server, _item(env), by="Ana")
    service.pause(server, item, "Bea")
    await _settled(server, item)
    got = _status(env, item)
    assert (got.status, got.reason) == ("stopped", "paused by Bea")
    assert got.run is not None and got.run.status is RunStatus.PAUSED

    resumed = await service.resume(server, _fresh(env, item), "Bea")
    run = await _settled(server, resumed)
    assert run.status is RunStatus.COMPLETED, run.error
    assert _status(env, item).status == "completed"
    assert len(_fresh(env, item).run_ids) == 1


async def test_status_stopped_after_abort_with_reason(env: Env, server: Server) -> None:
    _install(env, GATED)
    item = await _started(server, env)
    with pytest.raises(ValueError, match="reason"):
        service.abort(server, item, "Bea", "  ")
    service.abort(server, item, "Bea", "not needed any more")
    got = _status(env, item)
    assert (got.status, got.reason) == ("stopped", "not needed any more")
    stored = _fresh(env, item)
    assert (stored.aborted_by, stored.abort_reason) == ("Bea", "not needed any more")
    restarted = await service.retry(server, stored, "Bea")  # an abort can be started again
    assert len(restarted.run_ids) == 2
    assert (restarted.aborted_by, restarted.abort_reason) == (None, None)
    assert _fresh(env, item).abort_reason is None
    service.abort(server, _fresh(env, item), "Bea", "again")  # leave nothing running


async def test_status_completed(env: Env, server: Server) -> None:
    _install(env, QUICK)
    item = await _started(server, env, inputs={"with_checklist": True})
    got = _status(env, item)
    assert (got.status, got.reason, got.waiting_for) == ("completed", None, None)
    assert got.run is not None
    assert got.run.inputs["with_checklist"] is True and got.run.inputs["skip_clarify"] is False
    assert got.run.inputs["spec"] == "build todo"
    view = service.view(env.db, env.home, item)
    assert view["status"] == "completed"
    assert view["branch"] is not None and view["branch"].startswith("001-")
    assert set(view["diff"]) == {"files", "added", "removed"}
    assert isinstance(view["cost_usd"], float)


async def test_completed_feature_view_uses_latest_successful_run_review_scores(
    env: Env, server: Server
) -> None:
    _install(env, QUICK)
    item = await _started(server, env)
    first_run = store.get(env.db, Run, item.run_ids[0])
    assert first_run is not None
    env.files(first_run).write_review_scores({"code_quality": 71})

    newer_completed = Run(
        id="run_newer_completed",
        repo_id=env.repo.id,
        feature_id=item.feature_id,
        workflow_id="automated",
        workflow_version="1",
        status=RunStatus.COMPLETED,
    )
    store.insert(env.db, newer_completed)
    RunFiles(env.home.run_dir(newer_completed.id)).write_review_scores(
        {"code_quality": 88, "overall_risk": 19}
    )
    newer_running = Run(
        id="run_newer_running",
        repo_id=env.repo.id,
        feature_id=item.feature_id,
        workflow_id="automated",
        workflow_version="1",
        status=RunStatus.RUNNING,
    )
    store.insert(env.db, newer_running)
    item.run_ids.extend([newer_completed.id, newer_running.id])
    item.manually_completed = True
    store.update(env.db, item)

    assert service.view(env.db, env.home, _fresh(env, item))["review_scores"] == {
        "code_quality": 88,
        "overall_risk": 19,
    }


async def test_review_scores_are_absent_for_completed_bug_and_missing_sidecar(
    env: Env, server: Server
) -> None:
    _install(env, QUICK)
    feature = await _started(server, env)
    assert service.view(env.db, env.home, feature)["review_scores"] is None

    bug = _item(env, type="bug", title="Crash", spec="it crashes")
    bug.manually_completed = True
    store.update(env.db, bug)
    assert service.view(env.db, env.home, _fresh(env, bug))["review_scores"] is None


async def test_status_buggy_after_unconverged(env: Env, server: Server) -> None:
    _install(env, UNCONVERGED)
    item = await _started(server, env)
    got = _status(env, item)
    assert got.status == "buggy", got.run and got.run.error
    assert got.reason is not None and "converged-check" in got.reason


async def test_status_buggy_with_open_verification(env: Env, server: Server) -> None:
    _install(
        env,
        """
workflow: {id: automated, name: Automated, verification_check: converged-check}
inputs: {spec: {type: string, required: true}}
steps:
  - id: converged-check
    run: printf '%s\\n' open_tasks '1:- [ ] T027 Verify Safari'
""",
    )
    item = await _started(server, env)
    got = _status(env, item)
    assert got.run is not None and got.run.status is RunStatus.COMPLETED
    assert (got.status, got.reason) == ("buggy", "1 unfinished task(s) in tasks.md.")


async def test_blocked_verification_keeps_tasks_open_and_can_retry(
    env: Env, server: Server
) -> None:
    _install(
        env,
        """
workflow: {id: automated, name: Automated, verification_check: converged-check}
inputs: {spec: {type: string, required: true}}
steps:
  - {id: implement-remaining, prompt: verify}
  - id: converged-check
    run: printf '%s\\n' open_tasks '1:- [ ] T027 Verify Safari'
""",
    )
    _install(env, RETRY, "automated-retry")
    env.fake.scripts = lambda *args: Script(
        [],
        final_text=(
            'STEDRA_VERIFICATION: [{"task_id":"T027","disposition":"blocked",'
            '"reason":"Safari automation is disabled","next_action":"Enable Safari automation"}]'
        ),
    )
    item = await _started(server, env)
    run = await _settled(server, item)
    assert run.status is RunStatus.COMPLETED
    assert run.outputs and run.outputs["verification"]["outcome"] == "buggy"
    shown = service.view(env.db, env.home, _fresh(env, item))
    assert shown["status"] == "blocked"
    assert "Enable Safari automation" in shown["reason"]
    assert shown["verification"]["tasks"][0]["id"] == "T027"

    assert run.outputs is not None
    run.outputs["verification"].pop("blocked")
    store.update(env.db, run)
    assert _status(env, item).status == "blocked"
    assert service.view(env.db, env.home, _fresh(env, item))["verification"]["blocked"]

    retried = await service.retry(server, item, "Bea")
    retry_run = await _settled(server, retried)
    assert retry_run.workflow_id == "automated-retry"
    assert retry_run.feature_id == run.feature_id
    assert _status(env, retried).status == "completed"


async def test_mark_completed_blocked_item_preserves_verification_evidence(
    env: Env, server: Server
) -> None:
    _install(
        env,
        """
workflow: {id: automated, name: Automated, verification_check: converged-check}
inputs: {spec: {type: string, required: true}}
steps:
  - {id: implement-remaining, prompt: verify}
  - id: converged-check
    run: printf '%s\\n' open_tasks '1:- [ ] T027 Verify Safari'
""",
    )
    env.fake.scripts = lambda *args: Script(
        [],
        final_text=(
            'STEDRA_VERIFICATION: [{"task_id":"T027","disposition":"blocked",'
            '"reason":"Safari automation is disabled","next_action":"Enable Safari automation"}]'
        ),
    )
    item = await _started(server, env)
    run = await _settled(server, item)
    assert _status(env, item).status == "blocked"
    original_verification = run.outputs["verification"].copy()  # type: ignore[index]

    completed = service.mark_completed(server, item)

    assert _status(env, completed).status == "completed"
    assert completed.manually_completed is True
    assert completed.run_ids == item.run_ids
    assert run.outputs["verification"] == original_verification  # type: ignore[index]
    assert _fresh(env, item).manually_completed is True


async def test_mark_completed_refuses_nonblocked_and_stale_items(env: Env, server: Server) -> None:
    pending = _item(env)
    assert pending.manually_completed is False
    with pytest.raises(WorkItemError):
        service.mark_completed(server, pending)

    _install(
        env,
        """
workflow: {id: automated, name: Automated, verification_check: converged-check}
inputs: {spec: {type: string, required: true}}
steps:
  - {id: implement-remaining, prompt: verify}
  - id: converged-check
    run: printf '%s\\n' open_tasks '1:- [ ] T027 Verify Safari'
""",
    )
    env.fake.scripts = lambda *args: Script(
        [],
        final_text=(
            'STEDRA_VERIFICATION: [{"task_id":"T027","disposition":"blocked",'
            '"reason":"Safari automation is disabled","next_action":"Enable Safari automation"}]'
        ),
    )
    blocked = await _started(server, env)
    run = await _settled(server, blocked)
    assert _status(env, blocked).status == "blocked"

    assert run.outputs is not None
    run.outputs["verification"]["outcome"] = "verified"
    store.update(env.db, run)
    with pytest.raises(WorkItemError):
        service.mark_completed(server, blocked)
    assert _fresh(env, blocked).manually_completed is False


async def test_status_needs_attention_after_restart(env: Env, server: Server) -> None:
    _install(env, SLOW.replace("sleep 0.4", "sleep 30"))
    item = await service.start(server, _item(env), by="Ana")
    for _ in range(200):
        if env.exec_of(store.get(env.db, Run, item.run_ids[0]), "one"):  # type: ignore[arg-type]
            break
        await asyncio.sleep(0.02)
    await server.shutdown()  # cancels the run and marks it failed, as a restart does
    got = _status(env, item)
    assert (got.status, got.reason) == ("needs_attention", "interrupted by a server restart")


# -------------------------------------------------------------------- retry


async def test_retry_buggy_starts_retry_workflow(env: Env, server: Server) -> None:
    _install(env, UNCONVERGED)
    _install(env, RETRY, "automated-retry")
    settings.save_repo_settings(
        env.db, RepoSettings(repo_id=env.repo.id, allowed_tools="Bash(npm test)")
    )
    item = await _started(server, env)
    first = store.get(env.db, Run, item.run_ids[0])
    assert first is not None and first.inputs["allowed_tools"] == "Bash(npm test)"

    retried = await service.retry(server, item, "Bea")
    run = await _settled(server, retried)
    assert len(retried.run_ids) == 2 and retried.run_ids[0] == first.id
    assert run.workflow_id == "automated-retry"
    assert run.feature_id == first.feature_id and run.started_by == "Bea"
    assert run.inputs["allowed_tools"] == "Bash(npm test)"
    assert run.status is RunStatus.COMPLETED, run.error
    assert _status(env, retried).status == "completed"


async def test_retry_restart_resumes_same_run(env: Env, server: Server) -> None:
    _install(env, SLOW.replace("sleep 0.4", "sleep 30"))
    item = await service.start(server, _item(env), by="Ana")
    run_id = item.run_ids[0]
    for _ in range(200):
        if env.exec_of(store.get(env.db, Run, run_id), "one"):  # type: ignore[arg-type]
            break
        await asyncio.sleep(0.02)
    await server.shutdown()
    worktree = env.worktree(store.get(env.db, Run, run_id))  # type: ignore[arg-type]
    (worktree / "GO").write_text("")  # the step finishes quickly this time

    retried = await service.retry(server, _fresh(env, item), "Bea")
    run = await _settled(server, retried)
    assert retried.run_ids == [run_id]
    assert run.status is RunStatus.COMPLETED, run.error
    assert _status(env, retried).status == "completed"


async def test_retry_refused_unless_buggy_or_failed(env: Env, server: Server) -> None:
    _install(env, QUICK)
    with pytest.raises(WorkItemError):
        await service.retry(server, _item(env), "Bea")  # pending
    item = await _started(server, env)
    with pytest.raises(WorkItemError):
        await service.retry(server, item, "Bea")  # completed


async def test_bug_without_test_command_refused(env: Env, server: Server) -> None:
    _install(env, BUGFIX, "bugfix")
    item = _item(env, type="bug", title="Crash", spec="it crashes")
    with pytest.raises(WorkItemError, match="Set the repo's test command before starting a bug"):
        await service.start(server, item, by="Ana")
    assert _fresh(env, item).run_ids == []
    assert _status(env, item).status == "pending"

    settings.save_repo_settings(env.db, RepoSettings(repo_id=env.repo.id, test_command="make t"))
    started = await service.start(server, _fresh(env, item), by="Ana")
    run = await _settled(server, started)
    assert run.workflow_id == "bugfix" and run.status is RunStatus.COMPLETED, run.error
    assert (run.inputs["report"], run.inputs["test_command"]) == ("it crashes", "make t")


async def test_start_twice_refused(env: Env, server: Server) -> None:
    _install(env, QUICK)
    item = await _started(server, env)
    with pytest.raises(WorkItemError):
        await service.start(server, item, by="Ana")


async def test_engine_from_item_then_repo(env: Env, server: Server) -> None:
    _install(env, GATED)
    settings.save_repo_settings(env.db, RepoSettings(repo_id=env.repo.id, default_engine="fake"))
    claude = type(env.fake)(name="claude")
    copilot = type(env.fake)(name="copilot")
    server.engines = EngineRegistry({"fake": env.fake, "claude": claude, "copilot": copilot})
    server.config = Config(defaults=DefaultsConfig(engine="copilot", model="default-model"))

    explicit = await service.start(server, _item(env, engine="claude"), by="Ana")
    explicit_run = await _settled(server, explicit)
    assert explicit_run.engine == "claude"

    automatic = await service.start(server, _item(env, engine="auto"), by="Ana")
    automatic_run = await _settled(server, automatic)
    assert automatic_run.engine == "fake"


# ------------------------------------------------------------- edit, view


async def test_edit_only_while_pending(env: Env, server: Server) -> None:
    _install(env, QUICK)
    item = _item(env)
    edited = service.edit(env.db, item, title="Todo app v2", priority="P1")
    assert (edited.title, edited.priority) == ("Todo app v2", "P1")
    assert _fresh(env, item).title == "Todo app v2"
    with pytest.raises(ValueError, match="spec"):
        service.edit(env.db, edited, spec=" ")
    with pytest.raises(ValueError):
        service.edit(env.db, edited, run_ids=["run_x"])

    started = await service.start(server, edited, by="Ana")
    await _settled(server, started)
    with pytest.raises(WorkItemError):
        service.edit(env.db, _fresh(env, item), title="Too late")
    with pytest.raises(WorkItemError):
        service.delete(env.db, _fresh(env, item))

    other = _item(env)
    service.delete(env.db, other)
    assert service.get(env.db, other.id) is None


async def test_progress_counts_top_level_steps(env: Env, server: Server) -> None:
    _install(env, GATED)
    item = _item(env)
    assert service.view(env.db, env.home, item)["progress"] is None
    assert service.view(env.db, env.home, item)["run_status"] is None
    item = await _started(server, env)
    view = service.view(env.db, env.home, item)
    assert view["progress"] == {"step": 3, "of": 4}  # one and loop done; at review
    assert view["run_status"] == "paused"
    assert view["current_step"] == "review"

    runner = server.runner()
    runner.prepare_resume(item.run_ids[0], choice="approve")
    await server.launch(runner, item.run_ids[0])
    await _settled(server, item)
    view = service.view(env.db, env.home, _fresh(env, item))
    assert view["status"] == "completed"
    assert view["run_status"] == "completed"
    assert view["progress"] == {"step": 4, "of": 4}


def test_items_lists_a_repo(env: Env, tmp_path: Path) -> None:
    a, b = _item(env), _item(env)
    assert [i.id for i in service.items(env.db, env.repo.id)] == [a.id, b.id]


async def test_status_buggy_when_check_error_mentions_interrupted(env: Env, server: Server) -> None:
    _install(env, UNCONVERGED)
    item = await _started(server, env)
    run = store.get(env.db, Run, item.run_ids[0])
    assert run is not None and run.status is RunStatus.FAILED
    run.error = "step 'converged-check' failed: the test run was interrupted"
    store.update(env.db, run)
    got = _status(env, item)
    assert (got.status, got.reason) == ("buggy", run.error)


async def test_retry_buggy_right_after_failure(env: Env, server: Server) -> None:
    """Retry as soon as the run shows failed, while its task may still hold the feature lock."""
    _install(env, UNCONVERGED)
    _install(env, RETRY, "automated-retry")
    item = await service.start(server, _item(env), by="Ana")
    run_id = item.run_ids[0]
    for _ in range(20_000):
        run = store.get(env.db, Run, run_id)
        if run is not None and run.status is RunStatus.FAILED:
            break
        await asyncio.sleep(0)
    assert run is not None and run.status is RunStatus.FAILED
    assert server.busy(run_id)  # the failed run's task hasn't returned yet

    retried = await service.retry(server, _fresh(env, item), "Bea")
    again = await _settled(server, retried)
    assert again.workflow_id == "automated-retry" and again.status is RunStatus.COMPLETED


# ------------------------------------------- changes racing a start or retry


def _during_create_run(monkeypatch: pytest.MonkeyPatch, act: object) -> list[str]:
    """Call ``act()`` right after the runner creates a run (before the item records it);
    the ids of the runs created."""
    from stedra.runner.runner import Runner

    created: list[str] = []
    original = Runner.create_run

    def create_run(self: Runner, *args: object, **kwargs: object) -> Run:
        run = original(self, *args, **kwargs)  # type: ignore[arg-type]
        created.append(run.id)
        act()  # type: ignore[operator]
        return run

    monkeypatch.setattr(Runner, "create_run", create_run)
    return created


async def test_stale_edit_after_start_is_refused(env: Env, server: Server) -> None:
    """An edit made from a read taken before the start never drops the started run."""
    _install(env, QUICK)
    stale = _item(env)
    started = await service.start(server, _fresh(env, stale), by="Ana")
    await _settled(server, started)
    with pytest.raises(WorkItemError, match="has started"):
        service.edit(env.db, stale, title="Too late")
    with pytest.raises(WorkItemError, match="has started"):
        service.delete(env.db, stale)
    stored = _fresh(env, stale)
    assert stored.run_ids == started.run_ids and stored.title == "Todo app"


async def test_edit_while_start_creates_run_keeps_both(
    env: Env, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install(env, QUICK)
    item = _item(env)
    _during_create_run(monkeypatch, lambda: service.edit(env.db, _fresh(env, item), priority="P0"))
    started = await service.start(server, item, by="Ana")
    await _settled(server, started)
    stored = _fresh(env, item)
    assert stored.priority == "P0"  # the edit isn't lost
    assert stored.run_ids == started.run_ids and len(stored.run_ids) == 1  # nor the run


async def test_delete_while_start_creates_run_leaves_no_orphan(
    env: Env, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install(env, QUICK)
    item = _item(env)
    created = _during_create_run(monkeypatch, lambda: service.delete(env.db, _fresh(env, item)))
    with pytest.raises(WorkItemError, match="changed while its run was being created"):
        await service.start(server, item, by="Ana")
    assert service.get(env.db, item.id) is None
    (run_id,) = created
    run = store.get(env.db, Run, run_id)
    assert run is not None and run.status is RunStatus.ABORTED  # holds no slot
    assert run_id not in server.tasks


async def test_two_starts_from_one_read_start_one_run(env: Env, server: Server) -> None:
    """The scheduler and a person starting the same item from the same read: one run."""
    _install(env, SLOW)
    item = _item(env)
    first, second = item, _fresh(env, item)
    started = await service.start(server, first, by="Ana")
    with pytest.raises(WorkItemError, match="changed while its run was being created"):
        await service.start(server, second, by="Bea")
    await _settled(server, started)
    stored = _fresh(env, item)
    assert stored.run_ids == started.run_ids and len(stored.run_ids) == 1
    extra = store.select(env.db, Run, "id NOT IN (?)", (stored.run_ids[0],))
    assert [r.status for r in extra] == [RunStatus.ABORTED]


async def test_abort_while_retry_settles_wins(
    env: Env, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An abort that lands while a retry waits for the failed run's task: no retry run."""
    _install(env, UNCONVERGED)
    _install(env, RETRY, "automated-retry")
    item = await _started(server, env)
    assert _status(env, item).status == "buggy"
    original = server.settle

    async def settle(run_id: str) -> None:
        await original(run_id)
        service.abort(server, _fresh(env, item), "Bea", "won't fix")

    monkeypatch.setattr(server, "settle", settle)
    with pytest.raises(WorkItemError, match="stopped now"):
        await service.retry(server, item, "Cy")
    stored = _fresh(env, item)
    assert stored.run_ids == item.run_ids and len(stored.run_ids) == 1
    assert (stored.aborted_by, stored.abort_reason) == ("Bea", "won't fix")
    assert _status(env, item).status == "stopped"


async def test_stale_retry_adds_no_second_run(env: Env, server: Server) -> None:
    """A retry from a stale read (taken before another retry) adds no second retry run."""
    _install(env, UNCONVERGED)
    _install(env, RETRY.replace("echo ok", "echo 'unconverged' >&2; exit 1"), "automated-retry")
    item = await _started(server, env)
    stale = _fresh(env, item)
    retried = await service.retry(server, item, "Bea")
    await _settled(server, retried)
    assert _status(env, retried).status == "buggy"
    with pytest.raises(WorkItemError, match="nothing was retried"):
        await service.retry(server, stale, "Cy")
    assert len(_fresh(env, item).run_ids) == 2


def test_refused_start_never_marks_a_started_item(env: Env) -> None:
    item = _item(env, start_mode="auto")
    service.record_refused_start(env.db, item.id, "nope")
    assert _fresh(env, item).start_error == "nope"
    service.edit(env.db, _fresh(env, item), title="again")  # clears it
    db_item = _fresh(env, item)
    db_item.run_ids = ["run_x"]
    store.update(env.db, db_item)
    service.record_refused_start(env.db, item.id, "late")
    assert _fresh(env, item).start_error is None


# ------------------------------------------------------- workflow per item

CUSTOM = """
workflow: {id: custom, name: Custom}
inputs:
  spec: {type: string, required: true}
steps:
  - {id: only, run: "echo custom"}
"""


def test_workflow_defaults_per_type_and_is_stored(env: Env) -> None:
    feature, bug = _item(env), _item(env, type="bug", title="Crash", spec="it crashes")
    assert (_fresh(env, feature).workflow, _fresh(env, bug).workflow) == ("automated", "bugfix")
    row = env.db.execute("SELECT workflow FROM work_items WHERE id = ?", (bug.id,)).fetchone()
    assert row[0] == "bugfix"
    assert service.view(env.db, env.home, feature)["workflow"] == "automated"
    # a new type takes its default, unless the item had chosen another workflow
    assert service.edit(env.db, _fresh(env, feature), type="bug").workflow == "bugfix"
    _install(env, CUSTOM, "custom")
    chosen = _item(env, workflow="custom")
    assert service.edit(env.db, chosen, type="bug").workflow == "custom"


def test_blank_stored_workflow_reads_as_the_type_default(env: Env) -> None:
    item = _item(env, type="bug", title="Crash", spec="it crashes")
    env.db.execute("UPDATE work_items SET workflow = '' WHERE id = ?", (item.id,))
    assert _fresh(env, item).workflow == "bugfix"


def test_workflow_must_be_a_work_item_workflow(env: Env) -> None:
    _install(env, CUSTOM, "custom")
    assert _item(env, workflow="custom").workflow == "custom"
    assert _item(env, workflow="quick").workflow == "quick"  # a built-in
    for refused in ("nope", "automated-retry", "../x", ""):
        with pytest.raises(ValueError):
            _item(env, workflow=refused)
    item = _item(env)
    _install(env, REPO_ONLY, "repo-only")
    with pytest.raises(ValueError, match="isn't a workflow a work item can run"):
        service.edit(env.db, item, workflow="repo-only")
    assert service.edit(env.db, item, workflow="custom").workflow == "custom"
    assert _fresh(env, item).workflow == "custom"


def test_workflow_must_support_the_work_item_type(env: Env) -> None:
    _install(env, FEATURE_ONLY, "feature-only")
    _install(env, BUG_ONLY, "bug-only")
    assert _item(env, workflow="feature-only").workflow == "feature-only"
    assert _item(env, type="bug", workflow="bug-only").workflow == "bug-only"
    with pytest.raises(ValueError, match="feature"):
        _item(env, workflow="bug-only")
    with pytest.raises(ValueError, match="bug"):
        _item(env, type="bug", workflow="feature-only")

    item = _item(env, workflow="feature-only")
    with pytest.raises(ValueError, match="bug"):
        service.edit(env.db, item, type="bug")


def test_both_scope_supports_features_and_bugs(env: Env) -> None:
    _install(env, BOTH_TYPES, "both-types")

    assert _item(env, workflow="both-types").workflow == "both-types"
    assert _item(env, type="bug", workflow="both-types").workflow == "both-types"


def test_incompatible_saved_project_default_resets_to_type_default(env: Env) -> None:
    _install(env, BUG_ONLY, "bug-only")
    settings.save_repo_settings(
        env.db,
        RepoSettings(repo_id=env.repo.id, feature_workflow="bug-only"),
    )

    assert service.default_workflow(env.db, env.repo.id, "feature") == "automated"
    assert settings.repo_settings(env.db, env.repo.id).feature_workflow == "automated"


async def test_start_refuses_an_incompatible_legacy_item(env: Env, server: Server) -> None:
    _install(env, BUG_ONLY, "bug-only")
    item = _item(env)
    env.db.execute("UPDATE work_items SET workflow = 'bug-only' WHERE id = ?", (item.id,))

    with pytest.raises(WorkItemError, match="feature"):
        await service.start(server, _fresh(env, item), by="Ana")
    assert _fresh(env, item).run_ids == []


def test_is_work_item_workflow_on_the_built_ins() -> None:
    from stedra.workflows import loader

    eligible = {
        listing.id: listing.workflow.definition.workflow.scope
        for listing in loader.list_workflows(None)
        if listing.workflow is not None
        and service.is_work_item_workflow(listing.workflow.definition)
    }
    assert eligible == {
        "automated": "feature",
        "bugfix": "bug",
        "quick": "feature",
        "full-cycle": "feature",
    }


async def test_start_runs_the_items_workflow(env: Env, server: Server) -> None:
    _install(env, CUSTOM, "custom")
    item = await _started(server, env, workflow="custom")
    run = store.get(env.db, Run, item.run_ids[0])
    assert run is not None and run.workflow_id == "custom"
    assert run.inputs["spec"] == "build todo" and run.status is RunStatus.COMPLETED


async def test_old_switches_on_a_stored_item_are_dropped(env: Env, server: Server) -> None:
    _install(env, QUICK)
    item = _item(env, inputs={"with_checklist": True})
    raw = '{"skip_clarify": true, "with_constitution": true, "with_checklist": true}'
    env.db.execute("UPDATE work_items SET inputs_json = ? WHERE id = ?", (raw, item.id))
    stored = _fresh(env, item)
    assert stored.inputs == {"with_checklist": True}
    service.edit(env.db, stored, title="still editable")
    started = await service.start(server, _fresh(env, item), by="Ana")
    run = await _settled(server, started)
    assert run.status is RunStatus.COMPLETED, run.error
    assert run.inputs["skip_clarify"] is False  # the workflow's default, not the old switch


async def test_retry_without_a_retry_workflow_runs_the_workflow_again(
    env: Env, server: Server
) -> None:
    _install(env, UNCONVERGED.replace("id: automated, name: Automated", "id: custom, name: C"),
             "custom")  # fmt: skip
    item = await _started(server, env, workflow="custom")
    assert _status(env, item).status == "buggy"
    first = store.get(env.db, Run, item.run_ids[0])
    _install(env, CUSTOM, "custom")  # converges this time
    retried = await service.retry(server, item, "Bea")
    run = await _settled(server, retried)
    assert run.workflow_id == "custom" and run.feature_id == first.feature_id  # type: ignore[union-attr]
    assert run.inputs["spec"] == "build todo" and run.started_by == "Bea"
    assert _status(env, retried).status == "completed"


async def test_retry_uses_the_workflows_own_retry(env: Env, server: Server) -> None:
    _install(env, UNCONVERGED.replace("id: automated, name: Automated", "id: custom, name: C"),
             "custom")  # fmt: skip
    _install(env, RETRY.replace("id: automated-retry", "id: custom-retry"), "custom-retry")
    item = await _started(server, env, workflow="custom")
    retried = await service.retry(server, item, "Bea")
    run = await _settled(server, retried)
    assert run.workflow_id == "custom-retry" and run.status is RunStatus.COMPLETED, run.error
