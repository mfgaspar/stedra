"""Checklist verification and bounded retry decisions for automated builds."""

from __future__ import annotations

import json
import re
from typing import Any, Literal, TypedDict

from stedra.core import store
from stedra.core.db import Database
from stedra.core.models import Run, StepExec

NOTE_PREFIX = "STEDRA_VERIFICATION:"
AUTOMATED_WORKFLOWS = frozenset({"automated", "automated-retry"})
_TASK_LINE = re.compile(r"^(\d+):\s*- \[ \]\s*(.*)$")
_TASK_ID = re.compile(r"^(T\d+)\b")


class VerificationNote(TypedDict):
    disposition: Literal["retryable", "blocked"]
    reason: str
    next_action: str


class VerificationTask(TypedDict):
    id: str | None
    line: int
    text: str
    reason: str
    next_action: str


class VerificationReport(TypedDict):
    kind: Literal["stedra-checklist"]
    outcome: Literal["verified", "buggy"]
    code: Literal["verified", "open_tasks", "missing_tasks"]
    blocked: bool
    reason: str
    next_action: str
    tasks: list[VerificationTask]


def parse_verification_notes(text: str) -> dict[str, VerificationNote]:
    records = [
        line.strip()[len(NOTE_PREFIX) :]
        for line in text.splitlines()
        if line.strip().startswith(NOTE_PREFIX)
    ]
    if len(records) != 1:
        return {}
    try:
        raw = json.loads(records[0])
    except json.JSONDecodeError:
        return {}
    if not isinstance(raw, list):
        return {}
    notes: dict[str, VerificationNote] = {}
    seen: set[str] = set()
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        ident = entry.get("task_id")
        if not isinstance(ident, str) or not _TASK_ID.fullmatch(ident):
            continue
        if ident in seen:
            notes.pop(ident, None)
            continue
        seen.add(ident)
        disposition = entry.get("disposition")
        reason = entry.get("reason")
        action = entry.get("next_action")
        if (
            (disposition == "retryable" or disposition == "blocked")
            and isinstance(reason, str)
            and reason.strip()
            and isinstance(action, str)
            and action.strip()
        ):
            notes[ident] = {
                "disposition": disposition,
                "reason": " ".join(reason.split()),
                "next_action": " ".join(action.split()),
            }
    return notes


def open_tasks(stdout: str) -> list[VerificationTask]:
    tasks: list[VerificationTask] = []
    for line in stdout.splitlines():
        match = _TASK_LINE.fullmatch(line)
        if match:
            text = match[2].strip()
            ident = _TASK_ID.match(text)
            tasks.append(
                {
                    "id": ident[1] if ident else None,
                    "line": int(match[1]),
                    "text": text,
                    "reason": "",
                    "next_action": "",
                }
            )
    return tasks


def verification_retry(text: str, before: str, after: str) -> bool:
    prior = {task["id"] or task["text"] for task in open_tasks(before)}
    remaining = open_tasks(after)
    if not remaining:
        return False
    notes = parse_verification_notes(text)
    return {task["id"] or task["text"] for task in remaining} < prior or any(
        task["id"] in notes and notes[task["id"]]["disposition"] == "retryable"
        for task in remaining
        if task["id"] is not None
    )


def build_verification_report(check_stdout: str, notes_text: str) -> VerificationReport:
    code, _, lines = check_stdout.partition("\n")
    if code == "verified":
        return {
            "kind": "stedra-checklist",
            "outcome": "verified",
            "code": "verified",
            "blocked": False,
            "reason": "",
            "next_action": "",
            "tasks": [],
        }
    if code == "missing_tasks":
        return {
            "kind": "stedra-checklist",
            "outcome": "buggy",
            "code": "missing_tasks",
            "blocked": False,
            "reason": "The verification checklist is missing.",
            "next_action": "Restore tasks.md in the feature folder and verify its tasks.",
            "tasks": [],
        }
    tasks = open_tasks(lines)
    if code != "open_tasks" or not tasks:
        raise ValueError("the final verification check did not report a valid outcome")
    notes = parse_verification_notes(notes_text)
    for task in tasks:
        ident = task["id"]
        if ident is not None and ident in notes:
            task["reason"] = notes[ident]["reason"]
            task["next_action"] = notes[ident]["next_action"]
    blocked = all(
        task["id"] is not None
        and task["id"] in notes
        and notes[task["id"]]["disposition"] == "blocked"
        for task in tasks
    )
    actions = {task["next_action"] for task in tasks}
    next_action = "Complete the open tasks and record the results before rechecking."
    if blocked:
        next_action = (
            next(iter(actions))
            if len(actions) == 1
            else "Resolve the blocked tasks listed in run verification, then retry."
        )
    return {
        "kind": "stedra-checklist",
        "outcome": "buggy",
        "code": "open_tasks",
        "blocked": blocked,
        "reason": (
            f"{len(tasks)} task(s) blocked by a prerequisite."
            if blocked
            else f"{len(tasks)} unfinished task(s) in tasks.md."
        ),
        "next_action": next_action,
        "tasks": tasks,
    }


def verification_report(outputs: dict[str, Any] | None) -> dict[str, Any] | None:
    report = (outputs or {}).get("verification")
    if isinstance(report, dict) and report.get("kind") == "stedra-checklist":
        return report
    return None


def run_verification_report(db: Database, run: Run) -> VerificationReport | dict[str, Any] | None:
    report = verification_report(run.outputs)
    if report is None or report.get("code") != "open_tasks" or "blocked" in report:
        return report
    checks = store.select(
        db,
        StepExec,
        "run_id = ? AND step_id = ? AND parent_exec_id IS NULL",
        (run.id, "converged-check"),
        order_by="id DESC",
    )
    attempts = store.select(
        db,
        StepExec,
        "run_id = ? AND step_id = ?",
        (run.id, "implement-remaining"),
        order_by="id DESC",
    )
    if not checks or not attempts:
        return report
    check_stdout = (checks[0].output or {}).get("stdout")
    notes_text = (attempts[0].output or {}).get("text")
    if not isinstance(check_stdout, str) or not isinstance(notes_text, str):
        return report
    try:
        rebuilt = build_verification_report(check_stdout, notes_text)
    except ValueError:
        return report
    return rebuilt if rebuilt["blocked"] else report
