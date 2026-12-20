"""Turn Cursor CLI output into compose engine events and a final result.

``cursor-agent -p --output-format stream-json`` prints one JSON object per line, shaped
like Claude Code's on the outside: ``system``/``init`` (session id, model), ``user``,
``assistant`` (``message.content`` text blocks), ``result`` (``is_error``, duration,
``usage``). Its own additions are ``thinking`` (``delta`` pieces, then ``completed``) and
``tool_call`` (``started``/``completed``) whose ``tool_call`` object holds one key naming the
tool (``shellToolCall``, ``readToolCall``, ``editToolCall`` …) with its ``args`` and, once
done, a ``result`` of ``success`` or an error.

Tools are reported under Claude Code's names (``Bash``, ``Read``, ``Edit`` …) so the step
log, the Grill and ``compose trace`` show them like any other engine's. Cursor reports
tokens but no cost.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from compose.engines.base import (
    EngineEvent,
    EngineResult,
    MessageEvent,
    NoticeEvent,
    ProgressEvent,
    TextDeltaEvent,
    ToolCallEvent,
    ToolResultEvent,
    Usage,
    UsageEvent,
)
from compose.engines.cli_agent import as_text, clip, failure, plan

PRODUCT = "Cursor"

# Cursor's tool key → (Claude Code's name, Cursor's argument → Claude Code's argument)
_TOOLS: dict[str, tuple[str, dict[str, str]]] = {
    "shellToolCall": ("Bash", {"command": "command"}),
    "readToolCall": ("Read", {"path": "file_path"}),
    "editToolCall": ("Edit", {"path": "file_path"}),
    "writeToolCall": ("Write", {"path": "file_path"}),
    "deleteToolCall": ("Delete", {"path": "file_path"}),
    "globToolCall": ("Glob", {"globPattern": "pattern", "targetDirectory": "path"}),
    "grepToolCall": ("Grep", {"pattern": "pattern", "path": "path", "glob": "glob"}),
    "lsToolCall": ("LS", {"path": "path"}),
    "webFetchToolCall": ("WebFetch", {"url": "url"}),
    "webSearchToolCall": ("WebSearch", {"searchTerm": "query", "query": "query"}),
    "updateTodosToolCall": ("TodoWrite", {}),
}
# Cursor looking up an MCP tool's schema before calling it: bookkeeping, not work
_HIDDEN = {"getMcpToolsToolCall"}
_TODO_STATUS = {
    "TODO_STATUS_COMPLETED": "completed",
    "TODO_STATUS_IN_PROGRESS": "in_progress",
}


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _int(data: dict[str, Any], key: str) -> int:
    value = data.get(key)
    return int(value) if isinstance(value, int | float) else 0


def _texts(message: object) -> str:
    content = _dict(message).get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "".join(
        str(block.get("text", ""))
        for block in content
        if isinstance(block, dict) and block.get("type") == "text"
    )


def tool_name(key: str) -> str:
    """Claude Code's name for a Cursor tool key; unknown tools keep a readable name."""
    known = _TOOLS.get(key)
    if known:
        return known[0]
    if key == "mcpToolCall":
        return "mcp"
    return key.removesuffix("ToolCall") or key


def tool_input(key: str, args: dict[str, Any]) -> dict[str, Any]:
    """Cursor's arguments renamed to Claude Code's, keeping the rest as they were."""
    renames = _TOOLS.get(key, ("", {}))[1]
    if key == "mcpToolCall":
        return {k: v for k, v in args.items() if k != "toolCallId"}
    if key == "shellToolCall":
        # Cursor sends the parsed command too; the step log needs the command alone
        return {"command": args.get("command", "")}
    out: dict[str, Any] = {}
    for name, value in args.items():
        if name in ("toolCallId", "streamContent"):
            continue
        out[renames.get(name, name)] = value
    return out


def tool_result(key: str, result: dict[str, Any]) -> tuple[str, bool]:
    """(output, is_error) of a finished Cursor tool call."""
    success = result.get("success")
    if not isinstance(success, dict):
        error = next((v for k, v in result.items() if k != "success"), result)
        detail = _dict(error)
        message = detail.get("error") or detail.get("message") or detail.get("errorMessage")
        return clip(as_text(message if message else error)), True
    if key == "shellToolCall":
        output = success.get("interleavedOutput") or "".join(
            str(success.get(s) or "") for s in ("stdout", "stderr")
        )
        code = success.get("exitCode")
        failed = isinstance(code, int) and code != 0
        if failed:
            output = f"{output}\nexit code {code}".lstrip()
        return clip(str(output)), failed
    if key == "readToolCall":
        return clip(as_text(success.get("content"))), False
    if key == "globToolCall":
        files = success.get("files")
        if isinstance(files, list):
            return clip("\n".join(str(f) for f in files)), False
    if key in ("editToolCall", "writeToolCall"):
        return clip(as_text(success.get("diffString") or success.get("message"))), False
    for name in ("content", "output", "result", "message"):
        if name in success:
            return clip(as_text(success[name])), False
    return clip(as_text(success)), False


