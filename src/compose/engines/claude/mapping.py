"""Turn Claude Code output into Stedra engine events and a final result.

Two sources share one mapping: Claude Agent SDK messages and the JSON lines of
``claude -p --output-format stream-json``, which carry the same fields.
"""

from __future__ import annotations

import dataclasses
import json
import time
from dataclasses import dataclass, field
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ResultMessage,
    StreamEvent,
    SystemMessage,
    TextBlock,
    ThinkingBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from compose.engines.base import (
    EngineEvent,
    EngineResult,
    MessageEvent,
    NoticeEvent,
    PlanEvent,
    PlanItem,
    ProgressEvent,
    TaskEvent,
    TextDeltaEvent,
    ToolCallEvent,
    ToolResultEvent,
    Usage,
    UsageEvent,
)
from compose.engines.claude.pricing import estimate


def _int(data: dict[str, Any] | None, key: str) -> int:
    value = (data or {}).get(key)
    return int(value) if isinstance(value, int | float) else 0


def _tool_output(content: object) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return json.dumps(content, default=str)
    parts: list[str] = []
    for item in content:
        if isinstance(item, dict) and item.get("type") == "text":
            parts.append(str(item.get("text", "")))
        else:
            parts.append(json.dumps(item, default=str))
    return "\n".join(parts)


_BLOCK_TYPES = {
    TextBlock: "text",
    ThinkingBlock: "thinking",
    ToolUseBlock: "tool_use",
    ToolResultBlock: "tool_result",
}


def _block(block: object) -> object:
    if dataclasses.is_dataclass(block) and not isinstance(block, type):
        return {"type": _BLOCK_TYPES.get(type(block), type(block).__name__), **_plain(block)}
    return block


def _plain(value: object) -> dict[str, Any]:
    assert dataclasses.is_dataclass(value) and not isinstance(value, type)
    return {f.name: getattr(value, f.name) for f in dataclasses.fields(value)}


def as_stream_json(message: object) -> dict[str, Any]:
    """An SDK message in the shape of a ``claude -p --output-format stream-json`` line, so
    both transports keep the same transcript."""
    if isinstance(message, AssistantMessage | UserMessage):
        fields = _plain(message)
        content = fields.pop("content")
        if not isinstance(content, str):
            content = [_block(b) for b in content]
        body: dict[str, Any] = {"role": "assistant", "content": content}
        if isinstance(message, AssistantMessage):
            body.update(model=message.model, id=message.message_id, usage=message.usage)
        else:
            body["role"] = "user"
        kind = "assistant" if isinstance(message, AssistantMessage) else "user"
        return {"type": kind, "message": body, **fields}
    if isinstance(message, SystemMessage):
        return {"type": "system", "subtype": message.subtype, **message.data}
    if isinstance(message, ResultMessage):
        return {"type": "result", **_plain(message)}
    if isinstance(message, StreamEvent):
        return {"type": "stream_event", **_plain(message)}
    if dataclasses.is_dataclass(message) and not isinstance(message, type):
        return {"type": type(message).__name__, **_plain(message)}
    return {"type": type(message).__name__, "repr": repr(message)}


_TERMINAL_REASONS = {
    "max_turns": "Turn limit reached",
    "max_budget_usd": "Cost budget reached",
    "max_budget": "Cost budget reached",
    "prompt_too_long": "The conversation grew too long for the model",
    "model_error": "The model reported an error",
    "blocking_limit": "A usage limit was reached",
}


def _short(value: object, limit: int = 160) -> str:
    return " ".join(str(value).split())[:limit] if isinstance(value, str | int | float) else ""


def _denial_notice(denial: object) -> NoticeEvent | None:
    if not isinstance(denial, dict):
        return None
    tool = _short(denial.get("tool_name")) or "a tool"
    tool_input = denial.get("tool_input")
    target = ""
    if isinstance(tool_input, dict):
        for key in ("command", "file_path", "path", "url", "pattern"):
            target = _short(tool_input.get(key))
            if target:
                break
    return NoticeEvent("denied", f"Permission denied: {tool}", target or None, "warning")


