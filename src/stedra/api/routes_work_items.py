"""Work items: ``/repos/{repo}/work-items``. (No postponed annotations: FastAPI reads them.)"""

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from stedra.access import audit
from stedra.access.principal import Action, Principal, require
from stedra.api import gates
from stedra.api.deps import P, S, speaker
from stedra.core import store
from stedra.core.models import Feature, Repo
from stedra.repos import git, registry
from stedra.repos.files import FileError
from stedra.runner.errors import RunError
from stedra.workitems import assessment, service
from stedra.workitems import files as item_changes
from stedra.workitems import status as work_status
from stedra.workitems.models import EngineName, ItemType, Priority, StartMode, WorkItem
from stedra.workitems.service import WorkItemError
from stedra.workitems.status import StatusName

router = APIRouter(prefix="/repos/{repo}/work-items", tags=["work items"])
# Every route that changes an item is ``async def``: it runs on the event loop with the
# scheduler and the runs, never in a worker thread beside them.


class NewWorkItem(BaseModel):
    type: ItemType = Field(description="By default a `feature` runs `automated`, a `bug` `bugfix`.")
    title: str
    spec: str = Field(description="What to build, or the bug report.")
    priority: Priority = "P2"
    start_mode: StartMode = Field("manual", description="`auto` lets the scheduler start it.")
    queued: bool | None = Field(
        None, description="Join the queue; defaults to true for auto items."
    )
    engine: EngineName = "auto"
    workflow: str | None = Field(
        None,
        description="A work-item workflow of the repo (`work_item: true` in"
        " `GET /repos/{repo}/workflows`); default: the type's. 422 for any other.",
    )
    inputs: dict[str, Any] = Field(
        default_factory=dict, description="Workflow switches: with_checklist."
    )
    start: bool = Field(False, description="Start it right after creating it.")


class EditWorkItem(BaseModel):
    type: ItemType | None = None
    title: str | None = None
    spec: str | None = None
    priority: Priority | None = None
    start_mode: StartMode | None = None
    engine: EngineName | None = None
    workflow: str | None = Field(
        None, description="A work-item workflow of the repo; 422 for any other."
    )
    inputs: dict[str, Any] | None = None


class Abort(BaseModel):
    reason: str = Field(description="Why; shown on the item.")


class MarkCompleted(BaseModel):
    reason: str = Field(description="Why this blocked item is being manually completed.")


class ItemGate(BaseModel):
    choice: str
    note: str | None = Field(None, description="Kept in the audit detail.")
    selected_skills: list[str] | None = None


def _repo(server: S, p: Principal, repo: str, action: Action) -> Repo:
    found = registry.get_repo(server.db, repo)
    if action is not Action.VIEW:
        require(server.db, p, action, found)
    return found


def _item(server: S, repo: Repo, item_id: str) -> WorkItem:
    found = service.get(server.db, item_id)
    if found is None or found.repo_id != repo.id:
        raise HTTPException(404, f"No work item {item_id!r} in {repo.name}")
    return found


def _invalid(exc: ValueError) -> HTTPException:
    return HTTPException(422, str(exc))


def _shown(server: S, item: WorkItem) -> dict[str, Any]:
    return service.view(server.db, server.home, item, sample_data=server.config.server.sample_data)


def _view(server: S, item_id: str) -> dict[str, Any]:
    fresh = service.get(server.db, item_id)
    assert fresh is not None
    return _shown(server, fresh)


def _audit(
    server: S,
    p: Principal,
    action: str,
    repo: Repo,
    item: WorkItem,
    run_id: str | None = None,
    **detail: Any,
) -> None:
    """The audit row for a change to the item, written once the change succeeded."""
    audit.record(
        server.db, actor_id=p.id, actor_name=p.name, action=f"work_item_{action}",
        repo_id=repo.id, work_item_id=item.id, run_id=run_id, detail=detail,
    )  # fmt: skip


def _by(p: Principal) -> str:
    return speaker(p, None) or p.name


@router.get("")
def list_items(
    repo: str,
    server: S,
    p: P,
    status: StatusName | None = None,
    type: ItemType | None = None,
    q: str | None = None,
) -> list[dict[str, Any]]:
    """The repo's work items, newest first. `q` matches the key or the title (any case)."""
    found = _repo(server, p, repo, Action.VIEW)
    needle = q.strip().lower() if q else ""
    out: list[dict[str, Any]] = []
    for item in reversed(service.items(server.db, found.id)):
        if type is not None and item.type != type:
            continue
        if needle and needle not in item.id.lower() and needle not in item.title.lower():
            continue
        shown = _shown(server, item)
        if status is None or shown["status"] == status:
            out.append(shown)
    return out


