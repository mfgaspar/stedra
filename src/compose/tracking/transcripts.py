"""The engine's whole session for each step, kept as files in the run folder.

Each engine execution (a step or a hook) appends its session to
``runs/<run>/steps/<exec id>.transcript.jsonl``: a first ``compose_task`` line (the prompt,
the working folder, the permission mode, the allowed tools), then every line the engine
printed, exactly as printed: Claude Code's stream-json lines (with the SDK transport, its
messages in the same shape), or the JSON lines of the Copilot, Cursor, Codex or Antigravity
CLI, which end with a ``compose_result`` line. It is the complete record: thinking,
messages, every tool call with its whole input and result, permission refusals and the
final result. The database keeps only summaries.

:func:`entries` reads one back as a flat list a person (or ``compose trace --full``) can
follow.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from compose.core.home import Home
from compose.engines.antigravity import mapping as antigravity
from compose.engines.codex import mapping as codex
from compose.engines.copilot.mapping import tool_output
from compose.engines.cursor import mapping as cursor
from compose.runner.state import RunFiles


def path(home: Home, run_id: str, exec_id: str) -> Path:
    return RunFiles(home.run_dir(run_id)).transcript(exec_id)


def _text(content: object) -> str:
    """A tool result's content as text (a string, or a list of text and other parts)."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(part.get("text", ""))
            if isinstance(part, dict) and part.get("type") == "text"
            else json.dumps(part, default=str)
            for part in content
        )
    return json.dumps(content, default=str)


_CODEX_PREFIXES = ("thread.", "turn.", "item.")


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _is_codex(line: dict[str, Any]) -> bool:
    """Codex's event names are dotted too, under their own prefixes (``item.completed``)."""
    kind = line.get("type")
    return isinstance(kind, str) and kind.startswith(_CODEX_PREFIXES)


def _is_copilot(line: dict[str, Any]) -> bool:
    """Copilot's event names are dotted (``assistant.message``); its last line is a
    ``result`` with an exit code."""
    kind = line.get("type")
    return isinstance(kind, str) and ("." in kind or (kind == "result" and "exitCode" in line))


def _from_codex(line: dict[str, Any]) -> list[dict[str, Any]]:
    kind = line.get("type")
    if kind == "thread.started":
        return [{"kind": "session", "session_id": line.get("thread_id"), "tools": []}]
    if kind in ("turn.failed", "error"):
        error = line.get("error") if kind == "turn.failed" else line
        message = error.get("message") if isinstance(error, dict) else error
        return [{"kind": "error", "text": message}]
    item = line.get("item")
    if kind != "item.completed" or not isinstance(item, dict):
        return [{"kind": "system", "subtype": kind, "data": line}]
    found: list[dict[str, Any]] = []
    for event in codex.CodexMapper().map_json({"type": "item.completed", "item": item}):
        found.extend(_from_event(event))
    return found or [{"kind": "system", "subtype": item.get("type"), "data": line}]


def _from_cursor(line: dict[str, Any]) -> list[dict[str, Any]]:
    """Cursor's own lines; the rest of its output is shaped like Claude Code's."""
    if line.get("type") == "thinking":
        if line.get("subtype") == "delta" and line.get("text"):
            return [{"kind": "thinking", "text": line.get("text"), "delta": True}]
        return []
    call = _dict(line.get("tool_call"))
    key = next((k for k in call if k.endswith("ToolCall")), "")
    body = _dict(call.get(key))
    call_id = line.get("call_id")
    if line.get("subtype") == "started":
        args = _dict(body.get("args"))
        return [
            {
                "kind": "tool_call",
                "id": call_id,
                "name": cursor.tool_name(key),
                "input": cursor.tool_input(key, args),
            }
        ]
    output, is_error = cursor.tool_result(key, _dict(body.get("result")))
    return [{"kind": "tool_result", "id": call_id, "output": output, "is_error": is_error}]


