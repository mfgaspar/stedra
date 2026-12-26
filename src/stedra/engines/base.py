"""The boundary between stedra and a coding engine.

The core never talks to Claude Code (or any other engine) directly: it starts an
:class:`EngineRun` through an :class:`Engine` adapter, consumes its events, and reads the
final :class:`EngineResult`.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable


@dataclass(frozen=True)
class EngineTask:
    """Run a skill (``/name args``) or send an inline prompt."""

    kind: Literal["skill", "prompt"]
    text: str  # skill name, or the prompt
    args: str | None = None

    @classmethod
    def skill(cls, name: str, args: str | None = None) -> EngineTask:
        return cls("skill", name, args)

    @classmethod
    def prompt(cls, text: str) -> EngineTask:
        return cls("prompt", text)

    @property
    def label(self) -> str:
        if self.kind == "skill":
            return f"/{self.text}" + (f" {self.args}" if self.args else "")
        return self.text


@dataclass(frozen=True)
class EngineOptions:
    model: str | None = None
    reasoning_effort: str | None = None
    max_turns: int | None = None
    max_cost_usd: float | None = None  # budget for this task (step limit or what the run has left)
    # max_cost_usd comes from the server's default, not from the workflow or step
    default_budget: bool = False
    engine_options: dict[str, Any] = field(default_factory=dict)
    env: dict[str, str] = field(default_factory=dict)
    # where the engine appends its whole session, one JSON object per line (kept for good)
    transcript: Path | None = None
    # an earlier session to continue (its id); only engines with resumes_sessions honour it
    resume_session: str | None = None


def skill_file(
    cwd: Path, project: Sequence[str], personal: Sequence[str], name: str
) -> Path | None:
    """A skill's SKILL.md, from the first project then personal folder that has it. A
    repository's own must stay inside its checkout: a link out of it is not a skill (its text
    goes to a model and into the transcript)."""
    for folder in project:
        file = cwd / folder / name / "SKILL.md"
        if file.is_file() and file.resolve().is_relative_to(cwd.resolve()):
            return file
    for folder in personal:
        file = Path.home() / folder / name / "SKILL.md"
        if file.is_file():
            return file
    return None


class Transcript:
    """Appends one JSON object per line, flushed as it goes, so a stopped or killed engine
    keeps everything it did up to that point. Without a path it writes nothing."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, entry: dict[str, Any]) -> None:
        if self.path is not None:
            self.write_raw(json.dumps(entry, default=str))

    def write_raw(self, line: str) -> None:
        if self.path is not None:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line.rstrip("\n") + "\n")


@dataclass(frozen=True)
class Usage:
    """Cumulative usage so far in one engine run."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    turns: int = 0
    # While a run goes, what it has cost so far at list price (cost_usd arrives at the end).
    # For display only.
    estimated_cost_usd: float = 0.0


@dataclass(frozen=True)
class MessageEvent:
    text: str
    kind: Literal["message"] = "message"


@dataclass(frozen=True)
class ProgressEvent:
    stage: Literal["thinking", "intent", "skill"]
    label: str | None = None
    # the agent's own words for this stage (a reasoning summary); display-only, may be absent
    detail: str | None = None
    kind: Literal["progress"] = "progress"


@dataclass(frozen=True)
class PlanItem:
    text: str
    status: Literal["pending", "in_progress", "completed"] = "pending"


@dataclass(frozen=True)
class PlanEvent:
    """The agent's current plan (its to-do list); each event replaces the previous plan."""

    items: tuple[PlanItem, ...]
    kind: Literal["plan"] = "plan"


@dataclass(frozen=True)
class ToolCallEvent:
    call_id: str
    name: str
    input: dict[str, Any]
    # the tool call of the subagent that made this call, when it is not the main agent
    parent_call_id: str | None = None
    kind: Literal["tool_call"] = "tool_call"


@dataclass(frozen=True)
class ToolResultEvent:
    call_id: str
    output: str
    is_error: bool = False
    duration_ms: int | None = None
    kind: Literal["tool_result"] = "tool_result"