async def _try_start(
    server: S, p: Principal, repo: Repo, item: WorkItem, action: Callable[[], Any]
) -> str | None:
    """Run a start; a refusal leaves the item as it was and comes back as its message."""
    try:
        await action()
    except (RunError, WorkItemError) as exc:
        return str(exc)
    _audit(server, p, "start", repo, item, item.latest_run_id)
    return None


@router.post("", status_code=201)
async def create_item(repo: str, body: NewWorkItem, server: S, p: P) -> dict[str, Any]:
    """Add a work item (`CB-<n>`). With `start: true` it is started too; a refused start
    leaves the item pending and answers with `start_error`."""
    found = _repo(server, p, repo, Action.WORK)
    try:
        item = service.create(
            server.db, found, by=_by(p), type=body.type, title=body.title, spec=body.spec,
            priority=body.priority, start_mode=body.start_mode, queued=body.queued,
            engine=body.engine,
            workflow=body.workflow, inputs=body.inputs,
        )  # fmt: skip
    except ValueError as exc:
        raise _invalid(exc) from exc
    _audit(
        server, p, "create", found, item,
        type=item.type, title=item.title, workflow=item.workflow,
    )  # fmt: skip
    start_error = None
    if body.start:
        start_error = await _try_start(
            server, p, found, item, lambda: service.start(server, item, by=_by(p))
        )
    server.scheduler.wake()
    data = _view(server, item.id)
    if start_error is not None:
        data["start_error"] = start_error
    return data


@router.get("/{item}")
def get_item(repo: str, item: str, server: S, p: P) -> dict[str, Any]:
    """The item, with `audit`: its audit entries, newest first."""
    found = _repo(server, p, repo, Action.VIEW)
    shown = _item(server, found, item)
    entries = audit.query(server.db, repo_ids={found.id}, work_item_id=shown.id, limit=1000)
    return {
        **_shown(server, shown),
        "audit": [e.model_dump(mode="json") for e in entries],
    }


@router.get("/{item}/change-assessment")
def change_assessment(repo: str, item: str, server: S, p: P) -> dict[str, Any]:
    """Assess the item's current committed branch, not a particular run."""
    found = _repo(server, p, repo, Action.VIEW)
    shown = _item(server, found, item)
    feature = store.get(server.db, Feature, shown.feature_id) if shown.feature_id else None
    try:
        return assessment.assess_change(found, feature)
    except git.GitError as exc:
        raise HTTPException(503, f"Could not assess current branch: {exc}") from exc


@router.get("/{item}/files")
def item_files(repo: str, item: str, server: S, p: P) -> dict[str, Any]:
    """The files the item changed: its branch against where it left the default branch,
    from its worktree while it has one (uncommitted edits and new files included)."""
    found = _repo(server, p, repo, Action.VIEW)
    return item_changes.changed_files(server.db, found, _item(server, found, item))


@router.get("/{item}/files/content")
def item_file_content(
    repo: str, item: str, server: S, p: P, path: Annotated[str, Query(min_length=1)]
) -> dict[str, Any]:
    """One changed file's content (UTF-8 text, cut at 512 KB; `binary: true` and no text
    for a binary file). A deleted file is shown as it was at the base."""
    found = _repo(server, p, repo, Action.VIEW)
    shown = _item(server, found, item)
    try:
        return item_changes.file_content(server.db, found, shown, path)
    except FileError as exc:
        raise HTTPException(422, str(exc)) from None
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None


@router.patch("/{item}")
async def edit_item(repo: str, item: str, body: EditWorkItem, server: S, p: P) -> dict[str, Any]:
    """Change a pending item's fields. 409 once it has started."""
    found = _repo(server, p, repo, Action.WORK)
    shown = _item(server, found, item)
    fields = body.model_dump(exclude_unset=True, exclude_none=True)
    try:
        service.edit(server.db, shown, **fields)
    except ValueError as exc:
        raise _invalid(exc) from exc
    _audit(server, p, "edit", found, shown, fields=sorted(fields))
    server.scheduler.wake()  # it may be auto now, or its refused start cleared
    return _view(server, shown.id)


@router.delete("/{item}")
async def delete_item(repo: str, item: str, server: S, p: P) -> dict[str, Any]:
    """Delete a pending item. 409 once it has started."""
    found = _repo(server, p, repo, Action.WORK)
    shown = _item(server, found, item)
    service.delete(server.db, shown)
    _audit(server, p, "delete", found, shown, title=shown.title)
    return {"deleted": shown.id}


@router.post("/{item}/archive")
async def archive_item(repo: str, item: str, server: S, p: P) -> dict[str, Any]:
    """Hide a pending or stopped item without changing its underlying status."""
    found = _repo(server, p, repo, Action.WORK)
    shown = _item(server, found, item)
    service.archive(server.db, server.home, shown)
    _audit(server, p, "archive", found, shown, shown.latest_run_id)
    return _view(server, shown.id)


