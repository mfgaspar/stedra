"""Persistence operations for repo-scoped provider integrations."""

from __future__ import annotations

from typing import cast

from stedra.access.models import RepoIntegration
from stedra.core import store
from stedra.core.db import Database
from stedra.workitems.integrations.access import IntegrationAccess
from stedra.workitems.integrations.cli_auth import provider_cli_available
from stedra.workitems.integrations.config import IntegrationError, IntegrationKind, parse_config
from stedra.workitems.integrations.secrets import resolve_secret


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


def is_complete(integration: RepoIntegration, access: IntegrationAccess) -> bool:
    """Whether an integration has valid configuration and a credential source that is
    configured and its project's to use."""
    try:
        parse_config(cast(IntegrationKind, integration.kind), integration.config)
        access.check_secret(integration.secret_env)
        secret = resolve_secret(integration.secret_env, required=False)
        cli = access.allows_cli(integration)
    except IntegrationError:
        return False
    if integration.kind == "webhook":
        return integration.secret_env is None or secret is not None
    return secret is not None or (
        cli and provider_cli_available(cast(IntegrationKind, integration.kind))
    )