def _from_antigravity(line: dict[str, Any]) -> list[dict[str, Any]]:
    kind = line.get("event")
    data = _dict(line.get(kind)) if isinstance(kind, str) else {}
    if kind == "init":
        return [
            {
                "kind": "session",
                "session_id": line.get("conversation_id"),
                "model": data.get("model"),
                "permission_mode": data.get("permission_mode"),
                "cwd": data.get("cwd"),
                "tools": data.get("tools") or [],
            }
        ]
    if kind == "step_update":
        step_type = data.get("step_type")
        if step_type == "agent_response" and data.get("text_delta"):
            return [
                {"kind": "message", "role": "assistant", "text": data["text_delta"], "delta": True}
            ]
        if step_type == "tool" and data.get("state") in ("DONE", "ERROR"):
            found: list[dict[str, Any]] = []
            for event in antigravity.AntigravityMapper().map_json(line):
                found.extend(_from_event(event))
            return found
        return []
    if kind == "result":
        return [{"kind": "system", "subtype": "result", "data": line}]
    return [{"kind": str(kind or "unknown"), "data": line}]


def _from_event(event: Any) -> list[dict[str, Any]]:
    """A transcript entry from an engine event a mapper made of a line."""
    if event.kind == "message":
        return [{"kind": "message", "role": "assistant", "text": event.text}]
    if event.kind == "progress" and event.detail:
        return [{"kind": "thinking", "text": event.detail}]
    if event.kind == "tool_call":
        return [
            {"kind": "tool_call", "id": event.call_id, "name": event.name, "input": event.input}
        ]
    if event.kind == "tool_result":
        return [
            {
                "kind": "tool_result",
                "id": event.call_id,
                "output": event.output,
                "is_error": event.is_error,
            }
        ]
    if event.kind == "plan":
        return [{"kind": "plan", "items": [[i.text, i.status] for i in event.items]}]
    return []


def _from_copilot(line: dict[str, Any]) -> list[dict[str, Any]]:
    kind = line.get("type")
    data = line.get("data")
    data = data if isinstance(data, dict) else {}
    if kind == "session.start":
        context = data.get("context")
        return [
            {
                "kind": "session",
                "session_id": data.get("sessionId"),
                "model": None,  # chosen after the session starts
                "permission_mode": None,
                "cwd": context.get("cwd") if isinstance(context, dict) else None,
                "tools": [],
                "copilot_version": data.get("copilotVersion"),
            }
        ]
    if kind == "user.message":
        return [{"kind": "message", "role": "user", "text": data.get("content")}]
    if kind == "assistant.message":
        found: list[dict[str, Any]] = []
        if data.get("reasoningText"):
            found.append({"kind": "thinking", "text": data.get("reasoningText")})
        if str(data.get("content") or "").strip():
            found.append({"kind": "message", "role": "assistant", "text": data.get("content")})
        for request in data.get("toolRequests") or []:
            if isinstance(request, dict):
                found.append(
                    {
                        "kind": "tool_call",
                        "id": request.get("toolCallId"),
                        "name": request.get("name"),
                        "input": request.get("arguments"),
                    }
                )
        return found
    if kind == "tool.execution_complete":
        return [
            {
                "kind": "tool_result",
                "id": data.get("toolCallId"),
                "output": tool_output(data),
                "is_error": data.get("success") is False,
            }
        ]
    if kind == "session.error":
        return [{"kind": "error", "text": data.get("message") or data.get("errorType")}]
    # the rest is bookkeeping; compose's own closing line reports the result
    return [{"kind": "system", "subtype": kind, "data": line}]


