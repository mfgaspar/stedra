"""The dashboard, configured REST web hooks, and sample backlog imports. (No postponed
annotations: FastAPI reads them.)"""

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from compose.access import audit
from compose.access.principal import Action, require
from compose.api.deps import P, S
from compose.core.config import BacklogHook
from compose.core.db import utcnow
from compose.repos import registry
from compose.workitems import backlog_hooks, dashboard, samples, service
from compose.workitems.draft import (
    BacklogAssessment,
    BacklogReviewItem,
    DraftError,
    assess_backlog_item,
)
from compose.workitems.models import EngineName, StartMode

router = APIRouter(tags=["dashboard"])
NOT_CONNECTED = "No backlog integration is connected"
SAMPLE_PROVIDER_NAMES = {
    "jira": "Jira Cloud",
    "azure_devops": "Azure DevOps",
    "github": "GitHub Issues",
}


class Import(BaseModel):
    provider: str = Field(min_length=1)
    source_keys: list[str] = Field(description="Keys from `GET /repos/{repo}/backlog`.")
    start_mode: StartMode = Field("manual", description="`auto` lets the scheduler start them.")
    engine: EngineName | None = Field(
        None, description="Override the source engine for every imported item."
    )


class ImportReview(BaseModel):
    provider: str = Field(min_length=1)
    item: BacklogReviewItem
    start_mode: StartMode = "manual"
    engine: EngineName | None = Field(
        None, description="Override the source engine for this imported item."
    )


def _window(
    since: datetime | None, until: datetime | None, *, all_time: bool = False
) -> tuple[datetime | None, datetime]:
    """The window as UTC datetimes; by default the last 7 days, ending now."""

    def utc(moment: datetime) -> datetime:
        return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)

    if all_time:
        return None, utcnow()
    end = utc(until) if until is not None else utcnow()
    return (utc(since) if since is not None else end - timedelta(days=7)), end


@router.get("/dashboard")
def all_repos_dashboard(
    server: S,
    p: P,
    since: datetime | None = None,
    until: datetime | None = None,
    all_time: bool = False,
) -> dict[str, Any]:
    """Work item counts per status, spend and the items waiting for the caller, over every
    repo. `since` (inclusive) and `until` (exclusive) default to the last 7 days. Set
    `all_time` to include spend from all recorded activity through now."""
    start, end = _window(since, until, all_time=all_time)
    return dashboard.summary(
        server.db, server.home, registry.list_repos(server.db),
        since=start, until=end, principal=p,
    )  # fmt: skip


@router.get("/repos/{repo}/dashboard")
def repo_dashboard(
    repo: str,
    server: S,
    p: P,
    since: datetime | None = None,
    until: datetime | None = None,
    all_time: bool = False,
) -> dict[str, Any]:
    """The same for one repo."""
    found = registry.get_repo(server.db, repo)
    start, end = _window(since, until, all_time=all_time)
    return dashboard.summary(
        server.db, server.home, [found], since=start, until=end, principal=p
    )  # fmt: skip


@router.get("/repos/{repo}/spend")
def repo_spend(
    repo: str,
    server: S,
    p: P,
    since: datetime | None = None,
    until: datetime | None = None,
    all_time: bool = False,
) -> dict[str, float]:
    """Project spend by activity for the same window as the dashboard."""
    found = registry.get_repo(server.db, repo)
    start, end = _window(since, until, all_time=all_time)
    return dashboard.spend_breakdown(server.db, found, since=start, until=end)


@router.get("/repos/{repo}/backlog/providers")
def backlog_providers(repo: str, server: S, p: P) -> list[dict[str, Any]]:
    """Return built-in provider options and configured REST web hooks."""
    registry.get_repo(server.db, repo)
    providers: list[dict[str, Any]] = [
        {
            "id": provider,
            "name": SAMPLE_PROVIDER_NAMES[provider],
            "kind": "provider",
            "sample": server.config.server.sample_data,
        }
        for provider in samples.PROVIDERS
    ]
    providers.extend(
        {"id": hook.id, "name": hook.name, "kind": "webhook", "sample": False}
        for hook in server.config.server.backlog_hooks
    )
    return providers


def _sample_provider(provider: str) -> samples.Provider | None:
    return next((candidate for candidate in samples.PROVIDERS if candidate == provider), None)


def _configured_hook(server: S, provider: str) -> BacklogHook | None:
    return next(
        (hook for hook in server.config.server.backlog_hooks if hook.id == provider),
        None,
    )


