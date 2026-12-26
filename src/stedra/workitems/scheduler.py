"""The scheduler: starts ``auto`` work items as capacity frees up.

Capacity (``settings.get_capacity``) caps the work item runs in ``created`` or ``running``;
paused runs (at a gate or by a person) don't hold a slot. Each tick starts pending ``auto``
items with no refused start, by priority then age, until the slots are full. It ticks every
``interval_seconds`` and whenever something woke it (a run ended, an item was created or
edited, a start by hand, capacity changed).
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import suppress

from stedra.access import audit, settings
from stedra.access.principal import SCHEDULER
from stedra.core import store
from stedra.core.config import ConfigError
from stedra.core.db import Database, utcnow
from stedra.core.home import Home
from stedra.core.locks import LockHeld
from stedra.core.models import Run, RunStatus
from stedra.engines.registry import EngineError
from stedra.repos.features import FeatureError
from stedra.repos.git import GitError
from stedra.repos.registry import RepoError
from stedra.repos.worktrees import WorktreeError
from stedra.runner.errors import InputError, RunError
from stedra.runner.recovery import DIED
from stedra.runner.state import RunFiles
from stedra.workflows.loader import WorkflowError
from stedra.workitems import service
from stedra.workitems.models import WorkItem
from stedra.workitems.service import Host, WorkItemError

log = logging.getLogger("stedra.scheduler")
DEFAULT_INTERVAL_SECONDS = 30.0

# a start refused for one of these is the item's start_error (it needs a person)
REFUSALS: tuple[type[Exception], ...] = (
    RunError,
    WorkItemError,
    WorkflowError,
    InputError,
    EngineError,
    LockHeld,
    RepoError,
    FeatureError,
    GitError,
    WorktreeError,
    ConfigError,
)


def slots_in_use(db: Database) -> int:
    """Work item runs in ``created`` or ``running``."""
    row = db.execute(
        f"SELECT COUNT(*) AS n FROM {Run.TABLE} WHERE status IN (?, ?) AND id IN "
        f"(SELECT j.value FROM {WorkItem.TABLE} AS w, json_each(w.run_ids_json) AS j)",
        (RunStatus.CREATED.value, RunStatus.RUNNING.value),
    ).fetchone()
    return int(row["n"])


def fail_unlaunched_runs(db: Database, home: Home) -> list[str]:
    """Fail work item runs left ``created`` by a server that stopped before executing them
    (call when no task here executes runs: at startup, or once shutdown has stopped them).
    Else each would hold a slot for good; failed, its item needs attention and can be
    retried. The ids failed."""
    failed: list[str] = []
    for run in slot_holders(db, RunStatus.CREATED):
        run.status = RunStatus.FAILED
        run.error = DIED
        run.ended_at = utcnow()
        store.update(db, run)
        files = RunFiles(home.run_dir(run.id))
        if files.state.exists():
            state = files.read_state()
            state.status, state.error = RunStatus.FAILED.value, DIED
            files.write_state(state)
            files.append_event({"type": "run_recovered", "run_id": run.id, "status": "failed"})
        failed.append(run.id)
    return failed


def slot_holders(db: Database, *statuses: RunStatus) -> list[Run]:
    """Work item runs in one of ``statuses``."""
    marks = ", ".join("?" for _ in statuses)
    return store.select(
        db,
        Run,
        f"status IN ({marks}) AND id IN "
        f"(SELECT j.value FROM {WorkItem.TABLE} AS w, json_each(w.run_ids_json) AS j)",
        tuple(s.value for s in statuses),
    )


BATCH = 100  # more than the highest capacity (50), so refused items don't stall it


def _waiting(item: WorkItem) -> bool:
    """Whether the scheduler may start the item: auto, never started, no refused start."""
    return (
        item.start_mode == "auto"
        and item.queued
        and not item.archived
        and not item.run_ids
        and item.start_error is None
    )


def candidates(db: Database) -> list[WorkItem]:
    """The next items the scheduler may start, in the order it starts them: priority, then
    age. At most :data:`BATCH`, however long the queue is: later ticks take the rest."""
    found = store.select(
        db,
        WorkItem,
        "start_mode = ? AND queued = 1 AND start_error IS NULL AND archived = 0"
        " AND json_array_length(run_ids_json) = 0",
        ("auto",),
        f"priority, created_at, number LIMIT {BATCH}",
    )
    return [item for item in found if _waiting(item)]


class Scheduler:
    def __init__(self, server: Host, *, interval_seconds: float = DEFAULT_INTERVAL_SECONDS):
        self.server = server
        self.interval_seconds = interval_seconds
        self._lock = asyncio.Lock()  # two ticks never interleave
        self._woken = asyncio.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        """Tick in the background (call from the server's event loop)."""
        if self._task is not None:
            return
        self._loop = asyncio.get_running_loop()
        self._task = self._loop.create_task(self._ticking(), name="scheduler")

    async def stop(self) -> None:
        task, self._task, self._loop = self._task, None, None
        if task is None:
            return
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    def wake(self) -> None:
        """Tick soon. Safe from any thread; does nothing while the scheduler isn't
        running."""
        loop = self._loop
        if loop is None:
            return
        with suppress(RuntimeError):  # the loop has closed
            loop.call_soon_threadsafe(self._woken.set)

    async def _ticking(self) -> None:
        while True:
            with suppress(TimeoutError):
                await asyncio.wait_for(self._woken.wait(), timeout=self.interval_seconds)
            self._woken.clear()
            try:
                await self.tick()
            except Exception:
                log.exception("scheduler tick failed")

    async def tick(self) -> list[str]:
        """Start waiting ``auto`` items until capacity is full; the ids started."""
        async with self._lock:
            db = self.server.db
            free = settings.get_capacity(db, self.server.config) - slots_in_use(db)
            started: list[str] = []
            for queued in candidates(db):
                if free <= 0:
                    break
                item = service.get(db, queued.id)  # a person may have acted meanwhile
                if item is None or not _waiting(item):
                    continue
                if await self._start(item):
                    started.append(item.id)
                    free -= 1
            return started

    async def _start(self, item: WorkItem) -> bool:
        """Start one item; a refusal is recorded on it (it then needs attention)."""
        db = self.server.db
        try:
            await service.start(self.server, item, by=SCHEDULER.name)
        except REFUSALS as exc:
            self._refused(item.id, str(exc))
            return False
        except Exception as exc:
            log.exception("auto start of %s failed", item.id)
            self._refused(item.id, f"could not start: {exc}")
            return False
        audit.record(
            db, actor_id=SCHEDULER.id, actor_name=SCHEDULER.name, action="work_item_start",
            repo_id=item.repo_id, work_item_id=item.id, run_id=item.latest_run_id,
            detail={"auto": True},
        )  # fmt: skip
        return True

    def _refused(self, item_id: str, reason: str) -> None:
        service.record_refused_start(self.server.db, item_id, reason)
