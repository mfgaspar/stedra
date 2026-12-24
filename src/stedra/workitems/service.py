"""Work item actions: create, edit, delete, start, pause, resume, retry, abort, and the view.

Actions that run something take the API's :class:`~stedra.api.app.Server` through
:class:`Host`, so the run executes in the server process like any run started there.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol

from pydantic import ValidationError

from stedra.access import settings
from stedra.access.models import RepoSettings
from stedra.core import store
from stedra.core.config import Config
from stedra.core.db import Database, format_ts, utcnow
from stedra.core.home import Home
from stedra.core.models import ExecStatus, Feature, Repo, Run, RunStatus, StepExec
from stedra.runner.runner import Runner
from stedra.runner.state import RunFiles
from stedra.tracking import aggregate
from stedra.workflows import loader
from stedra.workflows.inputs import build_description_inputs
from stedra.workflows.loader import LoadedWorkflow, WorkflowError
from stedra.workflows.schema import Workflow
from stedra.workflows.verification import run_verification_report
from stedra.workitems import samples, status
from stedra.workitems.models import INPUTS, WORKFLOWS, WorkItem

NO_TEST_COMMAND = "Set the repo's test command before starting a bug"
RETRY_SUFFIX = "-retry"  # <workflow>-retry: what retrying an unverified item runs
# run inputs a repo's settings own (a Superuser sets them): what runs, with which tools
REPO_OWNED_INPUTS = frozenset({"test_command", "allowed_tools"})
EDITABLE = frozenset(
    {
        "type", "title", "spec", "priority", "start_mode", "engine", "workflow", "inputs",
        "source_key",
    }
)  # fmt: skip


class WorkItemError(Exception):
    """The action doesn't fit the item's status (the API answers 409)."""


class Host(Protocol):
    """What the actions need from the server."""

    db: Database
    home: Home
    config: Config

    def runner(self) -> Runner: ...

    async def launch(self, runner: Runner, run_id: str) -> None: ...

    async def settle(self, run_id: str) -> None: ...


# ------------------------------------------------------------------ records


def get(db: Database, item_id: str) -> WorkItem | None:
    return store.get(db, WorkItem, item_id)


def for_run(db: Database, run_id: str) -> WorkItem | None:
    """The work item one of whose runs is ``run_id``."""
    found = store.select(
        db,
        WorkItem,
        "id IN (SELECT w.id FROM work_items AS w, json_each(w.run_ids_json) AS j"
        " WHERE j.value = ?)",
        (run_id,),
    )
    return found[0] if found else None


def items(db: Database, repo_id: str) -> list[WorkItem]:
    """A repo's work items, oldest first."""
    return store.select(db, WorkItem, "repo_id = ?", (repo_id,), "number")


def is_work_item_workflow(definition: Workflow) -> bool:
    """Whether a work item can run ``definition``: a feature-execution workflow with a required
    string input, not a ``-retry`` workflow."""
    if definition.id.endswith(RETRY_SUFFIX) or definition.workflow.execution_scope != "feature":
        return False
    return any(spec.required and spec.type.value == "string" for spec in definition.inputs.values())


def supports_work_item_type(definition: Workflow, item_type: str) -> bool:
    scope = definition.workflow.scope
    return is_work_item_workflow(definition) and (scope == "both" or scope == item_type)


def default_workflow(db: Database, repo_id: str, type: str) -> str:
    """The workflow a new item of ``type`` runs in the repo: its project setting."""
    repo = store.get(db, Repo, repo_id)
    if repo is None:
        raise ValueError(f"Unknown repo {repo_id!r}")
    chosen = normalize_workflow_defaults(db, repo)
    return (chosen.bug_workflow if type == "bug" else chosen.feature_workflow) or WORKFLOWS[type]


def normalize_workflow_defaults(db: Database, repo: Repo) -> RepoSettings:
    """Reset saved Feature/Bug defaults that no longer support their work-item type."""
    chosen = settings.repo_settings(db, repo.id)
    updates: dict[str, str] = {}
    for item_type, field in (
        ("feature", "feature_workflow"),
        ("bug", "bug_workflow"),
    ):
        workflow_id = getattr(chosen, field)
        try:
            check_workflow(repo, workflow_id, item_type)
        except ValueError:
            fallback = WORKFLOWS[item_type]
            check_workflow(repo, fallback, item_type)
            updates[field] = fallback
    if not updates:
        return chosen
    normalized = chosen.model_copy(update=updates)
    settings.save_repo_settings(db, normalized)
    return normalized


