"""The audit trail: who did what, and whether it was allowed."""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from stedra.access.models import AuditEntry
from stedra.core import store
from stedra.core.db import Database, format_ts


def record(
    db: Database,
    *,
    actor_id: str,
    actor_name: str,
    action: str,
    repo_id: str | None = None,
    work_item_id: str | None = None,
    run_id: str | None = None,
    detail: dict[str, Any] | None = None,
    result: str = "ok",
) -> AuditEntry:
    entry = AuditEntry(
        actor_id=actor_id,
        actor_name=actor_name,
        action=action,
        repo_id=repo_id,
        work_item_id=work_item_id,
        run_id=run_id,
        detail=detail or {},
        result=result,  # type: ignore[arg-type]  # validated by the model
    )
    store.insert(db, entry)
    return entry


def _ts(value: str | datetime) -> str:
    return format_ts(value) if isinstance(value, datetime) else value


def query(
    db: Database,
    *,
    repo_ids: set[str] | None,
    actor_id: str | None = None,
    action: str | None = None,
    since: str | datetime | None = None,
    until: str | datetime | None = None,
    work_item_id: str | None = None,
    limit: int = 100,
    before: str | None = None,
    or_actor_id: str | None = None,
    or_actor_repo_ids: set[str] | None = None,
    or_action_actor: tuple[str, str] | None = None,
    or_action_repo_ids: set[str] | None = None,
    or_action_linked_run: bool = False,
) -> list[AuditEntry]:
    """Entries newest first. ``repo_ids=None`` means every repo; ``before`` is an entry id.

    ``or_actor_id`` widens a repo set: an entry matches when it is in one of ``repo_ids`` *or*
    was made by that actor (so an empty set plus an actor is just that actor's entries).
    ``or_action_actor`` adds matching actions by an actor in the given repos; optionally those
    entries must reference a run linked to the same repo. The other filters still all apply."""
    clauses: list[str] = []
    params: list[Any] = []
    if repo_ids is not None:
        scope: list[str] = []
        if repo_ids:
            scope.append(f"repo_id IN ({', '.join('?' for _ in repo_ids)})")
            params.extend(sorted(repo_ids))
        if or_actor_id is not None:
            actor_scope = "actor_id = ?"
            if or_actor_repo_ids is not None:
                if or_actor_repo_ids:
                    actor_scope += f" AND repo_id IN ({', '.join('?' for _ in or_actor_repo_ids)})"
                else:
                    actor_scope = ""
            if actor_scope:
                scope.append(actor_scope)
                params.append(or_actor_id)
                if or_actor_repo_ids:
                    params.extend(sorted(or_actor_repo_ids))
        if or_action_actor is not None and or_action_repo_ids:
            fallback_actor_id, fallback_action = or_action_actor
            action_scope = (
                "actor_id = ? AND action = ? AND repo_id IN "
                f"({', '.join('?' for _ in or_action_repo_ids)})"
            )
            params.extend((fallback_actor_id, fallback_action, *sorted(or_action_repo_ids)))
            if or_action_linked_run:
                action_scope += (
                    " AND run_id IS NOT NULL AND EXISTS (SELECT 1 FROM runs AS linked_run"
                    " WHERE linked_run.id = audit.run_id AND linked_run.repo_id = audit.repo_id)"
                )
            scope.append(action_scope)
        if not scope:
            return []
        clauses.append("(" + " OR ".join(scope) + ")")
    for column, value in (
        ("actor_id", actor_id),
        ("action", action),
        ("work_item_id", work_item_id),
    ):
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    if since is not None:
        clauses.append("ts >= ?")
        params.append(_ts(since))
    if until is not None:
        clauses.append("ts <= ?")
        params.append(_ts(until))
    if before is not None:
        clauses.append("id < ?")
        params.append(before)
    sql = "SELECT * FROM audit"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)
    return [AuditEntry.from_row(row) for row in db.execute(sql, tuple(params))]


CSV_COLUMNS = (
    "id", "ts", "actor_id", "actor_name", "action", "repo_id", "work_item_id", "run_id", "result",
    "detail",
)  # fmt: skip


# = + - @ and their full-width forms, after anything that isn't a visible character
_FORMULA = re.compile(r"[\t\r\n]|[\s\x00-\x1f\x7f-\xa0\u200b-\u200f\u2060\ufeff]*[=+\-@＝＋－＠]")


def _safe_cell(value: str) -> str:
    """Stop a spreadsheet reading the cell as a formula, also after leading spaces, control or
    invisible characters, which some of them skip."""
    return "'" + value if _FORMULA.match(value) else value


def to_csv(entries: Sequence[AuditEntry]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for e in entries:
        cells = [
            e.id, format_ts(e.ts), e.actor_id, e.actor_name, e.action, e.repo_id or "",
            e.work_item_id or "", e.run_id or "", e.result,
            json.dumps(e.detail, sort_keys=True),
        ]  # fmt: skip
        writer.writerow([_safe_cell(c) for c in cells])
    return out.getvalue()
