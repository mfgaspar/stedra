"""Display details of an agent's tool calls, results, notices and background tasks.

Everything here is display-only text for the Grill chat: short, single-line where it can be,
control characters removed, and capped, because tool output and inputs come from the agent.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from unicodedata import category as unicode_category

from stedra.engines.base import NoticeEvent, TaskEvent

OUTPUT_LINES = 6
OUTPUT_CHARS = 500
PREVIEW_LINES = 6
PREVIEW_WIDTH = 120
_EXIT_CODE = re.compile(r"\bexit code:?\s*(-?\d+)", re.IGNORECASE)
_NO_HITS = re.compile(r"^\s*(no (files|matches|results)|0 (files|matches|results))", re.IGNORECASE)
_SHELL_NOTE = re.compile(r"^<shellId: .*>$")  # Copilot's wrapper line after a command
_EDIT_KEYS = (("old_string", "new_string"), ("old_str", "new_str"))
_NEW_FILE_KEYS = ("content", "file_text")
_SEARCH_KEYS = ("pattern", "query")


def clean_text(value: object, limit: int) -> str:
    """Single-line display text: control characters dropped, whitespace collapsed, capped."""
    if not isinstance(value, str):
        return ""
    text = "".join(c if unicode_category(c) != "Cc" or c in "\n\t" else " " for c in value)
    return " ".join(text.split())[:limit]


def _lines(value: object) -> list[str]:
    return value.splitlines() if isinstance(value, str) and value else []


def _preview(sign: str, lines: list[str], room: int) -> list[str]:
    return [f"{sign} {clean_text(line, PREVIEW_WIDTH)}" for line in lines[: max(room, 0)]]


def change_summary(inputs: dict[str, Any]) -> dict[str, Any] | None:
    """What a file write or edit changes: lines added and removed, and a short preview."""
    edits: list[tuple[str, str]] = []
    for old_key, new_key in _EDIT_KEYS:
        if isinstance(inputs.get(old_key), str) or isinstance(inputs.get(new_key), str):
            edits.append((str(inputs.get(old_key) or ""), str(inputs.get(new_key) or "")))
    listed = inputs.get("edits")
    if isinstance(listed, list):
        for item in listed[:20]:
            if isinstance(item, dict):
                edits.append((str(item.get("old_string") or ""), str(item.get("new_string") or "")))
    if edits:
        removed = [line for old, _ in edits for line in _lines(old)]
        added = [line for _, new in edits for line in _lines(new)]
    else:
        text = next((inputs[k] for k in _NEW_FILE_KEYS if isinstance(inputs.get(k), str)), None)
        if text is None:
            return None
        removed, added = [], _lines(text)
    preview = _preview("-", removed, PREVIEW_LINES // 2)
    preview += _preview("+", added, PREVIEW_LINES - len(preview))
    return {"added": len(added), "removed": len(removed), "preview": preview}


def call_details(category: str, inputs: dict[str, Any]) -> dict[str, Any]:
    """Extra display fields for the start of a call: the query, the URL, the change."""
    details: dict[str, Any] = {}
    if category in ("search", "web"):
        patterns = inputs.get("patterns")
        query = next((inputs[k] for k in _SEARCH_KEYS if isinstance(inputs.get(k), str)), None)
        if query is None and isinstance(patterns, list) and patterns:
            query = patterns[0]
        text = clean_text(query, 120)
        if text:
            details["query"] = text
    url = inputs.get("url")
    if category == "web" and isinstance(url, str) and url.startswith(("http://", "https://")):
        details["url"] = clean_text(url, 200)
    if category == "file_change":
        change = change_summary(inputs)
        if change is not None:
            details["change"] = change
    return details


def output_tail(output: str) -> str:
    """The last few non-empty lines of a command's output."""
    lines = [
        clean_text(line, 200) for line in output.splitlines() if not _SHELL_NOTE.match(line.strip())
    ]
    tail = "\n".join([line for line in lines if line][-OUTPUT_LINES:])
    return tail[-OUTPUT_CHARS:]


def result_details(category: str, output: str, is_error: bool) -> dict[str, Any]:
    """What a finished call returned: exit code and output tail, hit count, or the error."""
    result: dict[str, Any] = {}
    code = _EXIT_CODE.search(output)
    if is_error:
        error = clean_text(output, 300)
        if error:
            result["error"] = error
    if category == "command":
        if code:
            result["exit_code"] = int(code.group(1))
        elif not is_error:
            result["exit_code"] = 0
        tail = output_tail(output)
        if tail:
            result["output"] = tail
    elif category == "search" and not is_error:
        hits = [line for line in output.splitlines() if line.strip()]
        result["hits"] = 0 if not hits or _NO_HITS.match(hits[0]) else len(hits)
    return result


def file_action(cwd: Path, path: str) -> str:
    """Whether writing ``path`` creates it or edits what is there (asked before the write)."""
    return "edited" if (cwd / path).exists() else "created"


def notice_payload(event: NoticeEvent) -> dict[str, str] | None:
    label = clean_text(event.label, 240)
    if not label:
        return None
    payload = {
        "stage": "notice",
        "category": event.category,
        "severity": event.severity,
        "label": label,
    }
    detail = clean_text(event.detail, 240)
    if detail:
        payload["detail"] = detail
    return payload


def task_payload(event: TaskEvent) -> dict[str, Any] | None:
    task_id = clean_text(event.task_id, 80)
    label = clean_text(event.description, 200)
    if not task_id or not label:
        return None
    payload: dict[str, Any] = {
        "stage": "task",
        "task_id": task_id,
        "label": label,
        "state": event.state,
    }
    summary = clean_text(event.summary, 300)
    if summary and event.state != "running":
        payload["detail"] = summary
    if isinstance(event.tool_uses, int) and event.tool_uses >= 0:
        payload["tool_uses"] = event.tool_uses
    if isinstance(event.duration_ms, int) and event.duration_ms >= 0:
        payload["duration_ms"] = event.duration_ms
    return payload