def check_workflow(repo: Repo, workflow_id: str, item_type: str | None = None) -> None:
    """ValueError unless ``workflow_id`` can run a work item of ``item_type`` in ``repo``."""
    if not workflow_id or "/" in workflow_id or workflow_id.startswith("."):
        raise ValueError(f"{workflow_id!r} is not a workflow id")
    try:
        loaded = loader.find(workflow_id, Path(repo.path))
    except WorkflowError as exc:
        raise ValueError(str(exc)) from None
    if loaded is None:
        raise ValueError(f"No workflow {workflow_id!r} in {repo.name}")
    if not is_work_item_workflow(loaded.definition):
        raise ValueError(f"{workflow_id!r} isn't a workflow a work item can run")
    if item_type is not None and not supports_work_item_type(loaded.definition, item_type):
        raise ValueError(f"{workflow_id!r} isn't available for {item_type} work items")


def _validated(data: dict[str, Any]) -> WorkItem:
    for name in ("title", "spec"):
        value = data.get(name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"A work item's {name} can't be empty")
    inputs = data.get("inputs") or {}
    if not isinstance(inputs, dict):
        raise ValueError("inputs must be an object")
    unknown = sorted(set(inputs) - INPUTS)
    if unknown:
        raise ValueError(
            f"Unknown inputs: {', '.join(unknown)} (allowed: {', '.join(sorted(INPUTS))})"
        )
    wrong = sorted(k for k, v in inputs.items() if not isinstance(v, bool))
    if wrong:
        raise ValueError(f"inputs {', '.join(wrong)} must be true or false")
    try:
        return WorkItem.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
        raise ValueError(f"Invalid work item: {problems}") from None


def create(
    db: Database,
    repo: Repo,
    *,
    by: str,
    type: str,
    title: str,
    spec: str,
    priority: str = "P2",
    start_mode: str = "manual",
    queued: bool | None = None,
    engine: str = "auto",
    workflow: str | None = None,
    inputs: dict[str, Any] | None = None,
    source: str = "manual",
    source_integration_id: str | None = None,
    source_key: str | None = None,
    source_url: str | None = None,
) -> WorkItem:
    """Add a work item (``CB-<n>``) to ``repo``. ``workflow`` defaults to the project's
    workflow for the type (out of the box ``automated`` for a feature, ``bugfix`` for a bug)."""
    data: dict[str, Any] = {
        "id": "CB-0",
        "number": 0,
        "repo_id": repo.id,
        "type": type,
        "title": title,
        "spec": spec,
        "priority": priority,
        "start_mode": start_mode,
        "queued": start_mode == "auto" if queued is None else queued,
        "engine": engine,
        "workflow": workflow or default_workflow(db, repo.id, type),
        "inputs": dict(inputs or {}),
        "source": source,
        "source_integration_id": source_integration_id,
        "source_key": source_key,
        "source_url": source_url,
        "created_by": by,
    }
    _validated(data)  # before the number is taken
    check_workflow(repo, workflow if workflow is not None else data["workflow"], type)
    n = settings.next_item_number(db)
    item = _validated({**data, "id": f"CB-{n}", "number": n})
    item.updated_at = item.created_at
    return store.insert(db, item)


def _check_not_started(item: WorkItem, action: str) -> None:
    if item.archived:
        raise WorkItemError(f"{item.id} is archived; unarchive it before it can be {action}")
    if item.run_ids:
        raise WorkItemError(f"{item.id} has started; only a pending item can be {action}")


def archive(db: Database, home: Home, item: WorkItem) -> WorkItem:
    """Set aside a pending or stopped item without changing its run or derived status."""
    current = get(db, item.id)
    if current is None:
        raise WorkItemError(f"{item.id} was deleted")
    if current.archived:
        raise WorkItemError(f"{item.id} is already archived")
    if status.derive(db, home, current).status not in ("pending", "queued", "stopped"):
        raise WorkItemError(f"{item.id} must be pending or stopped to archive")
    if not _write(
        db, item.id, {"archived": 1, "updated_at": format_ts(utcnow())}, run_ids=current.run_ids
    ):
        raise WorkItemError(f"{item.id} changed while archiving")
    current.archived = True
    return current


