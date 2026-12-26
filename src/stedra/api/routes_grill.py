"""HTTP API for Intention Foundation Grill sessions."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator

from stedra.access import audit
from stedra.access.principal import Action, require
from stedra.api.deps import P, S, speaker
from stedra.core.db import Database
from stedra.core.models import Repo
from stedra.grill import attachments, documents, presets, publish, store
from stedra.grill.attachments import (
    AttachmentInput,
    GrillAttachmentError,
    GrillAttachmentTooLarge,
)
from stedra.grill.models import (
    GrillAttachment,
    GrillCoverageMode,
    GrillEvent,
    GrillSession,
    GrillSessionStatus,
    GrillTurn,
)
from stedra.repos import files as repo_files
from stedra.repos import git, registry

router = APIRouter(prefix="/repos/{repo}/grill", tags=["Intention Foundation Grill"])
POLL_SECONDS = 0.25
HEARTBEAT_SECONDS = 15.0


class StartGrill(BaseModel):
    intention: str = Field(min_length=1)
    preset: str = "shipped-defaults"
    custom_document_paths: list[str] | None = None
    coverage_mode: GrillCoverageMode = GrillCoverageMode.OPTIONAL

    @model_validator(mode="after")
    def valid_values(self) -> StartGrill:
        if not self.intention.strip():
            raise ValueError("intention must not be blank")
        presets.parse_preset(self.preset)
        _validate_custom_document_paths(self.custom_document_paths)
        return self


class SendMessage(BaseModel):
    text: str = Field(min_length=1)
    key: str | None = Field(default=None, min_length=1)
    attachments: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def nonblank(self) -> SendMessage:
        if not self.text.strip():
            raise ValueError("text must not be blank")
        if len(self.attachments) != len(set(self.attachments)):
            raise ValueError("attachments must not contain duplicate ids")
        return self


class ChangePreset(BaseModel):
    preset: str
    custom_document_paths: list[str] | None = None

    @model_validator(mode="after")
    def valid_preset(self) -> ChangePreset:
        presets.parse_preset(self.preset)
        _validate_custom_document_paths(self.custom_document_paths)
        return self


def _validate_custom_document_paths(paths: list[str] | None) -> None:
    if paths is None:
        return
    if len(paths) != len(set(paths)):
        raise ValueError("custom_document_paths must not contain duplicates")
    allowed = set(presets.paths(presets.Preset.ALL))
    unknown = sorted(set(paths) - allowed)
    if unknown:
        raise ValueError(
            "custom_document_paths contains paths outside the Foundation catalog: "
            + ", ".join(unknown)
        )


def _repo(server: S, p: P, name: str, action: Action) -> Repo:
    found = registry.get_repo(server.db, name)
    require(server.db, p, action, found)
    return found


def _session(server: S, repo: Repo, session_id: str) -> GrillSession:
    session = store.get_session(server.db, session_id)
    if session is None or session.repo_id != repo.id:
        raise HTTPException(404, f"Grill session {session_id!r} not found")
    return session


def _session_json(session: GrillSession) -> dict[str, Any]:
    preset = presets.parse_preset(session.preset)
    document_paths = (
        session.custom_document_paths
        if session.custom_document_paths is not None
        else list(presets.paths(preset))
    )
    return {
        "id": session.id,
        "status": session.status.value,
        "version": session.version,
        "intention": session.intention,
        "preset": preset.value,
        "preset_label": presets.LABELS[preset],
        "document_paths": document_paths,
        "custom_document_paths": session.custom_document_paths,
        "coverage_mode": session.coverage_mode.value,
        "engine": session.engine,
        "model": session.model,
        "branch": session.branch,
        "created_at": session.created_at.isoformat(),
        "archived_at": session.archived_at.isoformat() if session.archived_at else None,
    }


def _event_json(event: GrillEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "seq": event.seq,
        "kind": event.kind.value,
        "at": event.created_at.isoformat(),
        "by": event.by,
        "payload": event.payload,
    }


def _turn_json(turn: GrillTurn) -> dict[str, Any]:
    return {
        "id": turn.id,
        "seq": turn.seq,
        "status": turn.status.value,
        "payload": turn.payload,
        "result": turn.result,
        "created_at": turn.created_at.isoformat(),
        "updated_at": turn.updated_at.isoformat(),
    }


def _attachment_json(attachment: GrillAttachment) -> dict[str, Any]:
    return {
        "id": attachment.id,
        "relative_path": attachment.relative_path,
        "size": attachment.size,
        "content_type": attachment.content_type,
        "created_at": attachment.created_at.isoformat(),
    }


def _unpublished(server: S, repo: Repo, session: GrillSession) -> bool:
    """Whether the session's documents are not all on the default branch yet."""
    if session.status is not GrillSessionStatus.ACTIVE:
        return False
    try:
        worktree = documents.session_worktree(server.home, repo, session)
        if worktree is None:
            return False
        default = repo.default_branch or git.default_branch(Path(repo.path))
        return publish.is_unpublished(worktree, session.branch, default)
    except (documents.GrillDocumentError, git.GitError, OSError):
        return False


