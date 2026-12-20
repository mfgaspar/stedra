"""Turn Codex CLI output into compose engine events and a final result.

``codex exec --json`` prints one JSON object per line: ``thread.started`` (the thread id,
which resumes the session), ``turn.started``, ``item.started`` / ``item.updated`` /
``item.completed`` (an ``item`` with a ``type``), ``turn.completed`` (token ``usage``),
``turn.failed`` and ``error``. Item types: ``agent_message``, ``reasoning``,
``command_execution``, ``file_change``, ``mcp_tool_call``, ``web_search``, ``todo_list`` and
``error``.

Tools are reported under Claude Code's names (``Bash``, ``Write``, ``Edit``, ``WebSearch``,
``mcp__server__tool``) so the step log, the Grill and ``compose trace`` show them like any
other engine's. ``codex exec`` prints no closing result line: how the run ended comes from
the last turn and the exit code. Codex reports tokens but no cost.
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
    ToolCallEvent,
    ToolResultEvent,
    Usage,
    UsageEvent,
)
from compose.engines.cli_agent import as_text, clip, failure, plan

PRODUCT = "Codex"


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _int(data: dict[str, Any], key: str) -> int:
    value = data.get(key)
    return int(value) if isinstance(value, int | float) else 0


def mcp_output(item: dict[str, Any]) -> tuple[str, bool]:
    error = _dict(item.get("error"))
    if error or item.get("status") == "failed":
        return as_text(error.get("message") or error or "failed"), True
    result = _dict(item.get("result"))
    content = result.get("content")
    if isinstance(content, list):
        parts = [
            str(part.get("text", "")) if _dict(part).get("type") == "text" else as_text(part)
            for part in content
        ]
        return "\n".join(parts), False
    return as_text(result or item.get("result")), False


@dataclass
class CodexMapper:
    """Stateful: keeps running usage and tool timings across one Codex run."""

    clock: Any = time.monotonic
    model: str | None = None
    session_id: str | None = None
    last_text: str = ""
    errors: list[str] = field(default_factory=list)
    turns: int = 0
    completed_turn: bool = False
    failed_turn: bool = False
    _tokens: dict[str, int] = field(default_factory=dict)
    _started: dict[str, float] = field(default_factory=dict)
    _announced: set[str] = field(default_factory=set)
    _started_at: float | None = None

    def usage(self) -> Usage:
        return Usage(
            input_tokens=self._tokens.get("input", 0),
            output_tokens=self._tokens.get("output", 0),
            cache_read_tokens=self._tokens.get("cache_read", 0),
            turns=self.turns,
        )

    def map_json(self, line: dict[str, Any]) -> list[EngineEvent]:
        kind = line.get("type")
        if self._started_at is None:
            self._started_at = self.clock()
        if kind == "thread.started":
            self.session_id = line.get("thread_id") or self.session_id
        elif kind == "turn.completed":
            return self._turn(_dict(line.get("usage")))
        elif kind == "turn.failed":
            self.failed_turn = True
            error = _dict(line.get("error"))
            self.errors.append(as_text(error.get("message") or error or "turn failed"))
        elif kind == "error":
            message = as_text(line.get("message") or line)
            # Codex reports retries of a dropped stream here too; they are not the end
            if "reconnecting" in message.lower():
                return [NoticeEvent("warning", message[:240], None, "warning")]
            self.errors.append(message)
        elif kind in ("item.started", "item.updated", "item.completed"):
            return self._item(kind.removeprefix("item."), _dict(line.get("item")))
        return []

    def _turn(self, usage: dict[str, Any]) -> list[EngineEvent]:
        self.turns += 1
        self.completed_turn = True
        cached = _int(usage, "cached_input_tokens")
        self._tokens["input"] = self._tokens.get("input", 0) + max(
            _int(usage, "input_tokens") - cached, 0
        )  # Codex counts cached input inside input_tokens
        self._tokens["cache_read"] = self._tokens.get("cache_read", 0) + cached
        self._tokens["output"] = self._tokens.get("output", 0) + _int(usage, "output_tokens")
        return [UsageEvent(self.usage())]

    def _item(self, phase: str, item: dict[str, Any]) -> list[EngineEvent]:
        kind = item.get("type")
        item_id = str(item.get("id") or "")
        done = phase == "completed"
        if kind == "agent_message":
            text = str(item.get("text") or "")
            if done and text.strip():
                self.last_text = text
                return [MessageEvent(text)]
        elif kind == "reasoning":
            text = str(item.get("text") or "").strip()
            if done and text:
                return [ProgressEvent(stage="thinking", detail=text)]
        elif kind == "todo_list":
            items = [
                (str(_dict(t).get("text") or ""), "completed" if _dict(t).get("completed") else "")
                for t in item.get("items") or []
            ]
            # the first open item is the one in progress
            for n, (text, status) in enumerate(items):
                if not status:
                    items[n] = (text, "in_progress")
                    break
            found = plan(items)
            return [found] if found else []
        elif kind == "command_execution":
            return self._call(
                item_id,
                "Bash",
                {"command": str(item.get("command") or "")},
                done,
                lambda: self._command_output(item),
            )
        elif kind == "mcp_tool_call":
            name = f"mcp__{item.get('server') or 'mcp'}__{item.get('tool') or 'tool'}"
            arguments = _dict(item.get("arguments"))
            return self._call(item_id, name, arguments, done, lambda: mcp_output(item))
        elif kind == "web_search":
            query = {"query": str(item.get("query") or "")}
            return self._call(item_id, "WebSearch", query, done, lambda: ("", False))
        elif kind == "file_change":
            if done:
                return self._file_changes(item_id, item)
        elif kind == "error":
            message = str(item.get("message") or "").strip()
            if done and message:
                return [NoticeEvent("warning", message[:240], None, "warning")]
        return []

    @staticmethod
    def _command_output(item: dict[str, Any]) -> tuple[str, bool]:
        output = str(item.get("aggregated_output") or "")
        code = item.get("exit_code")
        failed = item.get("status") == "failed" or (isinstance(code, int) and code != 0)
        if isinstance(code, int) and code != 0:
            output = f"{output}\nexit code {code}".lstrip()
        return clip(output), failed

    def _call(
        self,
        call_id: str,
        name: str,
        tool_input: dict[str, Any],
        done: bool,
        result: Any,
    ) -> list[EngineEvent]:
        events: list[EngineEvent] = []
        if call_id not in self._announced:
            self._announced.add(call_id)
            self._started[call_id] = self.clock()
            events.append(ToolCallEvent(call_id, name, tool_input))
        if done:
            self._announced.discard(call_id)
            started = self._started.pop(call_id, None)
            output, is_error = result()
            duration = None if started is None else int((self.clock() - started) * 1000)
            events.append(ToolResultEvent(call_id, output, is_error=is_error, duration_ms=duration))
        return events

    def _file_changes(self, item_id: str, item: dict[str, Any]) -> list[EngineEvent]:
        """One patch can change many files: report each as its own write."""
        failed = item.get("status") == "failed"
        events: list[EngineEvent] = []
        for n, change in enumerate(item.get("changes") or []):
            change = _dict(change)
            path = change.get("path")
            if not isinstance(path, str) or not path:
                continue
            kind = change.get("kind")
            name = "Write" if kind == "add" else "Delete" if kind == "delete" else "Edit"
            call_id = item_id if n == 0 else f"{item_id}#{n}"
            events.append(ToolCallEvent(call_id, name, {"file_path": path}))
            events.append(ToolResultEvent(call_id, "failed" if failed else "", is_error=failed))
        return events

    def _duration(self) -> int:
        if self._started_at is None:
            return 0
        return int((self.clock() - self._started_at) * 1000)

    def finish(self, exit_code: int, stderr: list[str]) -> EngineResult:
        if exit_code == 0 and self.completed_turn and not self.failed_turn:
            return EngineResult(
                status="completed",
                usage=self.usage(),
                session_id=self.session_id,
                final_text=self.last_text,
                duration_ms=self._duration(),
                model=self.model,
            )
        return self.unfinished("failed", failure(PRODUCT, exit_code, self.errors, stderr))

    def unfinished(self, status: str, error: str | None) -> EngineResult:
        return EngineResult(
            status="stopped" if status == "stopped" else "failed",
            usage=self.usage(),
            session_id=self.session_id,
            final_text=self.last_text,
            duration_ms=self._duration(),
            error=error,
            model=self.model,
        )