def mark_completed(server: Host, item: WorkItem) -> WorkItem:
    """Manually close a blocked item without changing its run or verification evidence."""
    current = get(server.db, item.id)
    if current is None:
        raise WorkItemError(f"{item.id} was deleted")
    if status.derive(server.db, server.home, current).status != "blocked":
        raise WorkItemError(f"{item.id} is no longer blocked")
    if not _write(
        server.db,
        item.id,
        {"manually_completed": 1, "updated_at": format_ts(utcnow())},
        run_ids=current.run_ids,
    ):
        raise WorkItemError(f"{item.id} changed while marking it completed")
    current.manually_completed = True
    current.updated_at = utcnow()
    return current


def unarchive(db: Database, item: WorkItem) -> WorkItem:
    current = get(db, item.id)
    if current is None:
        raise WorkItemError(f"{item.id} was deleted")
    if not current.archived:
        raise WorkItemError(f"{item.id} is not archived")
    if not _write(
        db, item.id, {"archived": 0, "updated_at": format_ts(utcnow())}, run_ids=current.run_ids
    ):
        raise WorkItemError(f"{item.id} changed while unarchiving")
    current.archived = False
    return current


def remove_from_queue(db: Database, item: WorkItem) -> WorkItem:
    """Keep an unstarted queued item, but prevent its automatic start."""
    current = get(db, item.id)
    if current is None:
        raise WorkItemError(f"{item.id} was deleted")
    if current.archived or not current.queued or current.run_ids or current.start_error:
        raise WorkItemError(f"{item.id} is not an active queued item")
    changed = db.execute(
        f"UPDATE {WorkItem.TABLE} SET queued = 0, start_mode = 'manual', updated_at = ? "
        "WHERE id = ? AND queued = 1 AND archived = 0 AND run_ids_json = '[]' "
        "AND start_error IS NULL",
        (format_ts(utcnow()), item.id),
    )
    if changed.rowcount != 1:
        raise WorkItemError(f"{item.id} changed while removing it from the queue")
    current.queued = False
    current.start_mode = "manual"
    return current


def _write(
    db: Database, item_id: str, values: dict[str, Any], *, run_ids: list[str] | None = None
) -> bool:
    """Set some of the item's columns, only while its run ids are still ``run_ids`` (when
    given): a write from a stale read never undoes a start, a retry or another change.
    Whether the row was written."""
    sets = ", ".join(f"{col} = ?" for col in values)
    sql = f"UPDATE {WorkItem.TABLE} SET {sets} WHERE id = ?"
    params: list[Any] = [*values.values(), item_id]
    if run_ids is not None:
        sql += " AND run_ids_json = ?"
        params.append(json.dumps(run_ids))
    return db.execute(sql, params).rowcount == 1


def _refused(db: Database, item: WorkItem, action: str) -> WorkItemError:
    """Why a conditional write to the item touched no row."""
    if get(db, item.id) is None:
        return WorkItemError(f"{item.id} was deleted")
    return WorkItemError(f"{item.id} has started; only a pending item can be {action}")


def edit(db: Database, item: WorkItem, **fields: Any) -> WorkItem:
    """Change a work item that hasn't started. Clears a refused auto start's reason. A new
    type whose item ran its old type's default workflow (the project's) takes the new
    type's default."""
    unknown = sorted(set(fields) - EDITABLE)
    if unknown:
        raise ValueError(f"Can't edit {', '.join(unknown)} on a work item")
    _check_not_started(item, "edited")
    data = {**item.model_dump(), **fields, "start_error": None, "updated_at": utcnow()}
    new_type = fields.get("type", item.type)
    if (
        "workflow" not in fields
        and new_type != item.type
        and item.workflow == default_workflow(db, item.repo_id, item.type)
    ):
        data["workflow"] = default_workflow(db, item.repo_id, new_type)
    edited = _validated(data)
    if "workflow" in fields or "type" in fields:
        check_workflow(_repo(db, item), edited.workflow, edited.type)
    row = edited.to_row()
    columns = [f"{name}_json" if name in WorkItem.JSON_FIELDS else name for name in EDITABLE]
    values = {col: row[col] for col in sorted(columns)}
    values.update(start_error=None, updated_at=row["updated_at"])
    if not _write(db, item.id, values, run_ids=[]):
        raise _refused(db, item, "edited")
    return edited


