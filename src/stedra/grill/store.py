"""SQLite persistence for Grill sessions, turns and ordered events."""

from __future__ import annotations

from typing import Any

from stedra.core import store as records
from stedra.core.db import Database, IntegrityError, utcnow
from stedra.core.ids import new_id
from stedra.core.models import Repo
from stedra.grill.models import (
    GrillAttachment,
    GrillCoverageMode,
    GrillEvent,
    GrillEventKind,
    GrillSession,
    GrillSessionStatus,
    GrillTurn,
    GrillTurnStatus,
)


def active_session(db: Database, repo_id: str) -> GrillSession | None:
    found = records.select(db, GrillSession, "repo_id = ? AND status = 'active'", (repo_id,))
    return found[0] if found else None


def get_session(db: Database, session_id: str) -> GrillSession | None:
    return records.get(db, GrillSession, session_id)


def sessions(db: Database, repo_id: str) -> list[GrillSession]:
    return records.select(db, GrillSession, "repo_id = ?", (repo_id,), "created_at DESC, id DESC")


def create_session(
    db: Database,
    repo: Repo,
    *,
    session_id: str | None = None,
    by: str | None,
    intention: str,
    preset: str,
    custom_document_paths: list[str] | None = None,
    coverage_mode: GrillCoverageMode = GrillCoverageMode.OPTIONAL,
    engine: str,
    model: str | None,
    requested_engine: str | None = None,
    requested_model: str | None = None,
    branch: str,
    worktree_path: str,
) -> GrillSession:
    """Archive the prior idle session and create a fresh session in one transaction."""
    if not intention.strip():
        raise ValueError("A Grill session needs an intention")
    try:
        with db.transaction():
            previous = active_session(db, repo.id)
            if previous is not None:
                pending = db.execute(
                    "SELECT 1 FROM grill_turns WHERE session_id = ?"
                    " AND status IN ('queued', 'running', 'needs_reconciliation') LIMIT 1",
                    (previous.id,),
                ).fetchone()
                if pending is not None:
                    raise ValueError(
                        "Stop or finish the active Grill turn before starting a new session"
                    )
                previous.status = GrillSessionStatus.ARCHIVED
                previous.archived_at = utcnow()
                records.update(db, previous)
                _append_event(db, previous, GrillEventKind.STATUS, {"state": "archived"}, by=by)
            session = GrillSession(
                id=session_id or new_id("grill"),
                repo_id=repo.id,
                intention=intention.strip(),
                preset=preset,
                custom_document_paths=custom_document_paths,
                coverage_mode=coverage_mode,
                engine=engine,
                model=model,
                requested_engine=requested_engine,
                requested_model=requested_model,
                branch=branch,
                worktree_path=worktree_path,
                created_by=by,
            )
            records.insert(db, session)
            _append_event(
                db,
                session,
                GrillEventKind.STATUS,
                {"state": "active", "preset": preset, "engine": engine, "model": model},
                by=by,
            )
            return session
    except IntegrityError as exc:
        raise ValueError(
            "This project already has an active Intention Foundation Grill session"
        ) from exc


def update_preset(
    db: Database,
    session: GrillSession,
    preset: str,
    custom_document_paths: list[str] | None = None,
) -> GrillSession:
    if session.status is not GrillSessionStatus.ACTIVE:
        raise ValueError("Archived Grill sessions cannot be changed")
    with db.transaction():
        session.preset = preset
        session.custom_document_paths = custom_document_paths
        records.update(db, session)
        _append_event(
            db,
            session,
            GrillEventKind.STATUS,
            {
                "state": "preset_changed",
                "preset": preset,
                "custom_document_paths": custom_document_paths,
            },
            by=None,
        )
    return session


