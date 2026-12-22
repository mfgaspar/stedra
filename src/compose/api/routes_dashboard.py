"""The dashboard, configured REST web hooks, and sample backlog imports. (No postponed
annotations: FastAPI reads them.)"""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from compose.access import audit
from compose.access import integrations as repo_integrations
from compose.access import settings as access_settings
from compose.access.models import RepoIntegration
from compose.access.principal import Action, Principal, require
from compose.api.deps import P, S
from compose.core.config import BacklogHook
from compose.core.db import format_ts, utcnow
from compose.core.models import Repo
from compose.repos import registry
from compose.workitems import backlog_hooks, dashboard, samples, service
from compose.workitems.draft import (
    BacklogAssessment,
    BacklogReviewItem,
    DraftError,
    assess_backlog_item,
)
from compose.workitems.models import EngineName, ItemType, StartMode, WorkItem
from compose.workitems.providers import available_provider_ids

router = APIRouter(tags=["dashboard"])
NOT_CONNECTED = "No backlog integration is connected"
SAMPLE_PROVIDER_NAMES = {
    "jira": "Jira Cloud",
    "azure_devops": "Azure DevOps",
    "github": "GitHub Issues",
}


class ImportOverride(BaseModel):
    title: str = Field(min_length=1)
    spec: str = Field(min_length=1)

    @model_validator(mode="after")
    def nonblank(self) -> "ImportOverride":
        if not self.title.strip() or not self.spec.strip():
            raise ValueError("An import override title and specification must not be blank")
        return self


class ImportItemSettings(BaseModel):
    workflow: str | None = None
    engine: EngineName | None = None


class Import(BaseModel):
    provider: str = Field(min_length=1)
    source_keys: list[str] = Field(description="Keys from `GET /repos/{repo}/backlog`.")
    start_mode: StartMode = Field("manual", description="`auto` lets the scheduler start them.")
    engine: EngineName | None = Field(
        None, description="Legacy override for every imported item; project default when omitted."
    )
    item_settings: dict[str, ImportItemSettings] | None = None
    overrides: dict[str, ImportOverride] | None = None
    request_id: UUID | None = None


class ImportReview(BaseModel):
    provider: str = Field(min_length=1)
    item: BacklogReviewItem
    start_mode: StartMode = "manual"
    workflow: str | None = Field(
        None, description="Override the project's workflow default for this imported item."
    )
    engine: EngineName | None = Field(
        None, description="Override the project's engine default for this imported item."
    )
    request_id: UUID | None = None


