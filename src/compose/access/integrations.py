"""Persistence operations for repo-scoped provider integrations."""

from __future__ import annotations

from typing import cast

from compose.access.models import RepoIntegration
from compose.core import store
from compose.core.db import Database
from compose.workitems.integrations.cli_auth import provider_cli_available
from compose.workitems.integrations.config import IntegrationError, IntegrationKind, parse_config
from compose.workitems.integrations.secrets import resolve_secret


def list_for_repo(db: Database, repo_id: str) -> list[RepoIntegration]:
    """List a repo's integrations in creation order."""
    return store.select(db, RepoIntegration, "repo_id = ?", (repo_id,), "created_at, id")


def get_for_repo(db: Database, repo_id: str, integration_id: str) -> RepoIntegration | None:
    """Get an integration only when it belongs to the requested repo."""
    found = store.select(
        db,
        RepoIntegration,
        "repo_id = ? AND id = ?",
        (repo_id, integration_id),
    )
    return found[0] if found else None


def save(db: Database, integration: RepoIntegration) -> None:
    """Insert or update an integration."""
    if store.get(db, RepoIntegration, integration.id) is None:
        store.insert(db, integration)
    else:
        store.update(db, integration)


def delete_for_repo(db: Database, repo_id: str, integration_id: str) -> bool:
    """Delete a repo's integration without affecting imported work items."""
    result = db.execute(
        "DELETE FROM repo_integrations WHERE repo_id = ? AND id = ?",
        (repo_id, integration_id),
    )
    return result.rowcount == 1


def is_complete(integration: RepoIntegration) -> bool:
    """Whether an integration has valid configuration and a configured credential source."""
    try:
        parse_config(cast(IntegrationKind, integration.kind), integration.config)
        secret = resolve_secret(integration.secret_env, required=False)
    except IntegrationError:
        return False
    if integration.kind == "webhook":
        return integration.secret_env is None or secret is not None
    return secret is not None or provider_cli_available(cast(IntegrationKind, integration.kind))