def _stop_notices(data: dict[str, Any]) -> list[EngineEvent]:
    """Why a run ended early: permission denials, a limit, an API error."""
    notices: list[EngineEvent] = []
    for denial in (data.get("permission_denials") or [])[:10]:
        notice = _denial_notice(denial)
        if notice is not None:
            notices.append(notice)
    reason = data.get("terminal_reason")
    if (
        isinstance(reason, str)
        and reason not in ("completed", "")
        and not reason.startswith("abort")
    ):
        label = _TERMINAL_REASONS.get(reason, f"Ended early: {reason.replace('_', ' ')}")
        notices.append(NoticeEvent("limit", label, None, "error"))
    status = data.get("api_error_status")
    if isinstance(status, int):
        notices.append(NoticeEvent("limit", f"API error {status}", None, "error"))
    return notices


def plan_from_todos(todos: object) -> PlanEvent | None:
    """A PlanEvent from TodoWrite's ``todos`` list (None when it holds no usable items)."""
    if not isinstance(todos, list):
        return None
    items: list[PlanItem] = []
    for todo in todos:
        if not isinstance(todo, dict):
            continue
        text = todo.get("content") or todo.get("activeForm")
        if not isinstance(text, str) or not text.strip():
            continue
        status = todo.get("status")
        items.append(
            PlanItem(
                text.strip(),
                status if status in ("pending", "in_progress", "completed") else "pending",
            )
        )
    return PlanEvent(tuple(items)) if items else None


