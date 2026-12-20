"""Turn Antigravity CLI output into compose engine events and a final result.

``agy --output-format stream-json`` prints one JSON object per line, named by its
``event`` key with the payload under the same key: ``init`` (``conversation_id``, ``cwd``,
``model``), ``step_update`` (one per step change or piece of text) and ``result`` (``status``,
``response``, ``num_turns``, ``usage``, ``duration_seconds``).

A step has a ``step_index``, a ``state`` (``ACTIVE``, then ``DONE``, or ``ERROR`` for a
tool that failed or was refused) and a ``step_type``: ``agent_response`` steps carry the
reply as ``text_delta`` pieces and that model call's ``usage``; ``tool`` steps carry
``tool_info`` (``name``, ``parameters``, ``output``, ``error``) once ended.

Checked against agy 1.6.1:

- ``output_tokens`` already counts ``thinking_tokens``; ``input_tokens`` leaves out
  ``cache_read_tokens``.
- The ``result`` of a resumed conversation reports ``usage`` and ``num_turns`` for the whole
  conversation, so a run's usage is the sum of its own steps.
- A run cut off by ``--print-timeout`` still says ``SUCCESS``; ``finished_reason`` tells.

Tools are reported under Claude Code's names (``Bash``, ``Read``, ``Write``, ``Edit`` …) so
the step log, the Grill and ``compose trace`` show them like any other engine's. Antigravity
reports tokens but no cost.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from compose.engines.base import (
    EngineEvent,
    EngineResult,
    MessageEvent,
    NoticeEvent,
    ProgressEvent,
    TaskEvent,
    TextDeltaEvent,
    ToolCallEvent,
    ToolResultEvent,
    Usage,
    UsageEvent,
)
from compose.engines.cli_agent import as_text, clip, failure

PRODUCT = "Antigravity"

# Antigravity's tool name → Claude Code's
_TOOLS = {
    "run_command": "Bash",
    "view_file": "Read",
    "read_file": "Read",
    "write_to_file": "Write",
    "write_file": "Write",
    "replace_file_content": "Edit",
    "multi_replace_file_content": "Edit",
    "edit_file": "Edit",
    "grep_search": "Grep",
    "find_by_name": "Glob",
    "list_dir": "LS",
    "read_url_content": "WebFetch",
    "search_web": "WebSearch",
}
# where each kind of tool keeps the argument Claude Code calls by another name
_PATH_KEYS = ("TargetFile", "AbsolutePath", "FilePath", "file_path", "path", "Path")
_ARGUMENTS: dict[str, dict[str, tuple[str, ...]]] = {
    "Bash": {"command": ("CommandLine", "command", "Command")},
    "Read": {"file_path": _PATH_KEYS},
    "Write": {"file_path": _PATH_KEYS},
    "Edit": {"file_path": _PATH_KEYS},
    "Grep": {"pattern": ("Query", "pattern", "Pattern"), "path": ("SearchPath", "path")},
    "Glob": {"pattern": ("Pattern", "pattern"), "path": ("SearchDirectory", "path")},
    "LS": {"path": ("DirectoryPath", "path", "Path")},
    "WebFetch": {"url": ("Url", "url", "URL")},
    "WebSearch": {"query": ("query", "Query")},
}
_STOPPED = {"CANCELED", "CANCELLED", "INTERRUPTED"}
_ENDED = {"DONE", "ERROR", *_STOPPED}
# how a run that ended normally reports it; any other finished_reason cut it short
_FINISHED = {"", "completed", "stop", "end_turn", "success"}
_REASONS = {"print_timeout": "it ran past its time limit (timeout)"}
_EXIT_CODE = re.compile(r"Command exited with code (-?\d+)")


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _int(data: dict[str, Any], key: str) -> int:
    value = data.get(key)
    return int(value) if isinstance(value, int | float) else 0


def tool_name(name: str) -> str:
    return _TOOLS.get(name, name or "tool")


def tool_input(name: str, parameters: dict[str, Any]) -> dict[str, Any]:
    """Antigravity's parameters with the ones Claude Code names differently renamed."""
    wanted = _ARGUMENTS.get(tool_name(name), {})
    out = dict(parameters)
    for target, sources in wanted.items():
        for source in sources:
            if source in parameters:
                out[target] = parameters[source]
                break
    return out


def usage_from(data: dict[str, Any], turns: int) -> Usage:
    return Usage(
        input_tokens=_int(data, "input_tokens"),
        output_tokens=_int(data, "output_tokens"),  # thinking tokens included
        cache_read_tokens=_int(data, "cache_read_tokens"),
        turns=turns,
    )


def _add(total: Usage, step: Usage) -> Usage:
    return Usage(
        input_tokens=total.input_tokens + step.input_tokens,
        output_tokens=total.output_tokens + step.output_tokens,
        cache_read_tokens=total.cache_read_tokens + step.cache_read_tokens,
        turns=total.turns + 1,
    )


def _failed_command(name: str, output: str) -> bool:
    """A shell command that exited non-zero, which Antigravity reports as a plain result."""
    match = _EXIT_CODE.match(output) if tool_name(name) == "Bash" else None
    return match is not None and match.group(1) != "0"


