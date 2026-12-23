"""Durable records for the shared Intention Foundation Grill."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, ClassVar

from pydantic import Field

from stedra.core.db import utcnow
from stedra.core.models import Record


class GrillSessionStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class GrillCoverageMode(StrEnum):
    OPTIONAL = "optional"
    MANDATORY = "mandatory"


class GrillTurnStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    STOPPED = "stopped"
    NEEDS_RECONCILIATION = "needs_reconciliation"


class GrillEventKind(StrEnum):
    MESSAGE = "message"
    PROGRESS = "progress"
    ACTIVITY = "activity"
    STATUS = "status"
    ERROR = "error"
    USAGE = "usage"


class GrillSession(Record):
    TABLE: ClassVar[str] = "grill_sessions"
    JSON_FIELDS: ClassVar[frozenset[str]] = frozenset({"custom_document_paths"})

    id: str
    repo_id: str
    status: GrillSessionStatus = GrillSessionStatus.ACTIVE
    version: int = 0
    intention: str
    preset: str
    custom_document_paths: list[str] | None = None
    coverage_mode: GrillCoverageMode = GrillCoverageMode.OPTIONAL
    engine: str
    model: str | None = None
    requested_engine: str | None = None
    requested_model: str | None = None
    engine_session_id: str | None = None
    branch: str
    worktree_path: str
    created_by: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    archived_at: datetime | None = None


class GrillTurn(Record):
    TABLE: ClassVar[str] = "grill_turns"
    JSON_FIELDS: ClassVar[frozenset[str]] = frozenset({"payload", "result"})

    id: str
    session_id: str
    seq: int
    key: str
    status: GrillTurnStatus = GrillTurnStatus.QUEUED
    payload: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class GrillAttachment(Record):
    TABLE: ClassVar[str] = "grill_attachments"

    id: str
    session_id: str
    relative_path: str
    worktree_path: str
    size: int
    content_type: str | None = None
    created_by: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class GrillEvent(Record):
    TABLE: ClassVar[str] = "grill_events"
    JSON_FIELDS: ClassVar[frozenset[str]] = frozenset({"payload"})

    id: str
    session_id: str
    seq: int
    kind: GrillEventKind
    payload: dict[str, Any] = Field(default_factory=dict)
    by: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