def _session_view(server: S, session: GrillSession, repo: Repo | None = None) -> dict[str, Any]:
    turns = store.turns(server.db, session.id)
    total_cost = sum(
        float((turn.result or {}).get("usage", {}).get("cost_usd", 0.0)) for turn in turns
    )
    return {
        "session": _session_json(session),
        "turns": [_turn_json(turn) for turn in turns],
        "events": [_event_json(event) for event in store.events(server.db, session.id)],
        "attachments": [
            _attachment_json(item) for item in attachments.list_attachments(server.db, session.id)
        ],
        "spend_usd": round(total_cost, 10),
        "unpublished": _unpublished(server, repo, session) if repo else False,
    }


@router.get("/presets")
def list_presets(server: S, p: P, repo: str) -> list[dict[str, Any]]:
    _repo(server, p, repo, Action.VIEW)
    all_paths = presets.paths(presets.Preset.ALL)
    return [
        {
            "id": preset.value,
            "label": presets.LABELS[preset],
            "included_documents": list(presets.paths(preset)),
            "omitted_documents": [path for path in all_paths if path not in presets.paths(preset)],
        }
        for preset in presets.Preset
    ]


@router.get("")
def active_grill(server: S, p: P, repo: str) -> dict[str, Any]:
    found = _repo(server, p, repo, Action.VIEW)
    session = store.active_session(server.db, found.id)
    return _session_view(server, session, found) if session else {"session": None, "spend_usd": 0.0}


@router.get("/sessions")
def list_grills(server: S, p: P, repo: str) -> list[dict[str, Any]]:
    found = _repo(server, p, repo, Action.VIEW)
    return [
        {
            "session": _session_json(session),
            "spend_usd": _session_view(server, session)["spend_usd"],
        }
        for session in store.sessions(server.db, found.id)
    ]


@router.post("/sessions", status_code=201)
async def start_grill(server: S, p: P, repo: str, body: StartGrill) -> dict[str, Any]:
    found = _repo(server, p, repo, Action.WORK)
    session = server.grill.create_session(
        found,
        intention=body.intention,
        preset=body.preset,
        custom_document_paths=body.custom_document_paths,
        coverage_mode=body.coverage_mode,
        by=p.name,
    )
    audit.record(
        server.db,
        actor_id=p.id,
        actor_name=p.name,
        action="grill_start",
        repo_id=found.id,
        detail={
            "session_id": session.id,
            "preset": session.preset,
            "custom_document_paths": session.custom_document_paths,
            "coverage_mode": session.coverage_mode.value,
        },
    )
    return _session_view(server, session)