def _import_payload_hash(
    repo_id: str,
    provider: str,
    source_key: str,
    override: dict[str, ImportOverride] | None,
    start_mode: str,
    engine: EngineName | None,
    source_item: dict[str, str | None] | None = None,
    item_settings: dict[str, ImportItemSettings] | None = None,
    project_defaults: dict[str, str] | None = None,
    effective_settings: dict[str, str] | None = None,
) -> str:
    payload = {
        "repo_id": repo_id,
        "provider": provider,
        "source_key": source_key.strip(),
        "override": (
            {key: value.model_dump() for key, value in override.items()}
            if override is not None
            else None
        ),
        "start_mode": start_mode,
        "engine": engine,
        "source_item": source_item,
        "project_defaults": project_defaults,
        "effective_settings": effective_settings,
        "item_settings": (
            {
                key: value.model_dump(mode="json", exclude_none=True)
                for key, value in item_settings.items()
            }
            if item_settings is not None
            else None
        ),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _existing_import(
    server: S, repo_id: str, request_id: UUID | None, payload_hash: str | None
) -> WorkItem | None:
    if request_id is None:
        return None
    row = server.db.execute(
        "SELECT payload_hash, work_item_id FROM work_item_import_requests WHERE request_id = ?",
        (str(request_id),),
    ).fetchone()
    if row is None:
        return None
    if row["payload_hash"] != payload_hash:
        raise HTTPException(409, "Request ID was already used with a different payload")
    item = service.get(server.db, row["work_item_id"])
    if item is None or item.repo_id != repo_id:
        raise HTTPException(409, "The original imported work item no longer exists")
    return item


def _create_imported_item(
    server: S,
    repo: Repo,
    p: Principal,
    *,
    provider: str,
    source_integration_id: str,
    source_key: str,
    type: ItemType,
    title: str,
    spec: str,
    engine: EngineName,
    workflow: str | None,
    source_url: str | None,
    start_mode: StartMode,
    request_id: UUID | None,
    payload_hash: str | None,
    create_event: bool,
    import_event: bool,
) -> tuple[WorkItem, bool]:
    with server.db.transaction():
        existing = _existing_import(server, repo.id, request_id, payload_hash)
        if existing is not None:
            return existing, False

        sample_provider = _sample_provider(provider)
        item = service.create(
            server.db,
            repo,
            by=p.name,
            type=type,
            title=title,
            spec=spec,
            engine=engine,
            workflow=workflow,
            start_mode=start_mode,
            queued=True,
            source=provider if sample_provider is not None else "rest",
            source_integration_id=source_integration_id,
            source_key=source_key,
            source_url=source_url,
        )
        if create_event:
            audit.record(
                server.db,
                actor_id=p.id,
                actor_name=p.name,
                action="work_item_create",
                repo_id=repo.id,
                work_item_id=item.id,
                detail={"source": item.source, "source_key": item.source_key, "import": True},
            )
        if import_event:
            audit.record(
                server.db,
                actor_id=p.id,
                actor_name=p.name,
                action="work_item_import",
                repo_id=repo.id,
                detail={"provider": provider, "source_keys": [source_key]},
            )
        if request_id is not None:
            server.db.execute(
                "INSERT INTO work_item_import_requests "
                "(request_id, payload_hash, work_item_id, created_at) VALUES (?, ?, ?, ?)",
                (str(request_id), payload_hash, item.id, format_ts(utcnow())),
            )
    return item, True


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
    """Return server-provisioned backlog providers and configured REST web hooks."""
    registry.get_repo(server.db, repo)
    available = available_provider_ids(server.config)
    providers: list[dict[str, Any]] = [
        {
            "id": provider,
            "name": SAMPLE_PROVIDER_NAMES[provider],
            "kind": "provider",
            "sample": True,
        }
        for provider in samples.PROVIDERS
        if provider in available
    ]
    providers.extend(
        {"id": hook.id, "name": hook.name, "kind": "webhook", "sample": False}
        for hook in server.config.server.backlog_hooks
    )
    return providers


def _require_project_provider(server: S, repo_id: str, provider: str) -> RepoIntegration:
    if provider not in available_provider_ids(server.config):
        if provider in samples.PROVIDERS:
            raise HTTPException(409, NOT_CONNECTED)
        raise HTTPException(422, f"Unknown backlog provider: {provider}")
    kind = provider if _sample_provider(provider) is not None else "rest"
    connection = next(
        (
            integration
            for integration in repo_integrations.list_for_repo(server.db, repo_id)
            if integration.kind == kind
        ),
        None,
    )
    if connection is None:
        raise HTTPException(409, "Backlog source is not enabled for this project")
    return connection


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
    _require_project_provider(server, found.id, provider)
    if sample_provider is not None and not server.config.server.sample_data:
        return samples.not_connected(sample_provider, found.name)
    return _backlog_data(found.name, provider, server)


@router.get("/repos/{repo}/backlog/imported")
def imported_backlog_keys(repo: str, provider: str, server: S, p: P) -> list[str]:
    """Return imported source keys recorded for this repo and backlog provider."""
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.WORK, found)
    _require_project_provider(server, found.id, provider)
    imported: set[str] = set()
    before: str | None = None
    page_size = 500
    while True:
        entries = audit.query(
            server.db,
            repo_ids={found.id},
            action="work_item_import",
            limit=page_size,
            before=before,
        )
        for entry in entries:
            detail = entry.detail
            if detail.get("provider") != provider:
                continue
            source_keys = detail.get("source_keys")
            if isinstance(source_keys, list):
                imported.update(key for key in source_keys if isinstance(key, str))
        if len(entries) < page_size:
            break
        before = entries[-1].id
    return sorted(imported)


