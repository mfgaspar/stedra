"""The dashboard, project integration backlog reads and imports. (No postponed
annotations: FastAPI reads them.)"""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from stedra.access import audit
from stedra.access import integrations as repo_integrations
from stedra.access import settings as access_settings
from stedra.access.models import RepoIntegration
from stedra.access.principal import Action, Principal, require
from stedra.api.deps import P, S
from stedra.core.db import format_ts, utcnow
from stedra.core.models import Repo
from stedra.repos import registry
from stedra.workitems import dashboard, service
from stedra.workitems.draft import (
    BacklogAssessment,
    BacklogReviewItem,
    DraftError,
    assess_backlog_item,
)
from stedra.workitems.integrations import (
    IntegrationAccess,
    IntegrationError,
    access_for,
    fetch_backlog,
)
from stedra.workitems.models import EngineName, ItemType, StartMode, WorkItem

router = APIRouter(tags=["dashboard"])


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
    integration: RepoIntegration,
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
        "integration_id": integration.id,
        "provider": integration.kind,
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
    integration: RepoIntegration,
    source_key: str,
    type: ItemType,
    title: str,
    spec: str,
    engine: str,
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
            source=integration.kind,
            source_integration_id=integration.id,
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
                detail={
                    "source": item.source,
                    "source_integration_id": integration.id,
                    "source_key": item.source_key,
                    "import": True,
                },
            )
        if import_event:
            audit.record(
                server.db,
                actor_id=p.id,
                actor_name=p.name,
                action="work_item_import",
                repo_id=repo.id,
                detail={
                    "provider": integration.kind,
                    "integration_id": integration.id,
                    "source_keys": [source_key],
                },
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


def _require_project_integration(
    server: S, repo: Repo, integration_id: str
) -> RepoIntegration:
    integration = repo_integrations.get_for_repo(server.db, repo.id, integration_id)
    if integration is None:
        raise HTTPException(404, "Integration not found")
    if not repo_integrations.is_complete(integration, access_for(server.config, repo.name)):
        raise HTTPException(409, "Backlog integration is incomplete; update it in project settings")
    return integration


def _backlog_data(
    repo_name: str, integration: RepoIntegration, access: IntegrationAccess
) -> dict[str, Any]:
    try:
        return fetch_backlog(integration, repo_name, access)
    except IntegrationError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get("/repos/{repo}/backlog")
def backlog(repo: str, provider: str, server: S, p: P) -> dict[str, Any]:
    """Return a live backlog for one project connection."""
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.WORK, found)
    integration = _require_project_integration(server, found, provider)
    return _backlog_data(
        found.name, integration, access_for(server.config, found.name)
    )


@router.get("/repos/{repo}/backlog/imported")
def imported_backlog_keys(repo: str, provider: str, server: S, p: P) -> list[str]:
    """Return imported source keys recorded for this project connection."""
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.WORK, found)
    integration = _require_project_integration(server, found, provider)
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
            if detail.get("integration_id") != integration.id:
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
    responses={
        404: {"description": "Integration not found."},
        409: {"description": "Backlog integration is incomplete."},
    },
)
def import_items(repo: str, body: Import, server: S, p: P) -> list[dict[str, Any]]:
    """Create work items from a selected project integration backlog."""
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.WORK, found)
    integration = _require_project_integration(server, found, body.provider)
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
            integration,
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
                    sample_data=server.config.server.sample_data,
                )
            ]
    else:
        payload_hash = None

    backlog_data = _backlog_data(
        found.name, integration, access_for(server.config, found.name)
    )
    available = {i["source_key"]: i for i in backlog_data["items"]}
    unknown = [k for k in keys if k not in available]
    if unknown:
        raise HTTPException(
            422, f"Not in the {integration.name} backlog: {', '.join(unknown)}"
        )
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
            integration=integration,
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
                detail={
                    "source": item.source,
                    "source_integration_id": integration.id,
                    "source_key": item.source_key,
                    "import": True,
                },
            )
        audit.record(
            server.db,
            actor_id=p.id,
            actor_name=p.name,
            action="work_item_import",
            repo_id=found.id,
            detail={
                "provider": integration.kind,
                "integration_id": integration.id,
                "source_keys": keys,
            },
        )
    if any(did_create):
        server.scheduler.wake()
    return [
        service.view(
            server.db,
            server.home,
            item,
            sample_data=server.config.server.sample_data,
        )
        for item in created
    ]


@router.post("/repos/{repo}/work-items/import/review")
async def review_import_item(repo: str, body: ImportReview, server: S, p: P) -> dict[str, Any]:
    """Assess one complete upstream item and create it immediately if it is ready."""
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.WORK, found)
    integration = _require_project_integration(server, found, body.provider)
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
        integration,
        body.item.source_key,
        None,
        body.start_mode,
        body.engine,
        source_item=source_item,
        effective_settings={"workflow": workflow, "engine": engine},
    )
    existing = _existing_import(server, found.id, body.request_id, payload_hash)
    if existing is not None:
        return {
            "status": "imported",
            "item": service.view(
                server.db,
                server.home,
                existing,
                sample_data=server.config.server.sample_data,
            ),
        }

    try:
        service.check_workflow(found, workflow)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

    try:
        assessment: BacklogAssessment = await assess_backlog_item(server, found, body.item)
    except DraftError as exc:
        raise HTTPException(502, str(exc)) from exc
    if assessment.status == "needs_discussion":
        return {
            "status": "needs_discussion",
            "reason": assessment.reason,
            **({"notices": assessment.notices} if assessment.notices else {}),
        }

    item, was_created = _create_imported_item(
        server,
        found,
        p,
        integration=integration,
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
        **({"notices": assessment.notices} if assessment.notices else {}),
        "item": service.view(
            server.db,
            server.home,
            item,
            sample_data=server.config.server.sample_data,
        ),
    }