@dataclass
class AntigravityMapper:
    """Stateful: keeps the reply being written and the tools in flight across one run."""

    stream_text: bool = False
    model: str | None = None
    session_id: str | None = None
    last_text: str = ""
    errors: list[str] = field(default_factory=list)
    result: EngineResult | None = None
    _text: dict[int, list[str]] = field(default_factory=dict)
    _announced: set[int] = field(default_factory=set)
    _subagents: set[str] = field(default_factory=set)
    _usage: Usage = field(default_factory=Usage)
    _steps_usage: bool = False

    def map_json(self, line: dict[str, Any]) -> list[EngineEvent]:
        kind = line.get("event")
        data = _dict(line.get(kind)) if isinstance(kind, str) else {}
        if kind == "init":
            self.session_id = line.get("conversation_id") or self.session_id
            model = data.get("model")
            if isinstance(model, str) and model:
                self.model = model
                return [NoticeEvent("model", f"Model: {model}")]
        elif kind == "step_update":
            return self._step(data)
        elif kind == "result":
            return self._result(data)
        return []

    def _step(self, step: dict[str, Any]) -> list[EngineEvent]:
        index = step.get("step_index")
        if not isinstance(index, int):
            return []
        done = step.get("state") in _ENDED
        kind = str(step.get("step_type") or "")
        events: list[EngineEvent] = []
        if kind == "agent_response":
            events.extend(self._reply(index, step, done))
        elif "think" in kind or "reason" in kind:
            text = str(step.get("text_delta") or "")
            if done:
                events.append(ProgressEvent(stage="thinking", detail=text.strip() or None))
        elif kind == "tool":
            events.extend(self._tool(index, step, done))
        events.extend(self._subagent_tasks(step, done))
        usage = _dict(step.get("usage"))
        if done and usage:  # one model call's tokens: the run's are their sum
            self._steps_usage = True
            self._usage = _add(self._usage, usage_from(usage, 0))
            events.append(UsageEvent(self._usage))
        return events

    def _reply(self, index: int, step: dict[str, Any], done: bool) -> list[EngineEvent]:
        delta = step.get("text_delta")
        events: list[EngineEvent] = []
        if isinstance(delta, str) and delta:
            self._text.setdefault(index, []).append(delta)
            if self.stream_text and not done:
                events.append(TextDeltaEvent(f"agy-{index}", delta))
        if done:
            text = "".join(self._text.pop(index, []))
            if text.strip():
                self.last_text = text
                events.append(MessageEvent(text))
        return events

    def _tool(self, index: int, step: dict[str, Any], done: bool) -> list[EngineEvent]:
        info = _dict(step.get("tool_info"))
        raw_name = str(info.get("name") or step.get("tool_name") or "")
        call_id = f"step-{index}"
        events: list[EngineEvent] = []
        if index not in self._announced:
            self._announced.add(index)
            parameters = _dict(info.get("parameters"))
            events.append(
                ToolCallEvent(call_id, tool_name(raw_name), tool_input(raw_name, parameters))
            )
        if done:
            self._announced.discard(index)
            error = info.get("error")
            failed = bool(error) or step.get("state") == "ERROR"
            if error:
                output = as_text(_dict(error).get("message") or error)
            else:
                output = as_text(info.get("output"))
                failed = failed or _failed_command(raw_name, output)
            seconds = step.get("duration_seconds")
            events.append(
                ToolResultEvent(
                    call_id,
                    clip(output),
                    is_error=failed,
                    duration_ms=int(seconds * 1000) if isinstance(seconds, int | float) else None,
                )
            )
        return events

    def _subagent_tasks(self, step: dict[str, Any], done: bool) -> list[EngineEvent]:
        events: list[EngineEvent] = []
        for agent in _dict(step.get("subagent_info")).get("subagents") or []:
            agent = _dict(agent)
            task_id = str(agent.get("conversation_id") or "")
            if not task_id:
                continue
            name = str(agent.get("role") or agent.get("type_name") or "Subagent")[:80]
            if task_id not in self._subagents:
                self._subagents.add(task_id)
                events.append(TaskEvent(task_id, name, "running"))
            elif done:
                self._subagents.discard(task_id)
                events.append(TaskEvent(task_id, name, "completed"))
        return events

    def _result(self, data: dict[str, Any]) -> list[EngineEvent]:
        status = str(data.get("status") or "")
        self.session_id = data.get("conversation_id") or self.session_id
        if not self._steps_usage:  # no step said; the result's figures are all there is
            turns = data.get("num_turns")
            self._usage = usage_from(
                _dict(data.get("usage")), turns if isinstance(turns, int) else 1
            )
        response = data.get("response")
        error = data.get("error")
        if error:
            message = as_text(_dict(error).get("message") or error)
            self.errors.append(message.splitlines()[0] if message.strip() else message)
        reason = str(data.get("finished_reason") or "")
        seconds = data.get("duration_seconds")
        ended: Literal["completed", "failed", "stopped"] = (
            "stopped" if status in _STOPPED else "completed" if status == "SUCCESS" else "failed"
        )
        if ended == "completed" and reason.lower() not in _FINISHED:
            ended = "failed"
            self.errors.append(
                f"{PRODUCT} stopped before finishing: {_REASONS.get(reason, reason)}"
            )
        events: list[EngineEvent] = [
            ToolResultEvent(f"step-{index}", "Did not finish", is_error=True)
            for index in sorted(self._announced)
        ]
        self._announced.clear()
        self.result = EngineResult(
            status=ended,
            usage=self._usage,
            session_id=self.session_id,
            final_text=self.last_text or (response if isinstance(response, str) else ""),
            duration_ms=int(seconds * 1000) if isinstance(seconds, int | float) else 0,
            error=None
            if ended == "completed"
            else "; ".join(self.errors) or f"{PRODUCT} ended with status {status or 'unknown'}",
            model=self.model,
        )
        return [*events, UsageEvent(self._usage)]

    def finish(self, exit_code: int, stderr: list[str]) -> EngineResult:
        if self.result is not None and (exit_code == 0 or self.result.status != "completed"):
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
