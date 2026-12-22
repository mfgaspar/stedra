"""Persistence operations for repo-scoped provider integrations."""

from __future__ import annotations

from compose.access.models import RepoIntegration
from compose.core import store
from compose.core.db import Database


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
