"""A work item's status, derived from the item and its latest run unless manually completed.

| Status            | When                                                                |
|-------------------|---------------------------------------------------------------------|
| ``pending``         | not started, outside the queue                                    |
| ``queued``          | not started, in the queue                                         |
| ``started``         | run created or running                                            |
| ``needs_attention`` | run waits for a person (gate, question, message), failed for any  |
|                   | reason but unconverged (a restart included), or an auto start was |
|                   | refused (``start_error``)                                         |
| ``stopped``         | paused by a person, or aborted                                    |
| ``completed``       | run completed successfully, or a person manually closed it       |
| ``blocked``         | verification requires a human-controlled prerequisite            |
| ``buggy``           | unfinished verification, or a run failed at ``converged-check`` |
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from stedra.core import store
from stedra.core.db import Database
from stedra.core.home import Home
from stedra.core.models import ExecStatus, Run, RunStatus, StepExec
from stedra.runner.recovery import DIED
from stedra.runner.state import RunFiles
from stedra.tracking import views
from stedra.workflows.verification import run_verification_report
from stedra.workitems.models import WorkItem

StatusName = Literal[
    "pending", "queued", "started", "stopped", "needs_attention", "completed", "blocked", "buggy"
]
STATUSES: tuple[StatusName, ...] = (
    "pending",
    "queued",
    "started",
    "stopped",
    "needs_attention",
    "completed",
    "blocked",
    "buggy",
)
CONVERGED_CHECK = "converged-check"
RESTARTED = "interrupted by a server restart"


@dataclass
class Status:
    status: StatusName
    reason: str | None = None
    waiting_for: dict[str, Any] | None = None  # {"kind", "step_id", "role"}
    run: Run | None = None


def latest_run(db: Database, item: WorkItem) -> Run | None:
    run_id = item.latest_run_id
    return store.get(db, Run, run_id) if run_id else None


def derive(db: Database, home: Home, item: WorkItem) -> Status:
    run = latest_run(db, item)
    if item.manually_completed:
        return Status("completed", run=run)
    if run is None:
        if item.start_error:
            return Status("needs_attention", item.start_error)
        return Status("queued" if item.queued else "pending")
    if run.status in (RunStatus.CREATED, RunStatus.RUNNING):
        return Status("started", run=run)
    if run.status is RunStatus.COMPLETED:
        report = run_verification_report(db, run)
        if report is not None and report["outcome"] == "buggy":
            if report.get("blocked"):
                return Status("blocked", f"{report['reason']} {report['next_action']}", run=run)
            return Status("buggy", report["reason"], run=run)
        return Status("completed", run=run)
    if run.status is RunStatus.ABORTED:
        return Status("stopped", item.abort_reason or run.error, run=run)
    if run.status is RunStatus.PAUSED:
        by = paused_by(home, run)
        if by is not None:
            return Status("stopped", f"paused by {by}", run=run)
        return Status("needs_attention", run.error, waiting_for(home, run), run)
    # failed
    if restarted(run):
        return Status("needs_attention", RESTARTED, run=run)
    if unconverged(db, run):
        return Status("buggy", run.error, run=run)
    return Status("needs_attention", run.error, run=run)


def paused_by(home: Home, run: Run) -> str | None:
    """Who paused a paused run, when a person did (not a gate)."""
    files = RunFiles(home.run_dir(run.id))
    return files.read_state().paused_by if files.state.exists() else None


def restarted(run: Run) -> bool:
    """Whether the run failed because the process running it stopped (a server restart):
    exactly the error :func:`~stedra.runner.recovery.recover_stale_runs` writes."""
    return run.error == DIED


def unconverged(db: Database, run: Run) -> bool:
    """Whether the run failed at its final convergence check."""
    failed = store.select(
        db,
        StepExec,
        "run_id = ? AND step_id = ? AND parent_exec_id IS NULL AND status = ?",
        (run.id, CONVERGED_CHECK, ExecStatus.FAILED.value),
    )
    return bool(failed)


def waiting_for(home: Home, run: Run) -> dict[str, Any] | None:
    """What a paused run waits for: workflow questions or a gate decision."""
    gate = views.waiting_gate(home, run)
    if gate is None:
        return None
    if views.waiting_questions(home, run) is not None:
        return {"kind": "question", "step_id": gate["step_id"], "role": "member"}
    return {"kind": "gate", "step_id": gate["step_id"], "role": "tech_lead"}
