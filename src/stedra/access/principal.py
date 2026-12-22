"""Who is asking, and whether their role lets them do it."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from stedra.access import audit, members
from stedra.access.models import Role
from stedra.core.db import Database
from stedra.core.models import Repo

ADMIN: Literal["admin"] = "admin"  # server-wide, from auth.admin_groups


@dataclass(frozen=True)
class Principal:
    id: str
    name: str
    email: str | None
    is_admin: bool
    kind: Literal["person", "service", "local", "scheduler"]


SCHEDULER = Principal("scheduler", "scheduler", None, True, "scheduler")
SERVICE = Principal("service", "service", None, True, "service")  # the shared token
LOCAL = Principal("local", "local", None, True, "local")  # no sign-in configured


class Action(StrEnum):
    VIEW = "view"
    WORK = "work"
    APPROVE = "approve"
    MANAGE_MEMBERS = "manage_members"
    REPO_SETTINGS = "repo_settings"
    READ_REPO_AUDIT = "read_repo_audit"
    ADMIN = "admin"

    @property
    def label(self) -> str:
        return _LABELS[self]


# the lowest role that may act (None: anyone signed in)
NEEDS: dict[Action, Role | Literal["admin"] | None] = {
    Action.VIEW: None,
    Action.WORK: Role.MEMBER,
    Action.APPROVE: Role.TECH_LEAD,
    Action.MANAGE_MEMBERS: Role.SUPERUSER,
    Action.REPO_SETTINGS: Role.SUPERUSER,
    Action.READ_REPO_AUDIT: Role.SUPERUSER,
    Action.ADMIN: ADMIN,
}

_LABELS = {
    Action.VIEW: "This",
    Action.WORK: "Changing work",
    Action.APPROVE: "Approving",
    Action.MANAGE_MEMBERS: "Managing members",
    Action.REPO_SETTINGS: "Changing repo settings",
    Action.READ_REPO_AUDIT: "Reading the audit",
    Action.ADMIN: "This",
}


class Forbidden(Exception):
    """The caller's role does not allow the action; the message says which role does."""


def can(db: Database, p: Principal, action: Action, repo_id: str | None) -> bool:
    """Whether ``p`` may do ``action`` on the repo (``repo_id`` None: on any repo)."""
    needed = NEEDS[action]
    if p.is_admin or needed is None:
        return True
    if not isinstance(needed, Role):  # Admin only
        return False
    if repo_id is None:
        held = list(members.roles_of(db, p.id).values())
    else:
        role = members.role_of(db, p.id, repo_id)
        held = [role] if role is not None else []
    return any(r.rank >= needed.rank for r in held)


def require(db: Database, p: Principal, action: Action, repo: Repo | None) -> None:
    """Refuse (and audit the refusal) unless ``p`` may do ``action`` on ``repo``."""
    repo_id = repo.id if repo is not None else None
    if can(db, p, action, repo_id):
        return
    audit.record(
        db,
        actor_id=p.id,
        actor_name=p.name,
        action=f"denied:{action}",
        repo_id=repo_id,
        result="denied",
    )
    raise Forbidden(refusal(action, repo))


def refusal(action: Action, repo: Repo | None) -> str:
    """``"Approving needs the Tech lead role on app"``."""
    needed = NEEDS[action]
    if not isinstance(needed, Role):
        return f"{action.label} needs the Admin role"
    where = f" on {repo.name}" if repo is not None else ""
    return f"{action.label} needs the {needed.label} role{where}"
