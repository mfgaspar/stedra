"""The work item record and the fixed values its fields take."""

from __future__ import annotations

from datetime import datetime
from typing import Any, ClassVar, Literal, get_args

from pydantic import (
    AnyHttpUrl,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from compose.core.db import utcnow
from compose.core.models import Record

ItemType = Literal["feature", "bug"]
Priority = Literal["P0", "P1", "P2"]
StartMode = Literal["manual", "auto"]
EngineName = Literal["auto", "claude", "copilot", "cursor", "codex", "antigravity"]
ENGINE_NAMES: tuple[str, ...] = get_args(EngineName)
Source = Literal["manual", "jira", "azure_devops", "github", "webhook", "rest"]

# the workflow switches a work item may set; a stored item's other keys (older switches) are
# dropped when it is read
INPUTS = frozenset({"with_checklist"})
WORKFLOWS: dict[str, str] = {"feature": "automated", "bug": "bugfix"}  # the default per type
LABELS: dict[str, str] = {"feature": "feat/", "bug": "fix/"}
_HTTP_URL = TypeAdapter(AnyHttpUrl)


class WorkItem(Record):
    TABLE: ClassVar[str] = "work_items"
    JSON_FIELDS: ClassVar[frozenset[str]] = frozenset({"inputs", "run_ids"})

    id: str  # "CB-<n>"
    number: int
    repo_id: str
    type: ItemType
    title: str
    spec: str
    priority: Priority = "P2"
    start_mode: StartMode = "manual"
    queued: bool = False
    engine: EngineName = "auto"
    workflow: str = ""  # the workflow it runs; blank: its type's default
    inputs: dict[str, bool] = Field(default_factory=dict)
    source: Source = "manual"
    source_integration_id: str | None = None
    source_key: str | None = None
    source_url: str | None = None
    created_by: str
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    feature_id: str | None = None
    run_ids: list[str] = Field(default_factory=list)  # oldest first
    start_error: str | None = None  # why an automatic start was refused
    abort_reason: str | None = None
    aborted_by: str | None = None
    archived: bool = False
    manually_completed: bool = False

    @field_validator("inputs")
    @classmethod
    def _known_inputs(cls, value: dict[str, bool]) -> dict[str, bool]:
        return {k: v for k, v in value.items() if k in INPUTS}

    @field_validator("source_url")
    @classmethod
    def _valid_source_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return str(_HTTP_URL.validate_python(value))
        except ValidationError as exc:
            raise ValueError("source_url must be an absolute HTTP(S) URL") from exc

    @model_validator(mode="before")
    @classmethod
    def _default_workflow(cls, data: Any) -> Any:
        if isinstance(data, dict) and not data.get("workflow"):
            return {**data, "workflow": WORKFLOWS.get(data.get("type", ""), "")}
        return data

    @property
    def label(self) -> str:
        return LABELS[self.type]

    @property
    def latest_run_id(self) -> str | None:
        return self.run_ids[-1] if self.run_ids else None
