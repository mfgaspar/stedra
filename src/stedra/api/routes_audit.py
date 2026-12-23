"""Reading and exporting the audit trail. (No postponed annotations: FastAPI reads them.)"""

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response

from stedra.access import audit, members
from stedra.access.models import AuditEntry, Role
from stedra.access.principal import Action, can
from stedra.api.deps import P, S
from stedra.core.db import format_ts
from stedra.repos import registry

router = APIRouter(tags=["audit"])


def _entry(e: AuditEntry) -> dict[str, Any]:
    return {
        "id": e.id, "ts": format_ts(e.ts), "actor_id": e.actor_id, "actor_name": e.actor_name,
        "action": e.action, "repo_id": e.repo_id, "work_item_id": e.work_item_id,
        "run_id": e.run_id, "detail": e.detail, "result": e.result,
    }  # fmt: skip


@router.get("/audit", response_model=None)
def read_audit(
    server: S,
    p: P,
    repo: str | None = None,
    user: str | None = Query(None, description="Actor id."),
    action: str | None = None,
    work_item: str | None = Query(None, description="A work item key, `CB-<n>`."),
    since: datetime | None = None,
    until: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    before: str | None = Query(None, description="An entry id: only older entries."),
    format: Literal["json", "csv"] = "json",
) -> Any:
    """The audit trail, newest first. An admin sees everything; anyone else sees their own
    entries (in any repo), every entry of the repos where they are Superuser, and fallback
    entries for runs they may read. `repo` narrows to one repo: all of its entries for its
    Superusers, only the caller's own entries and visible run fallbacks there for anyone else.
    A full page sets
    `next`, the id to pass as `before` for the following page. `format=csv` downloads the
    page as `stedra-audit.csv` instead, with `next` in the `X-Next-Before` header."""
    repo_ids: set[str] | None = None
    or_actor: str | None = None
    or_actor_repo_ids: set[str] | None = None
    fallback_repo_ids: set[str] = set()
    if repo is not None:
        found = registry.get_repo(server.db, repo)
        repo_ids = {found.id}
        if not can(server.db, p, Action.READ_REPO_AUDIT, found.id):
            # Not a Superuser there: only their own entries and linked run fallbacks.
            repo_ids = set()
            or_actor = p.id
            or_actor_repo_ids = {found.id}
            if can(server.db, p, Action.VIEW, found.id):
                fallback_repo_ids = {found.id}
    elif not p.is_admin:
        roles = members.roles_of(server.db, p.id)
        repo_ids = {r for r, role in roles.items() if role == Role.SUPERUSER}
        or_actor = p.id
        fallback_repo_ids = {
            found.id
            for found in registry.list_repos(server.db)
            if can(server.db, p, Action.VIEW, found.id)
        }
    entries = audit.query(
        server.db, repo_ids=repo_ids, actor_id=user, action=action, since=since, until=until,
        work_item_id=work_item.upper() if work_item else None, limit=limit, before=before,
        or_actor_id=or_actor, or_actor_repo_ids=or_actor_repo_ids,
        or_action_actor=("stedra", "execution_fallback") if fallback_repo_ids else None,
        or_action_repo_ids=fallback_repo_ids, or_action_linked_run=True,
    )  # fmt: skip
    next_id = entries[-1].id if len(entries) == limit else None
    if format == "csv":
        headers = {"Content-Disposition": 'attachment; filename="stedra-audit.csv"'}
        if next_id is not None:
            headers["X-Next-Before"] = next_id
        return Response(audit.to_csv(entries), media_type="text/csv", headers=headers)
    return {"entries": [_entry(e) for e in entries], "next": next_id}