@router.get("/sessions/{session_id}")
def get_grill(server: S, p: P, repo: str, session_id: str) -> dict[str, Any]:
    found = _repo(server, p, repo, Action.VIEW)
    return _session_view(server, _session(server, found, session_id), found)


@router.post("/sessions/{session_id}/messages", status_code=202)
async def send_message(
    server: S,
    p: P,
    repo: str,
    session_id: str,
    body: SendMessage,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    found = _repo(server, p, repo, Action.WORK)
    session = _session(server, found, session_id)
    key = body.key or idempotency_key
    if key is None:
        raise HTTPException(422, "Provide an Idempotency-Key header or body key")
    try:
        attachments.attachments_by_id(server.db, session.id, body.attachments)
        turn = server.grill.enqueue(
            session,
            body.text,
            key=key,
            by=speaker(p, None),
            attachments=body.attachments,
        )
    except GrillAttachmentError as exc:
        raise HTTPException(422, str(exc)) from exc
    await server.grill.launch(found, session)
    return _turn_json(turn)


@router.patch("/sessions/{session_id}")
def change_preset(
    server: S, p: P, repo: str, session_id: str, body: ChangePreset
) -> dict[str, Any]:
    found = _repo(server, p, repo, Action.WORK)
    session = _session(server, found, session_id)
    try:
        updated = store.update_preset(
            server.db,
            session,
            body.preset,
            custom_document_paths=body.custom_document_paths,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    audit.record(
        server.db,
        actor_id=p.id,
        actor_name=p.name,
        action="grill_change_preset",
        repo_id=found.id,
        detail={
            "session_id": session.id,
            "preset": updated.preset,
            "custom_document_paths": updated.custom_document_paths,
        },
    )
    return _session_json(updated)


@router.post("/sessions/{session_id}/attachments", status_code=201)
async def upload_attachments(
    server: S,
    p: P,
    repo: str,
    session_id: str,
    files: list[UploadFile],
) -> list[dict[str, Any]]:
    found = _repo(server, p, repo, Action.WORK)
    session = _session(server, found, session_id)
    if len(files) > attachments.MAX_ATTACHMENT_FILES:
        raise HTTPException(
            422, f"Attach at most {attachments.MAX_ATTACHMENT_FILES} files at once"
        )
    uploads: list[AttachmentInput] = []
    left = attachments.MAX_REQUEST_SIZE
    for file in files:
        data = await file.read(min(attachments.MAX_ATTACHMENT_SIZE, left) + 1)
        if len(data) > attachments.MAX_ATTACHMENT_SIZE:
            raise HTTPException(413, f"{file.filename!r} exceeds the 10 MiB per-file limit")
        left -= len(data)
        if left < 0:
            raise HTTPException(413, "The attachment batch exceeds the 25 MiB total limit")
        uploads.append(AttachmentInput(file.filename or "", data, file.content_type))
    try:
        saved = attachments.attach_files(server.db, server.home, session, uploads, by=p.name)
    except GrillAttachmentTooLarge as exc:
        raise HTTPException(413, str(exc)) from exc
    except GrillAttachmentError as exc:
        raise HTTPException(422, str(exc)) from exc
    audit.record(
        server.db,
        actor_id=p.id,
        actor_name=p.name,
        action="grill_attachment_upload",
        repo_id=found.id,
        detail={"session_id": session.id, "paths": [item.relative_path for item in saved]},
    )
    return [_attachment_json(item) for item in saved]


def _document_response(server: S, repo: Repo, session: GrillSession | None) -> dict[str, Any]:
    try:
        return documents.list_documents(server.home, repo, session)
    except documents.GrillDocumentError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/documents")
def list_active_documents(server: S, p: P, repo: str) -> dict[str, Any]:
    found = _repo(server, p, repo, Action.VIEW)
    session = store.active_session(server.db, found.id)
    return _document_response(server, found, session)


@router.get("/documents/content")
def read_active_document(
    server: S,
    p: P,
    repo: str,
    path: Annotated[str, Query(min_length=1)],
) -> dict[str, Any]:
    found = _repo(server, p, repo, Action.VIEW)
    session = store.active_session(server.db, found.id)
    return _read_document(server, found, path, session)


@router.get("/sessions/{session_id}/documents")
def list_session_documents(server: S, p: P, repo: str, session_id: str) -> dict[str, Any]:
    found = _repo(server, p, repo, Action.VIEW)
    session = _session(server, found, session_id)
    return _document_response(server, found, session)


@router.get("/sessions/{session_id}/documents/content")
def read_session_document(
    server: S,
    p: P,
    repo: str,
    session_id: str,
    path: Annotated[str, Query(min_length=1)],
) -> dict[str, Any]:
    found = _repo(server, p, repo, Action.VIEW)
    session = _session(server, found, session_id)
    return _read_document(server, found, path, session)


def _read_document(
    server: S, repo: Repo, path: str, session: GrillSession | None
) -> dict[str, Any]:
    try:
        content = documents.read_document(server.home, repo, path, session)
    except (repo_files.FileError, documents.GrillDocumentError) as exc:
        raise HTTPException(422, str(exc)) from exc
    if content is None:
        raise HTTPException(404, f"No Intention Foundation document {path!r}")
    return content.json()


@router.post("/sessions/{session_id}/publish")
async def publish_grill(server: S, p: P, repo: str, session_id: str) -> dict[str, Any]:
    """Commit the session's `.intention/` documents and merge them into the default branch
    (local only; nothing is pushed)."""
    found = _repo(server, p, repo, Action.WORK)
    session = _session(server, found, session_id)
    if store.running_turn(server.db, session.id) is not None:
        raise HTTPException(409, "The agent is still working; publish when its turn ends")
    try:
        worktree = documents.session_worktree(server.home, found, session)
        if worktree is None:
            raise documents.GrillDocumentError("This session has no worktree")
        default = found.default_branch or git.default_branch(Path(found.path))
        done = await asyncio.to_thread(
            publish.publish, Path(found.path), worktree, session.branch, default
        )
    except (documents.GrillDocumentError, publish.PublishError, git.GitError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"branch": done.branch, "committed": done.committed, "merged": done.merged}


@router.post("/sessions/{session_id}/stop")
async def stop_grill(server: S, p: P, repo: str, session_id: str) -> dict[str, Any]:
    found = _repo(server, p, repo, Action.WORK)
    session = _session(server, found, session_id)
    await server.grill.stop(session.id)
    return _session_view(server, session)


async def _event_stream(
    db: Database,
    session_id: str,
    after_seq: int,
    disconnected: Any,
) -> AsyncIterator[str]:
    last_seq = after_seq
    idle = 0.0
    while True:
        if await disconnected():
            return
        events = await asyncio.to_thread(store.events, db, session_id, after_seq=last_seq)
        for event in events:
            last_seq = event.seq
            yield f"event: grill_event\ndata: {json.dumps(_event_json(event))}\n\n"
        session = await asyncio.to_thread(store.get_session, db, session_id)
        if session is None or (session.status.value == "archived" and not events):
            return
        if events:
            idle = 0.0
        else:
            idle += POLL_SECONDS
            if idle >= HEARTBEAT_SECONDS:
                idle = 0.0
                yield ": keep-alive\n\n"
        await asyncio.sleep(POLL_SECONDS)


@router.get("/sessions/{session_id}/events")
def grill_events(
    server: S,
    p: P,
    repo: str,
    session_id: str,
    request: Request,
    after_seq: Annotated[int, Query(ge=0)] = 0,
) -> StreamingResponse:
    found = _repo(server, p, repo, Action.VIEW)
    _session(server, found, session_id)
    return StreamingResponse(
        _event_stream(server.db, session_id, after_seq, request.is_disconnected),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
