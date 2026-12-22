"""Records for users, repo roles, the audit trail and per-repo settings."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, ClassVar, Literal

from pydantic import Field

from compose.core.db import utcnow
from compose.core.ids import new_id
from compose.core.models import Record


class Role(StrEnum):
    MEMBER = "member"
    TECH_LEAD = "tech_lead"
    SUPERUSER = "superuser"

    @property
    def rank(self) -> int:
        return _RANKS[self]

    @property
    def label(self) -> str:
        return _LABELS[self]


_RANKS = {Role.MEMBER: 0, Role.TECH_LEAD: 1, Role.SUPERUSER: 2}
_LABELS = {Role.MEMBER: "Member", Role.TECH_LEAD: "Tech lead", Role.SUPERUSER: "Superuser"}


class User(Record):
    TABLE: ClassVar[str] = "users"

    id: str  # "<issuer>|<sub>"
    sub: str
    issuer: str
    email: str | None = None
    email_verified: bool = False  # only a verified email claims pending roles
    name: str
    created_at: datetime = Field(default_factory=utcnow)
    last_seen: datetime | None = None


class RepoMember(Record):
    """A role on one repo, for a signed-in user or (pending) for an email."""

    TABLE: ClassVar[str] = "repo_members"

    id: str = Field(default_factory=lambda: new_id("mem"))
    repo_id: str
    user_id: str | None = None
    email: str | None = None
    role: Role
    added_by: str
    added_at: datetime = Field(default_factory=utcnow)


class AuditEntry(Record):
    TABLE: ClassVar[str] = "audit"
    JSON_FIELDS: ClassVar[frozenset[str]] = frozenset({"detail"})

    id: str = Field(default_factory=lambda: new_id("aud"))
    ts: datetime = Field(default_factory=utcnow)
    actor_id: str
    actor_name: str
    action: str
    repo_id: str | None = None
    work_item_id: str | None = None
    run_id: str | None = None
    detail: dict[str, Any] = Field(default_factory=dict)
    result: Literal["ok", "denied"] = "ok"


class RepoIntegration(Record):
    """A provider connection configured for one repo."""

    TABLE: ClassVar[str] = "repo_integrations"
    JSON_FIELDS: ClassVar[frozenset[str]] = frozenset({"config"})

    id: str = Field(default_factory=lambda: new_id("int"))
    repo_id: str
    kind: str
    name: str
    config: dict[str, Any] = Field(default_factory=dict)
    secret_env: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class RepoSettings(Record):
    TABLE: ClassVar[str] = "repo_settings"
    PK: ClassVar[str] = "repo_id"

    repo_id: str
    test_command: str | None = None
    allowed_tools: str = ""
    default_engine: str = "auto"
    feature_workflow: str = "automated"  # what a new feature runs unless it picks another
    bug_workflow: str = "bugfix"  # what a new bug runs unless it picks another

    @classmethod
    def from_row(cls, row: Any) -> RepoSettings:
        """Ignore the retired column retained in SQLite for compatibility."""
        return super().from_row(
            {
                key: row[key]
                for key in row.keys()  # noqa: SIM118 - Row only supports .keys()
                if key != "backlog_providers_json"
            }
        )