@router.post("/{item}/unarchive")
async def unarchive_item(repo: str, item: str, server: S, p: P) -> dict[str, Any]:
    """Return an archived item to its original workflow state."""
    found = _repo(server, p, repo, Action.WORK)
    shown = _item(server, found, item)
    service.unarchive(server.db, shown)
    _audit(server, p, "unarchive", found, shown, shown.latest_run_id)
    server.scheduler.wake()
    return _view(server, shown.id)


@router.post("/{item}/remove-from-queue")
async def remove_from_queue(repo: str, item: str, server: S, p: P) -> dict[str, Any]:
    """Take a queued, unstarted item out of the queue without deleting it."""
    found = _repo(server, p, repo, Action.WORK)
    shown = _item(server, found, item)
    service.remove_from_queue(server.db, shown)
    _audit(server, p, "remove_from_queue", found, shown)
    return _view(server, shown.id)


@router.post("/{item}/start")
async def start_item(repo: str, item: str, server: S, p: P) -> dict[str, Any]:
    """Start a pending item's workflow. 409 when refused (for example, already started)."""
    found = _repo(server, p, repo, Action.WORK)
    shown = _item(server, found, item)
    await service.start(server, shown, by=_by(p))
    _audit(server, p, "start", found, shown, shown.latest_run_id)
    server.scheduler.wake()
    return _view(server, shown.id)


@router.post("/{item}/pause")
async def pause_item(repo: str, item: str, server: S, p: P) -> dict[str, Any]:
    """Pause the run at the end of the step it is in."""
    found = _repo(server, p, repo, Action.WORK)
    shown = _item(server, found, item)
    service.pause(server, shown, _by(p))
    _audit(server, p, "pause", found, shown, shown.latest_run_id)
    return _view(server, shown.id)


@router.post("/{item}/resume")
async def resume_item(repo: str, item: str, server: S, p: P) -> dict[str, Any]:
    """Continue a run a person paused."""
    found = _repo(server, p, repo, Action.WORK)
    shown = _item(server, found, item)
    shown = await service.resume(server, shown, _by(p))
    _audit(server, p, "resume", found, shown, shown.latest_run_id)
    return _view(server, shown.id)


@router.post("/{item}/retry")
async def retry_item(repo: str, item: str, server: S, p: P) -> dict[str, Any]:
    """Buggy: a new run of `<workflow>-retry` when the repo has it, else of the item's
    workflow again. Failed for another reason (a restart included): resume from the failed
    step."""
    found = _repo(server, p, repo, Action.WORK)
    shown = _item(server, found, item)
    shown = await service.retry(server, shown, _by(p))
    _audit(server, p, "retry", found, shown, shown.latest_run_id)
    server.scheduler.wake()
    return _view(server, shown.id)


@router.post("/{item}/complete")
async def complete_item(
    repo: str, item: str, body: MarkCompleted, server: S, p: P
) -> dict[str, Any]:
    """Manually complete a blocked item without changing its verification evidence."""
    found = _repo(server, p, repo, Action.WORK)
    shown = _item(server, found, item)
    reason = body.reason.strip()
    if not reason:
        raise _invalid(ValueError("Give a reason to mark this item completed"))
    shown = service.mark_completed(server, shown)
    _audit(server, p, "mark_completed", found, shown, shown.latest_run_id, reason=reason)
    return _view(server, shown.id)


@router.post("/{item}/abort")
async def abort_item(repo: str, item: str, body: Abort, server: S, p: P) -> dict[str, Any]:
    """Abort the run, with a reason (blank is 422)."""
    found = _repo(server, p, repo, Action.WORK)
    shown = _item(server, found, item)
    try:
        service.abort(server, shown, _by(p), body.reason)
    except ValueError as exc:
        raise _invalid(exc) from exc
    _audit(server, p, "abort", found, shown, shown.latest_run_id, reason=body.reason.strip())
    return _view(server, shown.id)


@router.post("/{item}/gate")
async def decide_item_gate(repo: str, item: str, body: ItemGate, server: S, p: P) -> dict[str, Any]:
    """Answer the gate the item's run waits at and resume it. Tech lead."""
    found = _repo(server, p, repo, Action.APPROVE)
    shown = _item(server, found, item)
    run = work_status.latest_run(server.db, shown)
    if run is None:
        raise WorkItemError(f"{shown.id} hasn't started")
    step_id = await gates.decide(server, run, body.choice, selected_skills=body.selected_skills)
    selection = (
        {"selected_skills": body.selected_skills} if body.selected_skills is not None else {}
    )
    _audit(
        server, p, "gate", found, shown, run.id,
        step_id=step_id, choice=body.choice, note=body.note, **selection,
    )  # fmt: skip
    return _view(server, shown.id)