def _backlog_data(repo_name: str, provider: str, server: S) -> dict[str, Any]:
    hook = _configured_hook(server, provider)
    if hook is not None:
        try:
            return backlog_hooks.fetch(hook, repo_name)
        except backlog_hooks.BacklogHookError as exc:
            raise HTTPException(502, str(exc)) from exc
    sample_provider = _sample_provider(provider)
    if sample_provider is not None:
        if not server.config.server.sample_data:
            raise HTTPException(409, NOT_CONNECTED)
        return samples.backlog(sample_provider, repo_name)
    raise HTTPException(422, f"Unknown backlog provider: {provider}")


@router.get("/repos/{repo}/backlog")
def backlog(repo: str, provider: str, server: S, p: P) -> dict[str, Any]:
    """Return a live REST web hook backlog or a sample backlog."""
    found = registry.get_repo(server.db, repo)
    sample_provider = _sample_provider(provider)
    hook = _configured_hook(server, provider)
    if hook is not None:
        require(server.db, p, Action.WORK, found)
    elif sample_provider is None:
        raise HTTPException(422, f"Unknown backlog provider: {provider}")
    elif not server.config.server.sample_data:
        return samples.not_connected(sample_provider, found.name)
    return _backlog_data(found.name, provider, server)


@router.post(
    "/repos/{repo}/work-items/import",
    status_code=201,
    responses={409: {"description": f"{NOT_CONNECTED} (sample data is off)."}},
)
def import_items(repo: str, body: Import, server: S, p: P) -> list[dict[str, Any]]:
    """Create work items from a selected built-in or REST web hook backlog."""
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.WORK, found)
    backlog_data = _backlog_data(found.name, body.provider, server)
    available = {i["source_key"]: i for i in backlog_data["items"]}
    keys = list(dict.fromkeys(body.source_keys))
    unknown = [k for k in keys if k not in available]
    if unknown:
        raise HTTPException(422, f"Not in the {body.provider} backlog: {', '.join(unknown)}")
    created = [
        service.create(
            server.db, found, by=p.name, type=available[k]["type"], title=available[k]["title"],
            spec=available[k]["spec"],
            engine=body.engine if body.engine is not None else available[k]["engine"],
            start_mode=body.start_mode, queued=True,
            source=body.provider if _sample_provider(body.provider) is not None else "rest",
            source_key=k,
        )
        for k in keys
    ]  # fmt: skip
    for item in created:  # each item's own trail shows how it was made
        audit.record(
            server.db, actor_id=p.id, actor_name=p.name, action="work_item_create",
            repo_id=found.id, work_item_id=item.id,
            detail={"source": item.source, "source_key": item.source_key, "import": True},
        )  # fmt: skip
    audit.record(
        server.db, actor_id=p.id, actor_name=p.name, action="work_item_import",
        repo_id=found.id, detail={"provider": body.provider, "source_keys": keys},
    )  # fmt: skip
    server.scheduler.wake()
    return [
        service.view(
            server.db,
            server.home,
            item,
            sample_data=server.config.server.sample_data
            and _sample_provider(body.provider) is not None,
        )
        for item in created
    ]


@router.post("/repos/{repo}/work-items/import/review")
async def review_import_item(repo: str, body: ImportReview, server: S, p: P) -> dict[str, Any]:
    """Assess one complete upstream item and create it immediately if it is ready."""
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.WORK, found)
    sample_provider = _sample_provider(body.provider)
    if sample_provider is None and _configured_hook(server, body.provider) is None:
        raise HTTPException(422, f"Unknown backlog provider: {body.provider}")
    if sample_provider is not None and not server.config.server.sample_data:
        raise HTTPException(409, NOT_CONNECTED)

    try:
        assessment: BacklogAssessment = await assess_backlog_item(server, found, body.item)
    except DraftError as exc:
        raise HTTPException(502, str(exc)) from exc
    if assessment.status == "needs_discussion":
        return {"status": "needs_discussion", "reason": assessment.reason}

    source = body.provider if sample_provider is not None else "rest"
    item = service.create(
        server.db,
        found,
        by=p.name,
        type=body.item.type,
        title=body.item.title,
        spec=body.item.spec,
        start_mode=body.start_mode,
        queued=True,
        engine=body.engine if body.engine is not None else body.item.engine,
        source=source,
        source_key=body.item.source_key,
    )
    audit.record(
        server.db,
        actor_id=p.id,
        actor_name=p.name,
        action="work_item_create",
        repo_id=found.id,
        work_item_id=item.id,
        detail={"source": item.source, "source_key": item.source_key, "import": True},
    )
    audit.record(
        server.db,
        actor_id=p.id,
        actor_name=p.name,
        action="work_item_import",
        repo_id=found.id,
        detail={"provider": body.provider, "source_keys": [body.item.source_key]},
    )
    server.scheduler.wake()
    return {
        "status": "imported",
        "item": service.view(
            server.db,
            server.home,
            item,
            sample_data=server.config.server.sample_data and sample_provider is not None,
        ),
    }
