"""Sign-in, roles and settings: ``/server`` (and its settings), ``/me``, ``/users``, each
repo's members and settings. (No postponed annotations: FastAPI reads them.)"""

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from compose import __version__
from compose.access import audit, members, settings
from compose.access.members import LastSuperuser
from compose.access.models import RepoSettings, Role, User
from compose.access.principal import Action, require
from compose.api.deps import P, S
from compose.core import store
from compose.core.db import Database
from compose.repos import registry
from compose.workitems import service as work_items
from compose.workitems.models import EngineName
from compose.workitems.providers import available_provider_ids
from compose.workitems.scheduler import slots_in_use

router = APIRouter()


class SetMember(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Role


@router.get("/server", tags=["server"])
def server_info(server: S) -> dict[str, Any]:
    """What a client needs to connect: the server's name and version, where to sign in and
    whether it serves sample data (backlogs, scores). Needs no sign-in."""
    auth = server.config.auth
    enabled = server.verifier is not None
    return {
        "name": server.config.server.name,
        "version": __version__,
        "auth": {
            "enabled": enabled,
            "issuer": auth.issuer if enabled else None,
            "client_id": auth.public_client_id if enabled else None,
        },
        "sample_data": server.config.server.sample_data,
    }


class ServerSettings(BaseModel):
    capacity: int = Field(
        ge=settings.MIN_CAPACITY,
        le=settings.MAX_CAPACITY,
        description="How many work item runs may be created or running at once.",
    )


class RepoSettingsBody(BaseModel):
    test_command: str | None = Field(
        None, description="The command that runs the repo's tests; a bug needs one to start."
    )
    allowed_tools: str | None = Field(None, description="Tools the engine may use in runs.")
    default_engine: EngineName | None = Field(
        None, description="The engine for items whose engine is `auto`."
    )
    feature_workflow: str | None = Field(
        None, description="The workflow a new feature runs unless it picks another."
    )
    bug_workflow: str | None = Field(
        None, description="The workflow a new bug runs unless it picks another."
    )
    backlog_providers: list[str] | None = Field(
        None, description="Server-provisioned backlog sources enabled for this project."
    )


def _server_settings(server: S) -> dict[str, Any]:
    return {
        "capacity": settings.get_capacity(server.db, server.config),
        "slots_in_use": slots_in_use(server.db),
    }


@router.get("/server/settings", tags=["server"])
def server_settings_get(server: S, p: P) -> dict[str, Any]:
    """Capacity (how many work item runs may be created or running at once) and the slots
    in use now (paused runs don't hold one)."""
    return _server_settings(server)


@router.put("/server/settings", tags=["server"])
def server_settings_put(body: ServerSettings, server: S, p: P) -> dict[str, Any]:
    """Change capacity (1 to 50). Admin. The scheduler starts waiting auto items at once
    if slots freed up."""
    require(server.db, p, Action.ADMIN, None)
    settings.set_capacity(server.db, body.capacity)
    audit.record(
        server.db, actor_id=p.id, actor_name=p.name, action="server_settings",
        detail={"capacity": body.capacity},
    )  # fmt: skip
    server.scheduler.wake()
    return _server_settings(server)


def _repo_settings_json(found: RepoSettings) -> dict[str, Any]:
    return found.model_dump(mode="json", exclude={"repo_id"})


@router.get("/repos/{repo}/settings", tags=["repos"])
def repo_settings_get(repo: str, server: S, p: P) -> dict[str, Any]:
    """The repo's test command, allowed tools, default engine and the workflow each type of
    work item runs by default."""
    found = registry.get_repo(server.db, repo)
    return _repo_settings_json(work_items.normalize_workflow_defaults(server.db, found))


@router.put("/repos/{repo}/settings", tags=["repos"])
def repo_settings_put(repo: str, body: RepoSettingsBody, server: S, p: P) -> dict[str, Any]:
    """Change the fields given; the others are kept (`test_command: null` clears it).
    Superuser."""
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.REPO_SETTINGS, found)
    current = work_items.normalize_workflow_defaults(server.db, found)
    given = body.model_dump(exclude_unset=True)
    if given.get("allowed_tools") is None:
        given.pop("allowed_tools", None)
    for name in ("default_engine", "feature_workflow", "bug_workflow"):
        if given.get(name) is None:
            given.pop(name, None)
    if given.get("backlog_providers") is None:
        given.pop("backlog_providers", None)
    if "backlog_providers" in given:
        selected = given["backlog_providers"]
        if len(selected) != len(set(selected)):
            raise HTTPException(422, "backlog_providers must not contain duplicate IDs")
        unavailable = sorted(set(selected) - available_provider_ids(server.config))
        if unavailable:
            raise HTTPException(
                422, f"Backlog sources are not provisioned by the server: {', '.join(unavailable)}"
            )
    for name in ("feature_workflow", "bug_workflow"):
        if name in given:
            try:
                item_type = "feature" if name == "feature_workflow" else "bug"
                work_items.check_workflow(found, given[name], item_type)
            except ValueError as exc:
                raise HTTPException(422, f"{name}: {exc}") from None
    changed = current.model_copy(update=given)
    settings.save_repo_settings(server.db, changed)
    shown = _repo_settings_json(changed)
    audit.record(
        server.db, actor_id=p.id, actor_name=p.name, action="repo_settings", repo_id=found.id,
        detail=shown,
    )  # fmt: skip
    return shown