@dataclass
class _MessageUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass
class EventMapper:
    """Stateful: keeps running usage and tool timings across one engine run.

    The SDK repeats an assistant message's usage on every content block of that message,
    so usage is kept per message id and summed.
    """

    clock: Any = time.monotonic
    _usage: dict[str, _MessageUsage] = field(default_factory=dict)
    _started: dict[str, float] = field(default_factory=dict)
    model: str | None = None
    session_id: str | None = None
    last_text: str = ""
    result: EngineResult | None = None
    _written: int = 0  # characters of text and tool input the model wrote
    _stream_id: str = ""  # the message whose text is streaming

    CHARS_PER_TOKEN = 4  # mid-stream output counts are placeholders; text length is closer

    def usage(self, cost_usd: float = 0.0, turns: int | None = None) -> Usage:
        values = list(self._usage.values())
        tokens = {
            "input_tokens": sum(u.input_tokens for u in values),
            "output_tokens": sum(u.output_tokens for u in values),
            "cache_read_tokens": sum(u.cache_read_tokens for u in values),
            "cache_write_tokens": sum(u.cache_write_tokens for u in values),
        }
        written = self._written // self.CHARS_PER_TOKEN
        priced = {**tokens, "output_tokens": max(tokens["output_tokens"], written)}
        return Usage(
            **tokens,
            cost_usd=cost_usd,
            turns=len(values) if turns is None else turns,
            estimated_cost_usd=estimate(self.model, **priced),
        )

    def map(self, message: object) -> list[EngineEvent]:
        """Map a Claude Agent SDK message."""
        if isinstance(message, AssistantMessage):
            blocks: list[dict[str, Any]] = []
            for block in message.content:
                if isinstance(block, TextBlock):
                    blocks.append({"type": "text", "text": block.text})
                elif isinstance(block, ThinkingBlock):
                    blocks.append({"type": "thinking", "thinking": block.thinking})
                elif isinstance(block, ToolUseBlock):
                    blocks.append(
                        {
                            "type": "tool_use",
                            "id": block.id,
                            "name": block.name,
                            "input": block.input,
                        }
                    )
            return self._assistant(
                blocks,
                message.usage,
                message.message_id,
                message.model,
                message.session_id,
                message.parent_tool_use_id,
            )
        if isinstance(message, UserMessage):
            if isinstance(message.content, str):
                return []
            return self._tool_results(
                [
                    {"tool_use_id": b.tool_use_id, "content": b.content, "is_error": b.is_error}
                    for b in message.content
                    if isinstance(b, ToolResultBlock)
                ]
            )
        if isinstance(message, ResultMessage):
            return self._result(
                {
                    "subtype": message.subtype,
                    "is_error": message.is_error,
                    "duration_ms": message.duration_ms,
                    "num_turns": message.num_turns,
                    "session_id": message.session_id,
                    "total_cost_usd": message.total_cost_usd,
                    "usage": message.usage,
                    "result": message.result,
                    "modelUsage": message.model_usage,
                    "errors": message.errors,
                    "permission_denials": message.permission_denials,
                    "terminal_reason": message.terminal_reason,
                    "api_error_status": message.api_error_status,
                }
            )
        if isinstance(message, StreamEvent):
            return self._stream(message.event, message.parent_tool_use_id, message.uuid)
        if isinstance(message, SystemMessage):
            return self._system({**message.data, "subtype": message.subtype})
        return []  # stream messages carry nothing compose records

    def map_json(self, line: dict[str, Any]) -> list[EngineEvent]:
        """Map one line of ``claude -p --output-format stream-json --verbose``."""
        kind = line.get("type")
        if kind == "system":
            return self._system(line)
        if kind == "stream_event":
            event = line.get("event")
            return self._stream(
                event if isinstance(event, dict) else {},
                line.get("parent_tool_use_id"),
                str(line.get("uuid") or ""),
            )
        message = line.get("message")
        if not isinstance(message, dict):
            return self._result(line) if kind == "result" else []
        content = message.get("content")
        if kind == "assistant" and isinstance(content, list):
            return self._assistant(
                [b for b in content if isinstance(b, dict)],
                message.get("usage"),
                message.get("id"),
                message.get("model"),
                line.get("session_id"),
                line.get("parent_tool_use_id"),
            )
        if kind == "user" and isinstance(content, list):
            return self._tool_results(
                [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"]
            )
        return []

    def _stream(
        self, event: dict[str, Any], parent_call_id: str | None, uuid: str
    ) -> list[EngineEvent]:
        """Text the main agent is writing, piece by piece (a subagent's is not shown)."""
        if parent_call_id:
            return []
        kind = event.get("type")
        if kind == "message_start":
            message = event.get("message")
            self._stream_id = str(message.get("id") or "") if isinstance(message, dict) else ""
        elif kind == "content_block_delta":
            delta = event.get("delta")
            if isinstance(delta, dict) and delta.get("type") == "text_delta":
                text = delta.get("text")
                if isinstance(text, str) and text:
                    return [TextDeltaEvent(self._stream_id or uuid, text)]
        return []

    def _system(self, data: dict[str, Any]) -> list[EngineEvent]:
        """Session metadata (model, MCP servers) and background-task messages."""
        subtype = data.get("subtype")
        if subtype == "init":
            self.model = data.get("model") or self.model
            self.session_id = data.get("session_id") or self.session_id
            events: list[EngineEvent] = []
            if isinstance(self.model, str) and self.model:
                events.append(NoticeEvent("model", f"Model: {self.model}"))
            servers = [s for s in data.get("mcp_servers") or [] if isinstance(s, dict)]
            if servers:
                parts = [
                    f"{_short(s.get('name'), 60)} {_short(s.get('status'), 30)}" for s in servers
                ]
                healthy = all(
                    s.get("status") in ("connected", "needs-auth", "disabled") for s in servers
                )
                events.append(
                    NoticeEvent(
                        "mcp",
                        "MCP servers: " + ", ".join(p.strip() for p in parts[:8]),
                        None,
                        "info" if healthy else "warning",
                    )
                )
            return events
        task_id = str(data.get("task_id") or "")
        if not task_id:
            return []
        description = _short(data.get("description") or data.get("summary"), 200)
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        tool_uses = usage.get("tool_uses") if isinstance(usage.get("tool_uses"), int) else None
        duration = usage.get("duration_ms") if isinstance(usage.get("duration_ms"), int) else None
        if subtype == "task_started":
            return [TaskEvent(task_id, description or "Background task", "running")]
        if subtype == "task_progress":
            return [
                TaskEvent(
                    task_id,
                    description or "Background task",
                    "running",
                    summary=_short(data.get("last_tool_name"), 60) or None,
                    tool_uses=tool_uses,
                    duration_ms=duration,
                )
            ]
        if subtype == "task_updated":
            patch = data.get("patch") if isinstance(data.get("patch"), dict) else {}
            final = {"completed": "completed", "failed": "failed", "killed": "stopped"}.get(
                str(patch.get("status") or "")
            )
            if final is None:
                return []
            return [TaskEvent(task_id, description or "Background task", final)]  # type: ignore[arg-type]
        if subtype == "task_notification":
            status = data.get("status")
            state = status if status in ("completed", "failed", "stopped") else "completed"
            return [
                TaskEvent(
                    task_id,
                    description or "Background task",
                    state,
                    summary=_short(data.get("summary"), 300) or None,
                    tool_uses=tool_uses,
                    duration_ms=duration,
                )
            ]
        return []

    def _assistant(
        self,
        blocks: list[dict[str, Any]],
        usage: dict[str, Any] | None,
        message_id: str | None,
        model: str | None,
        session_id: str | None,
        parent_call_id: str | None = None,
    ) -> list[EngineEvent]:
        events: list[EngineEvent] = []
        self.model = model or self.model
        self.session_id = session_id or self.session_id
        for block in blocks:
            if block.get("type") == "text":
                text = str(block.get("text") or "")
                self._written += len(text)
                if text.strip():
                    self.last_text = text
                    events.append(MessageEvent(text))
            elif block.get("type") == "thinking":
                thought = block.get("thinking")
                events.append(
                    ProgressEvent(
                        stage="thinking",
                        detail=thought if isinstance(thought, str) and thought.strip() else None,
                    )
                )
            elif block.get("type") == "tool_use":
                call_id = str(block.get("id", ""))
                tool_input = block.get("input")
                self._written += len(json.dumps(tool_input, default=str))
                self._started[call_id] = self.clock()
                name = str(block.get("name", ""))
                events.append(
                    ToolCallEvent(
                        call_id,
                        name,
                        dict(tool_input) if isinstance(tool_input, dict) else {},
                        parent_call_id=parent_call_id,
                    )
                )
                if name == "TodoWrite" and isinstance(tool_input, dict):
                    plan = plan_from_todos(tool_input.get("todos"))
                    if plan is not None:
                        events.append(plan)
        if usage is not None:
            key = message_id or f"anon-{len(self._usage)}"
            self._usage[key] = _MessageUsage(
                input_tokens=_int(usage, "input_tokens"),
                output_tokens=_int(usage, "output_tokens"),
                cache_read_tokens=_int(usage, "cache_read_input_tokens"),
                cache_write_tokens=_int(usage, "cache_creation_input_tokens"),
            )
            events.append(UsageEvent(self.usage()))
        return events

    def _tool_results(self, blocks: list[dict[str, Any]]) -> list[EngineEvent]:
        events: list[EngineEvent] = []
        for block in blocks:
            call_id = str(block.get("tool_use_id", ""))
            started = self._started.pop(call_id, None)
            duration = None if started is None else int((self.clock() - started) * 1000)
            events.append(
                ToolResultEvent(
                    call_id,
                    _tool_output(block.get("content")),
                    is_error=bool(block.get("is_error")),
                    duration_ms=duration,
                )
            )
        return events

    def _result(self, data: dict[str, Any]) -> list[EngineEvent]:
        """The result's figures are authoritative (they include subagents and retries)."""
        raw = data.get("usage")
        totals = self.usage()
        if isinstance(raw, dict) and raw:
            totals = Usage(
                input_tokens=_int(raw, "input_tokens"),
                output_tokens=_int(raw, "output_tokens"),
                cache_read_tokens=_int(raw, "cache_read_input_tokens"),
                cache_write_tokens=_int(raw, "cache_creation_input_tokens"),
            )
        turns = data.get("num_turns")
        usage = Usage(
            input_tokens=totals.input_tokens,
            output_tokens=totals.output_tokens,
            cache_read_tokens=totals.cache_read_tokens,
            cache_write_tokens=totals.cache_write_tokens,
            cost_usd=float(data.get("total_cost_usd") or 0.0),
            turns=int(turns) if isinstance(turns, int) else totals.turns,
        )
        model_usage = data.get("modelUsage")
        model = next(iter(model_usage), None) if isinstance(model_usage, dict) else None
        subtype = str(data.get("subtype") or "error")
        is_error = bool(data.get("is_error"))
        error: str | None = None
        if is_error:
            errors = [str(e) for e in data.get("errors") or []]
            details = "; ".join(errors) or str(data.get("result") or "")
            error = f"{subtype}: {details}" if details else subtype
        result = data.get("result")
        duration = data.get("duration_ms")
        self.result = EngineResult(
            status="failed" if is_error else "completed",
            usage=usage,
            session_id=data.get("session_id") or self.session_id,
            final_text=str(result) if result is not None else self.last_text,
            duration_ms=int(duration) if isinstance(duration, int | float) else 0,
            error=error,
            model=model or self.model,
        )
        return [*_stop_notices(data), UsageEvent(usage)]

    def unfinished(self, status: str, error: str | None) -> EngineResult:
        """The result when the engine stopped or broke before reporting one."""
        return EngineResult(
            status="stopped" if status == "stopped" else "failed",
            usage=self.usage(),
            session_id=self.session_id,
            final_text=self.last_text,
            error=error,
            model=self.model,
        )