def delete(db: Database, item: WorkItem) -> None:
    _check_not_started(item, "deleted")
    cur = db.execute(
        f"DELETE FROM {WorkItem.TABLE} WHERE id = ? AND run_ids_json = ?", (item.id, "[]")
    )
    if cur.rowcount != 1:
        raise _refused(db, item, "deleted")


def record_refused_start(db: Database, item_id: str, reason: str) -> None:
    """The reason the scheduler couldn't start a pending item (it then needs attention)."""
    _write(db, item_id, {"start_error": reason, "updated_at": format_ts(utcnow())}, run_ids=[])


def _add_run(db: Database, runner: Runner, item: WorkItem, run: Run) -> None:
    """Append a just-created run to the item, unless the item changed since it was read
    (started, retried or deleted meanwhile): then the run is aborted and nothing starts."""
    run_ids = [*item.run_ids, run.id]
    values: dict[str, Any] = {
        "run_ids_json": json.dumps(run_ids),
        "updated_at": format_ts(utcnow()),
    }
    if not item.run_ids:
        values.update(feature_id=run.feature_id, start_error=None)
    if not _write(db, item.id, values, run_ids=item.run_ids):
        runner.request_abort(run.id)
        raise WorkItemError(f"{item.id} changed while its run was being created; try again")
    if not item.run_ids:
        item.feature_id = run.feature_id
        item.start_error = None
    item.run_ids = run_ids


def _reread(db: Database, item: WorkItem) -> WorkItem:
    fresh = get(db, item.id)
    if fresh is None:
        raise WorkItemError(f"{item.id} was deleted")
    return fresh


# ------------------------------------------------------------------ actions


def _repo(db: Database, item: WorkItem) -> Repo:
    repo = store.get(db, Repo, item.repo_id)
    if repo is None:
        raise WorkItemError(f"{item.id}'s repo is gone")
    return repo


def _engine(item: WorkItem, repo_settings: RepoSettings) -> str | None:
    """The item's engine, else the repo's default; ``auto`` is the server default."""
    name = item.engine if item.engine != "auto" else repo_settings.default_engine
    return None if name in ("", "auto") else name


def _repo_inputs(definition: Workflow, repo_settings: RepoSettings) -> dict[str, Any]:
    """The inputs a run of ``definition`` takes from the repo's settings."""
    inputs: dict[str, Any] = {}
    if "test_command" in definition.inputs:
        if not repo_settings.test_command:
            raise WorkItemError(NO_TEST_COMMAND)
        inputs["test_command"] = repo_settings.test_command
    if "allowed_tools" in definition.inputs and repo_settings.allowed_tools:
        inputs["allowed_tools"] = repo_settings.allowed_tools
    return inputs


def resume_inputs(db: Database, item: WorkItem, inputs: dict[str, Any]) -> dict[str, Any]:
    """New inputs for resuming one of the item's runs: those the repo's settings own take
    the settings' values, whatever was given."""
    repo_settings = settings.repo_settings(db, item.repo_id)
    owned = {
        "test_command": repo_settings.test_command,
        "allowed_tools": repo_settings.allowed_tools,
    }
    kept = {k: v for k, v in inputs.items() if k not in REPO_OWNED_INPUTS}
    kept.update({k: v for k, v in owned.items() if k in inputs and v})
    return kept


def _spec_inputs(
    item: WorkItem, definition: Workflow, repo_settings: RepoSettings
) -> dict[str, Any]:
    """A run's inputs for the item: its spec, its switches the workflow declares and the
    inputs the repo's settings own."""
    given: dict[str, Any] = {k: v for k, v in item.inputs.items() if k in definition.inputs}
    given.update(_repo_inputs(definition, repo_settings))
    return build_description_inputs(definition, item.spec, given)