@dataclass
class CursorMapper:
    """Stateful: keeps the plan, streamed text and tool timings across one Cursor run."""

    stream_text: bool = False
    clock: Any = time.monotonic
    model: str | None = None
    session_id: str | None = None
    last_text: str = ""
    errors: list[str] = field(default_factory=list)
    result: EngineResult | None = None
    _thought: list[str] = field(default_factory=list)
    _thinking_shown: bool = False
    _streamed: list[str] = field(default_factory=list)
    _message: int = 0
    _plan: dict[str, tuple[str, str]] = field(default_factory=dict)
    _hidden: set[str] = field(default_factory=set)
    _started: dict[str, float] = field(default_factory=dict)
    _usage: Usage = field(default_factory=Usage)

    def map_json(self, line: dict[str, Any]) -> list[EngineEvent]:
        kind = line.get("type")
        if kind == "system" and line.get("subtype") == "init":
            self.session_id = line.get("session_id") or self.session_id
            model = line.get("model")
            if isinstance(model, str) and model:
                self.model = model
                return [NoticeEvent("model", f"Model: {model}")]
        elif kind == "thinking":
            return self._thinking(line)
        elif kind == "assistant":
            return self._assistant(line)
        elif kind == "tool_call":
            return self._tool(line)
        elif kind == "result":
            return self._result(line)
        elif kind == "error":
            self.errors.append(as_text(line.get("message") or line.get("error") or line))
        return []

    def _thinking(self, line: dict[str, Any]) -> list[EngineEvent]:
        if line.get("subtype") == "delta":
            text = line.get("text")
            if isinstance(text, str):
                self._thought.append(text)
            if not self._thinking_shown:  # one live "Thinking" status per reasoning block
                self._thinking_shown = True
                return [ProgressEvent(stage="thinking")]
            return []
        if line.get("subtype") == "completed":
            thought, self._thought, self._thinking_shown = "".join(self._thought), [], False
            if thought.strip():
                return [ProgressEvent(stage="thinking", detail=thought.strip())]
        return []

    def _assistant(self, line: dict[str, Any]) -> list[EngineEvent]:
        text = _texts(line.get("message"))
        # with --stream-partial-output the pieces carry a timestamp and no model call id;
        # the finished message that follows them carries neither
        if self.stream_text and "timestamp_ms" in line and "model_call_id" not in line:
            self._streamed.append(text)
            return [TextDeltaEvent(f"cursor-{self._message}", text)] if text else []
        self._streamed = []
        self._message += 1
        if not text.strip():
            return []
        self.last_text = text
        return [MessageEvent(text)]

    def _tool(self, line: dict[str, Any]) -> list[EngineEvent]:
        call = _dict(line.get("tool_call"))
        call_id = str(line.get("call_id") or call.get("toolCallId") or "")
        key = next((k for k in call if k.endswith("ToolCall")), "")
        body = _dict(call.get(key))
        args = _dict(body.get("args"))
        if line.get("subtype") == "started":
            if key in _HIDDEN:
                self._hidden.add(call_id)
                return []
            self._started[call_id] = self.clock()
            events: list[EngineEvent] = [
                ToolCallEvent(call_id, tool_name(key), tool_input(key, args))
            ]
            if key == "updateTodosToolCall":
                events.extend(self._todos(args))
            return events
        if line.get("subtype") == "completed":
            if call_id in self._hidden:
                self._hidden.discard(call_id)
                return []
            started = self._started.pop(call_id, None)
            output, is_error = tool_result(key, _dict(body.get("result")))
            duration = None
            if started is not None:
                duration = int((self.clock() - started) * 1000)
            return [ToolResultEvent(call_id, output, is_error=is_error, duration_ms=duration)]
        return []

    def _todos(self, args: dict[str, Any]) -> list[EngineEvent]:
        todos = args.get("todos")
        if not isinstance(todos, list):
            return []
        if not args.get("merge"):
            self._plan = {}
        for todo in todos:
            if isinstance(todo, dict) and isinstance(todo.get("content"), str):
                key = str(todo.get("id") or todo["content"])
                status = _TODO_STATUS.get(str(todo.get("status")), "pending")
                self._plan[key] = (todo["content"], status)
        found = plan(list(self._plan.values()))
        return [found] if found else []

    def _result(self, line: dict[str, Any]) -> list[EngineEvent]:
        usage = _dict(line.get("usage"))
        self._usage = Usage(
            input_tokens=_int(usage, "inputTokens"),
            output_tokens=_int(usage, "outputTokens"),
            cache_read_tokens=_int(usage, "cacheReadTokens"),
            cache_write_tokens=_int(usage, "cacheWriteTokens"),
            turns=1,
        )
        self.session_id = line.get("session_id") or self.session_id
        failed = bool(line.get("is_error")) or line.get("subtype") not in (None, "success")
        text = line.get("result")
        if failed and isinstance(text, str) and text.strip():
            self.errors.append(text.strip())
        duration = line.get("duration_ms")
        error = None
        if failed:
            error = "; ".join(self.errors) or f"{PRODUCT} reported an error"
        self.result = EngineResult(
            status="failed" if failed else "completed",
            usage=self._usage,
            session_id=self.session_id,
            final_text=self.last_text or (text if isinstance(text, str) else ""),
            duration_ms=int(duration) if isinstance(duration, int | float) else 0,
            error=error,
            model=self.model,
        )
        return [UsageEvent(self._usage)]

    def finish(self, exit_code: int, stderr: list[str]) -> EngineResult:
        if self.result is not None and (exit_code == 0 or self.result.status == "failed"):
            return self.result
        return self.unfinished("failed", failure(PRODUCT, exit_code, self.errors, stderr))

    def unfinished(self, status: str, error: str | None) -> EngineResult:
        return EngineResult(
            status="stopped" if status == "stopped" else "failed",
            usage=self._usage,
            session_id=self.session_id,
            final_text=self.last_text,
            error=error,
            model=self.model,
        )