@router.post(
    "/repos/{repo}/work-items/import",
    status_code=201,
    responses={409: {"description": f"{NOT_CONNECTED} (sample data is off)."}},
)
def import_items(repo: str, body: Import, server: S, p: P) -> list[dict[str, Any]]:
    """Create work items from a selected built-in or REST web hook backlog."""
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.WORK, found)
    integration = _require_project_provider(server, found.id, body.provider)
    repo_defaults = access_settings.repo_settings(server.db, found.id)

    keys = list(dict.fromkeys(body.source_keys))
    item_settings = body.item_settings or {}
    overrides = body.overrides or {}
    if body.request_id is not None:
        keys = list(dict.fromkeys(key.strip() for key in keys))
        if len(keys) != 1:
            raise HTTPException(422, "An idempotent import must contain exactly one source key")
        normalized_overrides = {key.strip(): value for key, value in overrides.items()}
        if len(normalized_overrides) != len(overrides):
            raise HTTPException(422, "Import overrides must use unique source keys")
        overrides = normalized_overrides
        normalized_settings = {
            key.strip(): value for key, value in item_settings.items()
        }
        if len(normalized_settings) != len(item_settings):
            raise HTTPException(422, "Item settings must use unique source keys")
        item_settings = normalized_settings
        uses_project_workflow = any(
            item_settings.get(key) is None or item_settings[key].workflow is None for key in keys
        )
        uses_project_engine = body.engine is None and any(
            item_settings.get(key) is None or item_settings[key].engine is None for key in keys
        )
        project_defaults: dict[str, str] = {}
        if uses_project_engine:
            project_defaults["default_engine"] = repo_defaults.default_engine
        if uses_project_workflow:
            project_defaults["feature_workflow"] = service.default_workflow(
                server.db, found.id, "feature"
            )
            project_defaults["bug_workflow"] = service.default_workflow(server.db, found.id, "bug")
        payload_hash = _import_payload_hash(
            found.id,
            body.provider,
            keys[0],
            overrides,
            body.start_mode,
            body.engine,
            item_settings=item_settings,
            project_defaults=project_defaults or None,
        )
        existing = _existing_import(server, found.id, body.request_id, payload_hash)
        if existing is not None:
            return [
                service.view(
                    server.db,
                    server.home,
                    existing,
                    sample_data=server.config.server.sample_data
                    and _sample_provider(body.provider) is not None,
                )
            ]
    else:
        payload_hash = None

    backlog_data = _backlog_data(found.name, body.provider, server)
    available = {i["source_key"]: i for i in backlog_data["items"]}
    unknown = [k for k in keys if k not in available]
    if unknown:
        raise HTTPException(422, f"Not in the {body.provider} backlog: {', '.join(unknown)}")
    unused_overrides = set(overrides) - set(keys)
    if unused_overrides:
        raise HTTPException(
            422,
            "Overrides must match a selected source key: "
            f"{', '.join(sorted(unused_overrides))}",
        )
    unused_settings = set(item_settings) - set(keys)
    if unused_settings:
        raise HTTPException(
            422,
            "Item settings must match a selected source key: "
            f"{', '.join(sorted(unused_settings))}",
        )
    for key in keys:
        source_item = available[key]
        selected = item_settings.get(key)
        workflow = (
            selected.workflow
            if selected is not None and selected.workflow is not None
            else service.default_workflow(server.db, found.id, source_item["type"])
        )
        try:
            service.check_workflow(found, workflow)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    created: list[WorkItem] = []
    did_create: list[bool] = []
    for key in keys:
        source_item = available[key]
        override = overrides.get(key)
        selected = item_settings.get(key)
        item, was_created = _create_imported_item(
            server,
            found,
            p,
            provider=body.provider,
            source_integration_id=integration.id,
            source_key=key,
            type=source_item["type"],
            title=override.title if override is not None else source_item["title"],
            spec=override.spec if override is not None else source_item["spec"],
            engine=(
                selected.engine
                if selected is not None and selected.engine is not None
                else body.engine if body.engine is not None else repo_defaults.default_engine
            ),
            workflow=(
                selected.workflow
                if selected is not None and selected.workflow is not None
                else service.default_workflow(server.db, found.id, source_item["type"])
            ),
            source_url=source_item.get("source_url"),
            start_mode=body.start_mode,
            request_id=body.request_id,
            payload_hash=payload_hash,
            create_event=body.request_id is not None,
            import_event=body.request_id is not None,
        )
        created.append(item)
        did_create.append(was_created)
    if body.request_id is None:
        for item in created:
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
            detail={"provider": body.provider, "source_keys": keys},
        )
    if any(did_create):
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
    integration = _require_project_provider(server, found.id, body.provider)
    repo_defaults = access_settings.repo_settings(server.db, found.id)
    workflow = (
        body.workflow
        if body.workflow is not None
        else service.default_workflow(server.db, found.id, body.item.type)
    )
    engine = body.engine if body.engine is not None else repo_defaults.default_engine
    source_item = {
        "type": body.item.type,
        "title": body.item.title,
        "spec": body.item.spec,
        "workflow": body.item.workflow,
        "engine": body.item.engine,
        "source_url": body.item.source_url,
    }
    payload_hash = _import_payload_hash(
        found.id,
        body.provider,
        body.item.source_key,
        None,
        body.start_mode,
        body.engine,
        source_item=source_item,
        effective_settings={"workflow": workflow, "engine": engine},
    )
    existing = _existing_import(server, found.id, body.request_id, payload_hash)
    if existing is not None:
        sample_provider = _sample_provider(body.provider)
        return {
            "status": "imported",
            "item": service.view(
                server.db,
                server.home,
                existing,
                sample_data=server.config.server.sample_data and sample_provider is not None,
            ),
        }

    try:
        service.check_workflow(found, workflow)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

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

    item, was_created = _create_imported_item(
        server,
        found,
        p,
        provider=body.provider,
        source_integration_id=integration.id,
        source_key=body.item.source_key,
        type=body.item.type,
        title=body.item.title,
        spec=body.item.spec,
        start_mode=body.start_mode,
        engine=engine,
        workflow=workflow or None,
        source_url=body.item.source_url,
        request_id=body.request_id,
        payload_hash=payload_hash,
        create_event=True,
        import_event=True,
    )
    if was_created:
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