@dataclass(frozen=True)
class TextDeltaEvent:
    """A piece of the reply the agent is writing. Display-only: the finished reply still
    arrives as one :class:`MessageEvent`, and the transcript keeps every raw delta."""

    message_id: str
    text: str
    kind: Literal["text_delta"] = "text_delta"


@dataclass(frozen=True)
class NoticeEvent:
    """Something about the run the person should know: the model answering, MCP servers, a
    permission denial, a limit reached, a warning. Display-only."""

    category: Literal["model", "mcp", "denied", "limit", "warning"]
    label: str
    detail: str | None = None
    severity: Literal["info", "warning", "error"] = "info"
    kind: Literal["notice"] = "notice"


@dataclass(frozen=True)
class TaskEvent:
    """A background task or subagent: it starts, then ends completed, failed or stopped."""

    task_id: str
    description: str
    state: Literal["running", "completed", "failed", "stopped"]
    summary: str | None = None
    tool_uses: int | None = None
    duration_ms: int | None = None
    kind: Literal["task"] = "task"


@dataclass(frozen=True)
class UsageEvent:
    usage: Usage
    kind: Literal["usage_update"] = "usage_update"


EngineEvent = (
    MessageEvent
    | ProgressEvent
    | PlanEvent
    | ToolCallEvent
    | ToolResultEvent
    | NoticeEvent
    | TaskEvent
    | TextDeltaEvent
    | UsageEvent
)


@dataclass(frozen=True)
class EngineResult:
    status: Literal["completed", "failed", "stopped"]
    usage: Usage = field(default_factory=Usage)
    session_id: str | None = None
    final_text: str = ""
    duration_ms: int = 0
    error: str | None = None
    model: str | None = None


class EngineRun(Protocol):
    """One engine invocation in progress."""

    def events(self) -> AsyncIterator[EngineEvent]:
        """Events as they happen. Iteration ends when the engine finishes."""
        ...

    @property
    def result(self) -> EngineResult:
        """Available once :meth:`events` is exhausted (or after :meth:`stop`)."""
        ...

    async def stop(self) -> None:
        """Ask the engine to stop as soon as possible (limits, abort, timeout)."""
        ...


@runtime_checkable
class Engine(Protocol):
    name: str
    resumes_sessions: bool  # can continue an earlier session by id (EngineOptions.resume_session)

    def start(self, task: EngineTask, cwd: Path, options: EngineOptions) -> EngineRun: ...

    def install(self, path: Path, *, worktree: bool = False) -> list[Path]:
        """Put this engine's skills in place under ``path``; return files written.

        ``worktree=True`` is a run worktree: files the repo already commits are left as
        they are, and the ones Stedra adds are hidden from git.
        """
        ...

    def check(self) -> list[str]:
        """Problems that prevent using this engine (empty when ready)."""
        ...

    def available_models(self) -> tuple[frozenset[str] | None, str | None]:
        """Return models from authoritative, non-interactive CLI metadata, if supported."""
        ...


STALL_SECONDS = 120.0


async def with_stall_notices(
    events: AsyncIterator[EngineEvent], after: float = STALL_SECONDS
) -> AsyncIterator[EngineEvent]:
    """Pass ``events`` through, adding a warning NoticeEvent each time ``after`` seconds go by
    without one, so a hung engine shows as quiet-for-N-minutes instead of looking busy."""
    pending: asyncio.Task[EngineEvent] | None = None
    idle = 0.0
    try:
        while True:
            if pending is None:
                pending = asyncio.ensure_future(events.__anext__())
            done, _ = await asyncio.wait({pending}, timeout=after)
            if not done:
                idle += after
                minutes = round(idle / 60, 1)
                shown = f"{minutes:g}m" if idle >= 60 else f"{idle:g}s"
                yield NoticeEvent(
                    "warning",
                    f"No activity for {shown}",
                    "The engine is still running but has sent nothing. It may be stuck; "
                    "abort and retry if this continues.",
                    "warning",
                )
                continue
            task, pending, idle = pending, None, 0.0
            try:
                yield task.result()
            except StopAsyncIteration:
                return
    finally:
        if pending is not None:
            pending.cancel()