async def start(server: Host, item: WorkItem, *, by: str) -> WorkItem:
    """Start the item's workflow (by default ``automated`` for a feature, ``bugfix`` for a
    bug) on a new feature. A refusal (``RunError``, ``WorkItemError``) changes nothing."""
    if item.archived:
        raise WorkItemError(f"{item.id} is archived; unarchive it before starting")
    if item.run_ids:
        raise WorkItemError(f"{item.id} has already started")
    db = server.db
    repo = _repo(db, item)
    try:
        check_workflow(repo, item.workflow, item.type)
    except ValueError as exc:
        raise WorkItemError(str(exc)) from exc
    repo_settings = settings.repo_settings(db, repo.id)
    loaded = loader.resolve(item.workflow, Path(repo.path))
    inputs = _spec_inputs(item, loaded.definition, repo_settings)
    runner = server.runner()
    # no await from the read of ``item`` until its run is recorded on it
    run = runner.create_run(
        repo, loaded, inputs, started_by=by, engine=_engine(item, repo_settings)
    )
    _add_run(db, runner, item, run)
    await server.launch(runner, run.id)
    return item


def _latest(db: Database, item: WorkItem) -> Run:
    run = status.latest_run(db, item)
    if run is None:
        raise WorkItemError(f"{item.id} hasn't started")
    return run


def pause(server: Host, item: WorkItem, by: str) -> WorkItem:
    """Pause the item's run at the end of the step it is in."""
    run = _latest(server.db, item)
    if run.status not in (RunStatus.CREATED, RunStatus.RUNNING):
        raise WorkItemError(f"{item.id}'s run is {run.status.value}; only a started item pauses")
    server.runner().request_pause(run.id, by)
    return item


async def resume(server: Host, item: WorkItem, by: str) -> WorkItem:
    """Continue a run a person paused, from its next step."""
    if item.archived:
        raise WorkItemError(f"{item.id} is archived; unarchive it before resuming")
    run = _latest(server.db, item)
    if run.status is not RunStatus.PAUSED or status.paused_by(server.home, run) is None:
        raise WorkItemError(f"{item.id} isn't paused by a person; only a paused item resumes")
    return await _continue(server, item, run.id, by)


async def _continue(server: Host, item: WorkItem, run_id: str, by: str) -> WorkItem:
    await server.settle(run_id)  # its task may not have returned yet
    fresh = _reread(server.db, item)  # a person may have acted meanwhile
    if fresh.latest_run_id != run_id:
        raise WorkItemError(f"{item.id} has a newer run; nothing was resumed")
    runner = server.runner()
    runner.prepare_resume(run_id)  # refuses a run aborted meanwhile
    await server.launch(runner, run_id)
    return fresh


async def retry(server: Host, item: WorkItem, by: str) -> WorkItem:
    """Buggy or blocked: start a fresh ``<workflow>-retry`` run on the same feature
    (or rerun the original workflow). Other failures resume at the failed step."""
    db = server.db
    found = status.derive(db, server.home, item)
    run = found.run
    if found.status in ("buggy", "blocked") and run is not None:
        return await _retry_run(server, item, run, by)
    if found.status == "needs_attention" and run is not None and run.status is RunStatus.FAILED:
        return await _continue(server, item, run.id, by)
    if found.status == "stopped" and run is not None and run.status is RunStatus.ABORTED:
        return await _retry_run(server, item, run, by)  # a person aborted it: start it again
    raise WorkItemError(
        f"{item.id} is {found.status}; only buggy, blocked, aborted, or failed items can be retried"
    )


async def _retry_run(server: Host, item: WorkItem, failed: Run, by: str) -> WorkItem:
    db = server.db
    repo = _repo(db, item)
    feature = store.get(db, Feature, failed.feature_id) if failed.feature_id else None
    if feature is None:
        raise WorkItemError(f"{item.id}'s feature is gone")
    repo_settings = settings.repo_settings(db, repo.id)
    aborted = failed.status is RunStatus.ABORTED
    if aborted:  # start the item's own workflow again, not a bug-retry one
        loaded = loader.resolve(item.workflow, Path(repo.path))
        inputs = _spec_inputs(item, loaded.definition, repo_settings)
    else:
        loaded, inputs = _retry_workflow(item, Path(repo.path), repo_settings)
    await server.settle(failed.id)  # its task may still hold the feature lock
    item = _reread(db, item)  # a person may have acted meanwhile (an abort, a retry)
    now = status.derive(db, server.home, item)
    allowed = ("stopped",) if aborted else ("buggy", "blocked")
    if now.status not in allowed or item.latest_run_id != failed.id:
        raise WorkItemError(f"{item.id} is {now.status} now; nothing was retried")
    runner = server.runner()
    # no await from the read of ``item`` until the new run is recorded on it
    run = runner.create_run(
        repo,
        loaded,
        inputs,
        feature=feature.name,
        started_by=by,
        engine=_engine(item, repo_settings),
    )
    _add_run(db, runner, item, run)
    if aborted:  # the abort is over: the item no longer shows who stopped it
        item.abort_reason = item.aborted_by = None
        _write(db, item.id, {"abort_reason": None, "aborted_by": None})
    await server.launch(runner, run.id)
    return item