def _from_line(line: dict[str, Any]) -> list[dict[str, Any]]:
    kind = line.get("type")
    parent = line.get("parent_tool_use_id")
    extra = {"parent": parent} if parent else {}
    if kind == "compose_task":
        return [{"kind": "task", **{k: v for k, v in line.items() if k != "type"}}]
    if kind == "compose_stderr":
        return [{"kind": "stderr", "text": "\n".join(line.get("lines") or [])}]
    if kind == "compose_result":
        return [
            {
                "kind": "result",
                "subtype": line.get("status"),
                "is_error": line.get("status") != "completed",
                "turns": line.get("turns"),
                "cost_usd": line.get("cost_usd"),
                "duration_ms": line.get("duration_ms"),
                "text": None,
                "permission_denials": [],
                "errors": [line["error"]] if line.get("error") else [],
                "session_id": line.get("session_id"),
            }
        ]
    if "event" in line and "type" not in line:
        return _from_antigravity(line)
    if _is_codex(line):
        return _from_codex(line)
    if _is_copilot(line):
        return _from_copilot(line)
    if kind == "tool_call" or kind == "thinking":
        return _from_cursor(line)
    if kind == "system":
        if line.get("subtype") == "init":
            return [
                {
                    "kind": "session",
                    "session_id": line.get("session_id"),
                    "model": line.get("model"),
                    "permission_mode": line.get("permissionMode"),
                    "cwd": line.get("cwd"),
                    "tools": line.get("tools") or [],
                    "claude_code_version": line.get("claude_code_version"),
                }
            ]
        return [{"kind": "system", "subtype": line.get("subtype"), "data": line}]
    if kind == "assistant" and "timestamp_ms" in line and "model_call_id" not in line:
        return []  # a piece of a Cursor reply; the finished message follows in full
    if kind in ("assistant", "user"):
        message = line.get("message") or {}
        content = message.get("content")
        if isinstance(content, str):
            return [{"kind": "message", "role": kind, "text": content, **extra}]
        found: list[dict[str, Any]] = []
        for block in content or []:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                found.append({"kind": "message", "role": kind, "text": block.get("text"), **extra})
            elif btype == "thinking":
                found.append({"kind": "thinking", "text": block.get("thinking"), **extra})
            elif btype == "tool_use":
                found.append(
                    {
                        "kind": "tool_call",
                        "id": block.get("id"),
                        "name": block.get("name"),
                        "input": block.get("input"),
                        **extra,
                    }
                )
            elif btype == "tool_result":
                found.append(
                    {
                        "kind": "tool_result",
                        "id": block.get("tool_use_id"),
                        "output": _text(block.get("content")),
                        "is_error": bool(block.get("is_error")),
                        **extra,
                    }
                )
        return found
    if kind == "result":
        return [
            {
                "kind": "result",
                "subtype": line.get("subtype"),
                "is_error": bool(line.get("is_error")),
                "turns": line.get("num_turns"),
                "cost_usd": line.get("total_cost_usd"),
                "duration_ms": line.get("duration_ms"),
                "text": line.get("result"),
                "permission_denials": line.get("permission_denials") or [],
                "errors": line.get("errors") or [],
                "session_id": line.get("session_id"),
            }
        ]
    return [{"kind": str(kind or "unknown"), "data": line}]


def entries(file: Path) -> list[dict[str, Any]]:
    """Everything in one transcript, in order; [] when there is none. A line that isn't
    JSON (a write cut short by a kill) comes back as a ``raw`` entry."""
    if not file.is_file():
        return []
    found: list[dict[str, Any]] = []
    streamed: set[int] = set()  # entries built from pieces, which later pieces extend
    for raw in file.read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw.strip():
            continue
        try:
            line = json.loads(raw)
        except json.JSONDecodeError:
            found.append({"kind": "raw", "text": raw})
            continue
        if isinstance(line, dict):
            for entry in _from_line(line):
                # pieces of one reply or thought (Cursor, Antigravity) read as one entry
                if entry.pop("delta", False):
                    last = found[-1] if found else None
                    if last is not None and id(last) in streamed and last["kind"] == entry["kind"]:
                        last["text"] = f"{last.get('text') or ''}{entry.get('text') or ''}"
                        continue
                    streamed.add(id(entry))
                found.append(entry)
    return found