def enqueue_turn(
    db: Database, session: GrillSession, key: str, payload: dict[str, Any]
) -> GrillTurn:
    """Accept an idempotent turn and record its message event atomically."""
    if session.status is not GrillSessionStatus.ACTIVE:
        raise ValueError("Cannot send to an archived Grill session")
    with db.transaction():
        existing = records.select(db, GrillTurn, "session_id = ? AND key = ?", (session.id, key))
        if existing:
            return existing[0]
        row = db.execute(
            "SELECT COALESCE(MAX(seq), 0) FROM grill_turns WHERE session_id = ?",
            (session.id,),
        ).fetchone()
        turn = records.insert(
            db,
            GrillTurn(
                id=new_id("grillturn"),
                session_id=session.id,
                seq=int(row[0]) + 1,
                key=key,
                payload=payload,
            ),
        )
        _append_event(
            db,
            session,
            GrillEventKind.MESSAGE,
            {
                "role": "user",
                "turn_id": turn.id,
                "text": payload.get("text", ""),
                "attachments": payload.get("attachments", []),
            },
            by=str(payload.get("by") or "") or None,
        )
    return turn


def update_turn(db: Database, turn: GrillTurn, **changes: Any) -> GrillTurn:
    with db.transaction():
        current = records.get(db, GrillTurn, turn.id)
        if current is None:
            raise LookupError(f"Grill turn {turn.id!r} not found")
        for key, value in changes.items():
            setattr(current, key, value)
        current.updated_at = utcnow()
        records.update(db, current)
    return current


def append_event(
    db: Database,
    session: GrillSession,
    kind: GrillEventKind,
    payload: dict[str, Any],
    *,
    by: str | None = None,
) -> GrillEvent:
    with db.transaction():
        return _append_event(db, session, kind, payload, by=by)


def _append_event(
    db: Database,
    session: GrillSession,
    kind: GrillEventKind,
    payload: dict[str, Any],
    *,
    by: str | None,
) -> GrillEvent:
    row = db.execute(
        "SELECT COALESCE(MAX(seq), 0) FROM grill_events WHERE session_id = ?", (session.id,)
    ).fetchone()
    event = records.insert(
        db,
        GrillEvent(
            id=new_id("grillevent"),
            session_id=session.id,
            seq=int(row[0]) + 1,
            kind=kind,
            payload=payload,
            by=by,
        ),
    )
    db.execute("UPDATE grill_sessions SET version = version + 1 WHERE id = ?", (session.id,))
    version = db.execute(
        "SELECT version FROM grill_sessions WHERE id = ?", (session.id,)
    ).fetchone()
    session.version = int(version[0])
    return event


def events(
    db: Database, session_id: str, *, after_seq: int = 0, limit: int = 1000
) -> list[GrillEvent]:
    return records.select(
        db,
        GrillEvent,
        "session_id = ? AND seq > ?",
        (session_id, after_seq),
        f"seq ASC LIMIT {int(limit)}",
    )


def turns(db: Database, session_id: str) -> list[GrillTurn]:
    return records.select(db, GrillTurn, "session_id = ?", (session_id,), "seq")


def insert_attachment(db: Database, attachment: GrillAttachment) -> GrillAttachment:
    return records.insert(db, attachment)


def get_attachment(db: Database, attachment_id: str) -> GrillAttachment | None:
    return records.get(db, GrillAttachment, attachment_id)


def attachments(db: Database, session_id: str) -> list[GrillAttachment]:
    return records.select(db, GrillAttachment, "session_id = ?", (session_id,), "created_at, id")


def mark_interrupted(db: Database) -> int:
    interrupted = records.select(db, GrillTurn, "status = 'running'")
    for turn in interrupted:
        turn.status = GrillTurnStatus.NEEDS_RECONCILIATION
        turn.result = {
            "error": (
                "The server restarted during this turn; inspect the worktree before continuing."
            )
        }
        turn.updated_at = utcnow()
        records.update(db, turn)
        session = get_session(db, turn.session_id)
        if session is not None:
            append_event(
                db,
                session,
                GrillEventKind.ERROR,
                {"turn_id": turn.id, **(turn.result or {})},
            )
    return len(interrupted)


def next_queued_turn(db: Database, session_id: str) -> GrillTurn | None:
    found = records.select(
        db,
        GrillTurn,
        "session_id = ? AND status = 'queued'",
        (session_id,),
        "seq ASC LIMIT 1",
    )
    return found[0] if found else None


def running_turn(db: Database, session_id: str) -> GrillTurn | None:
    found = records.select(db, GrillTurn, "session_id = ? AND status = 'running'", (session_id,))
    return found[0] if found else None