def _retry_workflow(
    item: WorkItem, root: Path, repo_settings: RepoSettings
) -> tuple[LoadedWorkflow, dict[str, Any]]:
    """What retrying a buggy item runs, and its inputs."""
    found = loader.find(f"{item.workflow}{RETRY_SUFFIX}", root)
    if found is not None:
        return found, _repo_inputs(found.definition, repo_settings)
    loaded = loader.resolve(item.workflow, root)
    return loaded, _spec_inputs(item, loaded.definition, repo_settings)


def abort(server: Host, item: WorkItem, by: str, reason: str) -> WorkItem:
    """Abort the item's run; the item shows who aborted it and why."""
    if not reason or not reason.strip():
        raise ValueError("Aborting needs a reason")
    run = _latest(server.db, item)
    if run.status in (RunStatus.COMPLETED, RunStatus.ABORTED):
        raise WorkItemError(f"{item.id}'s run is {run.status.value}; nothing to abort")
    server.runner().request_abort(run.id)
    item.abort_reason = reason.strip()
    item.aborted_by = by
    item.updated_at = utcnow()
    values = {"abort_reason": item.abort_reason, "aborted_by": by}
    if not _write(server.db, item.id, {**values, "updated_at": format_ts(item.updated_at)}):
        raise WorkItemError(f"{item.id} was deleted")
    return item


# --------------------------------------------------------------------- view


def _progress(db: Database, home: Home, run: Run) -> dict[str, int] | None:
    """Step n of N, counting the top-level steps of the run's workflow."""
    files = RunFiles(home.run_dir(run.id))
    if not files.definition.exists():
        return None
    definition = loader.parse_workflow(files.definition.read_text(), str(files.definition))
    ids = {step.id for step in definition.steps}
    total = len(definition.steps)
    if run.status is RunStatus.COMPLETED:
        return {"step": total, "of": total}
    done = {
        row.step_id
        for row in store.select(
            db,
            StepExec,
            "run_id = ? AND parent_exec_id IS NULL AND status IN (?, ?)",
            (run.id, ExecStatus.COMPLETED.value, ExecStatus.SKIPPED.value),
        )
        if row.step_id in ids
    }
    return {"step": min(len(done) + 1, total), "of": total}


def view(db: Database, home: Home, item: WorkItem, *, sample_data: bool = False) -> dict[str, Any]:
    """The item as the API shows it: its fields, status, its latest run's status, branch,
    progress, cost and diff; with ``sample_data``, a completed item's sample test matrix."""
    found = status.derive(db, home, item)
    run = found.run
    review_scores = None
    if found.status == "completed" and item.type == "feature":
        for run_id in reversed(item.run_ids):
            candidate = store.get(db, Run, run_id)
            if candidate is not None and candidate.status is RunStatus.COMPLETED:
                review_scores = RunFiles(home.run_dir(candidate.id)).read_review_scores()
                break
    feature = store.get(db, Feature, item.feature_id) if item.feature_id else None
    totals = [aggregate.grand_total(db, run_id=run_id) for run_id in item.run_ids]
    scored = sample_data and found.status == "completed"
    extra = {"scores": samples.scores(item.id)} if scored else {}
    return {
        **item.model_dump(mode="json"),
        "key": item.id,
        "label": item.label,
        "status": found.status,
        "reason": found.reason,
        "verification": run_verification_report(db, run) if run else None,
        "review_scores": review_scores,
        "waiting_for": found.waiting_for,
        "run_id": item.latest_run_id,
        "run_status": run.status.value if run else None,
        "branch": feature.branch if feature else None,
        "current_step": run.current_step_id if run else None,
        "progress": _progress(db, home, run) if run else None,
        "cost_usd": float(sum(t.cost_usd for t in totals)),
        "diff": {
            "files": sum(t.files_changed for t in totals),
            "added": sum(t.lines_added for t in totals),
            "removed": sum(t.lines_removed for t in totals),
        },
        **extra,
    }
