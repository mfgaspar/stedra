"""Project-owned backlog integrations. (No postponed annotations: FastAPI reads them.)"""

from typing import Any

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from stedra.access import audit, integrations
from stedra.access.models import RepoIntegration
from stedra.access.principal import Action, Principal, require
from stedra.api.deps import P, S
from stedra.core.db import utcnow
from stedra.repos import registry
from stedra.workitems.integrations import (
    IntegrationAccess,
    IntegrationError,
    IntegrationKind,
    access_for,
    test_connection,
)
from stedra.workitems.integrations.config import parse_config, validate_secret_env
from stedra.workitems.integrations.secrets import resolve_secret

router = APIRouter(tags=["integrations"])


class IntegrationBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: IntegrationKind
    name: str = Field(min_length=1)
    config: dict[str, Any]
    secret_env: str | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value


def _validated(body: IntegrationBody, access: IntegrationAccess) -> IntegrationBody:
    try:
        parse_config(body.kind, body.config)
        validate_secret_env(body.secret_env)
        access.check_secret(body.secret_env)
    except IntegrationError as exc:
        raise HTTPException(422, str(exc)) from None
    return body


def _shown(integration: RepoIntegration, access: IntegrationAccess) -> dict[str, Any]:
    return {
        "id": integration.id,
        "kind": integration.kind,
        "name": integration.name,
        "config": integration.config,
        "secret_env": integration.secret_env,
        "complete": integrations.is_complete(integration, access),
    }


def _record(
    server: S,
    principal: Principal,
    action: str,
    repo_id: str,
    integration_id: str,
    kind: str,
) -> None:
    audit.record(
        server.db,
        actor_id=principal.id,
        actor_name=principal.name,
        action=f"repo_integration_{action}",
        repo_id=repo_id,
        detail={"integration_id": integration_id, "kind": kind},
    )


@router.get("/repos/{repo}/integrations")
def list_integrations(repo: str, server: S, p: P) -> list[dict[str, Any]]:
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.REPO_SETTINGS, found)
    access = access_for(server.config, found.name)
    return [_shown(item, access) for item in integrations.list_for_repo(server.db, found.id)]


@router.post("/repos/{repo}/integrations", status_code=201)
def create_integration(repo: str, body: IntegrationBody, server: S, p: P) -> dict[str, str]:
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.REPO_SETTINGS, found)
    access = access_for(server.config, found.name)
    validated = _validated(body, access)
    integration = RepoIntegration(
        repo_id=found.id,
        kind=validated.kind,
        name=validated.name,
        config=validated.config,
        secret_env=validated.secret_env,
    )
    integrations.save(server.db, integration)
    _record(server, p, "create", found.id, integration.id, integration.kind)
    return {"id": integration.id}


@router.put("/repos/{repo}/integrations/{integration_id}")
def update_integration(
    repo: str,
    integration_id: str,
    body: IntegrationBody,
    server: S,
    p: P,
) -> dict[str, Any]:
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.REPO_SETTINGS, found)
    current = integrations.get_for_repo(server.db, found.id, integration_id)
    if current is None:
        raise HTTPException(404, "Integration not found")
    access = access_for(server.config, found.name)
    validated = _validated(body, access)
    updated = current.model_copy(
        update={
            "kind": validated.kind,
            "name": validated.name,
            "config": validated.config,
            "secret_env": validated.secret_env,
            "updated_at": utcnow(),
        }
    )
    integrations.save(server.db, updated)
    _record(server, p, "update", found.id, updated.id, updated.kind)
    return _shown(updated, access)


@router.delete("/repos/{repo}/integrations/{integration_id}", status_code=204)
def delete_integration(repo: str, integration_id: str, server: S, p: P) -> Response:
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.REPO_SETTINGS, found)
    integration = integrations.get_for_repo(server.db, found.id, integration_id)
    if integration is None or not integrations.delete_for_repo(
        server.db, found.id, integration_id
    ):
        raise HTTPException(404, "Integration not found")
    _record(server, p, "delete", found.id, integration.id, integration.kind)
    return Response(status_code=204)


@router.post("/repos/{repo}/integrations/{integration_id}/test")
def test_integration(repo: str, integration_id: str, server: S, p: P) -> dict[str, Any]:
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.REPO_SETTINGS, found)
    integration = integrations.get_for_repo(server.db, found.id, integration_id)
    if integration is None:
        raise HTTPException(404, "Integration not found")
    try:
        test_connection(integration, access_for(server.config, found.name))
    except IntegrationError as exc:
        message = str(exc)
        try:
            secret = resolve_secret(integration.secret_env, required=False)
        except IntegrationError:
            secret = None
        if secret:
            message = message.replace(secret, "[REDACTED]")
        result = {"ok": False, "error": message}
    except Exception:
        result = {"ok": False, "error": "Connection test failed"}
    else:
        result = {"ok": True}
    _record(server, p, "test", found.id, integration.id, integration.kind)
    return result


@router.get("/repos/{repo}/backlog/providers")
def backlog_providers(repo: str, server: S, p: P) -> list[dict[str, Any]]:
    """Complete project connections safe to show participants."""
    found = registry.get_repo(server.db, repo)
    access = access_for(server.config, found.name)
    return [
        {
            "id": integration.id,
            "kind": integration.kind,
            "name": integration.name,
            "complete": True,
        }
        for integration in integrations.list_for_repo(server.db, found.id)
        if integrations.is_complete(integration, access)
    ]