@router.get("/me", tags=["access"])
def me(server: S, p: P) -> dict[str, Any]:
    """Who is asking, whether they are an Admin, and their role in each repo."""
    names = {r.id: r.name for r in registry.list_repos(server.db)}
    roles = members.roles_of(server.db, p.id) if p.kind == "person" else {}
    return {
        "id": p.id,
        "name": p.name,
        "email": p.email,
        "admin": p.is_admin,
        "kind": p.kind,
        "repos": {
            names[repo_id]: role.value for repo_id, role in roles.items() if repo_id in names
        },
    }


@router.get("/users", tags=["access"])
def list_users(server: S, p: P) -> list[dict[str, Any]]:
    """People who have signed in, for picking members (a Superuser of any repo, or Admin)."""
    require(server.db, p, Action.MANAGE_MEMBERS, None)
    return [
        u.model_dump(mode="json", include={"id", "name", "email", "last_seen"})
        for u in members.list_users(server.db)
    ]


@router.get("/repos/{repo}/members", tags=["access"])
def list_members(repo: str, server: S, p: P) -> list[dict[str, Any]]:
    """The repo's members, signed in and pending (added by email), highest role first."""
    found = registry.get_repo(server.db, repo)
    return members.list_members(server.db, found.id)


def _addressed(db: Database, user: str) -> tuple[str | None, str | None]:
    """``(user_id, email)`` for the member path's ``{user}``: a signed-in user's id, else an
    email (someone not signed in yet). 404 for anything else."""
    if store.get(db, User, user) is not None:
        return user, None
    if "@" in user:
        return None, user
    raise HTTPException(404, f"No user {user!r}; give an email to add someone not signed in yet")


def _current_role(
    db: Database, repo_id: str, user_id: str | None, email: str | None
) -> Role | None:
    """The role the addressed member holds on the repo now (by user id, or by email: a
    signed-in user's or a pending one's)."""
    email = email.strip().lower() if email else None
    for m in members.list_members(db, repo_id):
        if (user_id is not None and m["user_id"] == user_id) or (
            email is not None and (m["email"] or "").lower() == email
        ):
            return Role(m["role"])
    return None


@router.put("/repos/{repo}/members/{user:path}", tags=["access"])
def member_set(repo: str, user: str, body: SetMember, server: S, p: P) -> dict[str, Any]:
    """Give ``{user}`` (a user id from GET /users, or an email: the role binds when that
    person first signs in) a role on the repo, replacing their earlier one. Tech leads and
    Members need a Superuser; naming a Superuser, or changing a Superuser's role, needs
    Admin. 404 for a user id nobody signed in with."""
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.MANAGE_MEMBERS, found)
    user_id, email = _addressed(server.db, user)
    current = _current_role(server.db, found.id, user_id, email)
    if body.role is Role.SUPERUSER or current is Role.SUPERUSER:
        require(server.db, p, Action.ADMIN, found)
    member = members.set_role(
        server.db, found.id, user_id=user_id, email=email, role=body.role, added_by=p.name,
    )  # fmt: skip
    audit.record(
        server.db, actor_id=p.id, actor_name=p.name, action="member_set", repo_id=found.id,
        detail={"user_id": member.user_id, "email": member.email, "role": body.role.value},
    )  # fmt: skip
    data: dict[str, Any] = member.model_dump(mode="json")
    return data


@router.delete("/repos/{repo}/members/{user_id_or_email:path}", tags=["access"])
def member_remove(repo: str, user_id_or_email: str, server: S, p: P) -> dict[str, Any]:
    """Drop a member (by user id, or a pending one by email). 404 when none matches; 409 for
    the repo's last Superuser, unless an Admin asks."""
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.MANAGE_MEMBERS, found)
    try:
        removed = members.remove(server.db, found.id, user_id_or_email, allow_last=p.is_admin)
    except LastSuperuser as exc:
        raise HTTPException(409, f"{found.name} would be left without a Superuser") from exc
    if not removed:
        raise HTTPException(404, f"No member {user_id_or_email!r} on {found.name}")
    audit.record(
        server.db, actor_id=p.id, actor_name=p.name, action="member_remove", repo_id=found.id,
        detail={"member": user_id_or_email},
    )  # fmt: skip
    return {"removed": user_id_or_email}
