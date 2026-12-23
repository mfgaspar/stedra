"""Serialized, resumable coding-agent turns for an Intention Foundation Grill."""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
import time
from contextlib import suppress
from dataclasses import asdict
from pathlib import Path, PureWindowsPath
from typing import TYPE_CHECKING
from unicodedata import category as unicode_category

from stedra.core import locks
from stedra.core import store as records
from stedra.core.ids import new_id
from stedra.core.models import Repo
from stedra.engines.base import (
    EngineOptions,
    EngineTask,
    MessageEvent,
    NoticeEvent,
    PlanEvent,
    ProgressEvent,
    TaskEvent,
    TextDeltaEvent,
    ToolCallEvent,
    ToolResultEvent,
    UsageEvent,
    with_stall_notices,
)
from stedra.grill import documents, index, presets, store
from stedra.grill.attachments import list_attachments
from stedra.grill.details import (
    call_details,
    file_action,
    notice_payload,
    result_details,
    task_payload,
)
from stedra.grill.details import (
    clean_text as _clean_text,
)
from stedra.grill.models import (
    GrillCoverageMode,
    GrillEventKind,
    GrillSession,
    GrillSessionStatus,
    GrillTurn,
    GrillTurnStatus,
)
from stedra.repos import git

if TYPE_CHECKING:
    from stedra.api.app import Server
    from stedra.engines.base import EngineRun

log = logging.getLogger(__name__)
_RETRY_SECONDS = 1.0
_STREAM_CHUNK_CHARS = 120  # a streamed reply is stored in pieces about this long
_STREAM_INTERVAL_SECONDS = 0.3
_STREAM_MAX_CHUNKS = 300  # per reply; the full text is in the transcript and the final message
_ACTIVITY_LABELS = {
    "apply_patch": "Edit files",
    "bash": "Run command",
    "create": "Create file",
    "edit": "Edit file",
    "glob": "Find files",
    "grep": "Search files",
    "ls": "List files",
    "read": "Read file",
    "read_file": "Read file",
    "skill": "Using skill",
    "task": "Delegate to subagent",
    "agent": "Delegate to subagent",
    "webfetch": "Fetch web page",
    "websearch": "Search the web",
    "view": "Read file",
    "write": "Write file",
    "write_file": "Write file",
}
_ACTIVITY_CATEGORIES = {
    "apply_patch": "file_change",
    "bash": "command",
    "create": "file_change",
    "edit": "file_change",
    "grep": "search",
    "agent": "subagent",
    "read": "read",
    "task": "subagent",
    "webfetch": "web",
    "websearch": "web",
    "read_file": "read",
    "view": "read",
    "write": "file_change",
    "write_file": "file_change",
}
_ACTIVITY_PATH_KEYS = ("file_path", "notebook_path", "path")
_DETAIL_LIMIT = 600
_THOUGHT_LIMIT = 2000  # reasoning is read, not just glanced at
_SKILL_NAME = re.compile(r"[A-Za-z0-9._-]{1,64}\Z")


def _plan_payload(event: PlanEvent) -> dict[str, object] | None:
    items = [
        {"text": _clean_text(item.text, 200), "status": item.status}
        for item in event.items[:30]
        if _clean_text(item.text, 200)
    ]
    return {"stage": "plan", "label": "Plan", "items": items} if items else None


def _progress_payload(event: ProgressEvent) -> dict[str, str] | None:
    if event.stage == "thinking":
        payload = {"stage": "thinking", "label": "Thinking"}
        detail = _clean_text(event.detail, _THOUGHT_LIMIT)
        if detail:
            payload["detail"] = detail
        return payload
    if event.stage == "intent":
        if not isinstance(event.label, str):
            return None
        label = "".join(char for char in event.label if unicode_category(char) != "Cc").strip()
        if not label:
            return None
        return {"stage": "intent", "label": label[:120]}
    if event.stage == "skill":
        name = event.label
        if isinstance(name, str) and _SKILL_NAME.fullmatch(name):
            label = f"Using {name}"
        else:
            label = "Using skill"
        return {"stage": "skill", "label": label}
    return None


def _activity_summary(
    name: str, inputs: dict[str, object], cwd: Path
) -> dict[str, str | int | bool]:
    tool = name.lower().rsplit("__", 1)[-1]
    category = _ACTIVITY_CATEGORIES.get(tool, "other")
    count = 1
    if category == "search":
        patterns = inputs.get("patterns")
        count = (
            sum(isinstance(pattern, str) and bool(pattern.strip()) for pattern in patterns)
            if isinstance(patterns, list)
            else 1
        )
        count = max(1, count)
    summary: dict[str, str | int | bool] = {
        "label": _ACTIVITY_LABELS.get(tool, "Agent action"),
        "category": category,
        "count": count,
    }
    if tool == "skill":
        return summary
    description = _clean_text(inputs.get("description"), 120)
    if description and category in {"command", "subagent"}:
        summary["description"] = description
    for key in _ACTIVITY_PATH_KEYS:
        value = inputs.get(key)
        if not isinstance(value, str):
            continue
        raw_path = value.strip()
        if not raw_path or any(ord(char) < 32 for char in raw_path):
            continue
        candidate = Path(raw_path)
        root = cwd.resolve()
        if candidate.is_absolute():
            try:
                candidate = candidate.relative_to(root)
            except ValueError:
                continue
        elif PureWindowsPath(raw_path).drive:
            continue
        if not candidate.parts or any(part == ".." for part in candidate.parts):
            continue
        relative_path = candidate.as_posix()
        if relative_path not in {"", "."}:
            summary["path"] = relative_path.removeprefix("./")
            break
    return summary


class _Stream:
    """Reply text waiting to be stored: sent in pieces so a long reply is not one event per
    token."""

    def __init__(self) -> None:
        self.pending = ""
        self.chunks = 0
        self.flushed = time.monotonic()

    def add(self, text: str) -> None:
        self.pending += text

    def due(self) -> bool:
        return len(self.pending) >= _STREAM_CHUNK_CHARS or (
            bool(self.pending) and time.monotonic() - self.flushed >= _STREAM_INTERVAL_SECONDS
        )

    def take(self) -> str:
        text, self.pending = self.pending, ""
        text = "".join(c for c in text if unicode_category(c) != "Cc" or c in "\n\t")
        self.flushed = time.monotonic()
        self.chunks += 1
        return text


def _normalize_call_id(call_id: str) -> str:
    return call_id.split("#", 1)[0]


class GrillCoordinator:
    def __init__(self, server: Server) -> None:
        self.server = server
        self.tasks: dict[str, asyncio.Task[None]] = {}
        self.running: dict[str, EngineRun] = {}
        self._last_notice: dict[tuple[str, str], tuple[str, str, str]] = {}

    def _resolved_defaults(self) -> tuple[str, str | None, list[str]]:
        requested_engine = self.server.config.defaults.engine
        engine_name = self.server.engines.resolve_engine(requested_engine)
        notices: list[str] = []
        if requested_engine != "auto" and engine_name != requested_engine:
            status = self.server.engines.statuses.get(requested_engine)
            reason = (
                "; ".join(status.problems)
                if status is not None and status.problems
                else "the engine is not ready"
            )
            notices.append(
                f"Configured engine {requested_engine!r} is unavailable ({reason}); "
                f"using {engine_name!r}."
            )
        model, model_notice = self.server.engines.resolve_model(
            engine_name, self.server.config.defaults.model
        )
        if model_notice:
            notices.append(model_notice)
        return engine_name, model, notices

    def create_session(
        self,
        repo: Repo,
        *,
        intention: str,
        preset: str,
        custom_document_paths: list[str] | None = None,
        coverage_mode: GrillCoverageMode = GrillCoverageMode.OPTIONAL,
        by: str | None,
    ) -> GrillSession:
        """Create an isolated branch/worktree and persist a new active session."""
        selected = presets.parse_preset(preset)
        if not intention.strip():
            raise ValueError("An Intention Foundation Grill session needs an intention")
        previous = store.active_session(self.server.db, repo.id)
        if previous is not None and self._has_unfinished_turn(previous.id):
            raise ValueError("Stop or finish the active Grill turn before starting a new session")
        prior_sessions = store.sessions(self.server.db, repo.id)
        document_source = prior_sessions[0] if prior_sessions else None

        engine_name, model, notices = self._resolved_defaults()
        engine = self.server.engines.get(engine_name)
        if not engine.resumes_sessions:
            raise ValueError(f"{engine_name} does not support resumable Grill sessions")
        problems = engine.check()
        if problems:
            raise ValueError(f"{engine_name} is not ready: {'; '.join(problems)}")

        repo_root = Path(repo.path).resolve()
        base = repo.default_branch or git.default_branch(repo_root)
        session_id = new_id("grill")
        branch = f"intention-foundation/grill-{session_id}"
        worktree = self.server.home.worktrees / repo.name / "grill" / session_id
        git.create_branch(repo_root, branch, base)
        try:
            git.worktree_add(repo_root, worktree, branch)
            documents.migrate_foundation_documents(worktree)
            if document_source is not None:
                self._copy_intention_documents(repo_root, repo, document_source, worktree)
            session = store.create_session(
                self.server.db,
                repo,
                session_id=session_id,
                by=by,
                intention=intention,
                preset=selected.value,
                custom_document_paths=custom_document_paths,
                coverage_mode=coverage_mode,
                engine=engine_name,
                model=model,
                requested_engine=self.server.config.defaults.engine,
                requested_model=self.server.config.defaults.model,
                branch=branch,
                worktree_path=str(worktree),
            )
            for notice in notices:
                store.append_event(
                    self.server.db,
                    session,
                    GrillEventKind.PROGRESS,
                    {
                        "stage": "notice",
                        "category": "engine",
                        "severity": "warning",
                        "label": notice,
                    },
                    by=by,
                )
        except Exception:
            self._remove_new_worktree(repo_root, worktree, branch)
            raise
        return session

    def _copy_intention_documents(
        self, repo_root: Path, repo: Repo, source: GrillSession, target: Path
    ) -> None:
        candidate = Path(source.worktree_path)
        if candidate.is_symlink():
            raise ValueError("The previous Grill worktree must not be a symbolic link")
        source_root = candidate.resolve()
        managed_root = (self.server.home.worktrees / repo.name / "grill").resolve()
        if not source_root.is_relative_to(managed_root) or not source_root.is_dir():
            raise ValueError(
                "The previous Grill worktree is missing or outside its managed directory"
            )
        if not any(
            item.path == source_root and item.branch == source.branch
            for item in git.worktree_list(repo_root)
        ):
            raise ValueError("The previous Grill worktree is not registered with Git")

        documents.migrate_foundation_documents(source_root)
        source_intention = source_root / ".intention"
        if not source_intention.exists():
            return
        for item in source_intention.rglob("*"):
            if item.is_symlink():
                raise ValueError(
                    "Intention documents in the previous Grill worktree must not be symbolic links"
                )
            relative = item.relative_to(source_root)
            destination = target / relative
            if item.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
            elif item.is_file():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, destination)
            else:
                raise ValueError(f"Cannot carry forward non-file Intention entry {relative}")

    def enqueue(
        self,
        session: GrillSession,
        text: str,
        *,
        key: str,
        by: str | None,
        attachments: list[str] | None = None,
    ) -> GrillTurn:
        if not text.strip():
            raise ValueError("A Grill turn needs a message")
        return store.enqueue_turn(
            self.server.db,
            session,
            key,
            {"text": text.strip(), "by": by, "attachments": attachments or []},
        )

    async def launch(self, repo: Repo, session: GrillSession) -> None:
        task = self.tasks.get(session.id)
        if task is not None and not task.done():
            return
        task = asyncio.create_task(self._drain(repo, session), name=f"grill {session.id}")
        self.tasks[session.id] = task
        task.add_done_callback(lambda _: self._forget(session.id, task))
        await asyncio.sleep(0)

    def _forget(self, session_id: str, task: asyncio.Task[None]) -> None:
        if self.tasks.get(session_id) is task:
            del self.tasks[session_id]

    async def _drain(self, repo: Repo, session: GrillSession) -> None:
        while True:
            outcome = await self.run_next(repo, session)
            if outcome is True:
                continue
            if outcome is None:
                return
            current = store.get_session(self.server.db, session.id)
            if (
                current is None
                or current.status is not GrillSessionStatus.ACTIVE
                or self._has_stalled_turn(session.id)
                or store.next_queued_turn(self.server.db, session.id) is None
            ):
                return
            await asyncio.sleep(_RETRY_SECONDS)

    async def run_next(self, repo: Repo, session: GrillSession) -> bool | None:
        """Run at most one queued turn under the project-level execution lock."""
        db = self.server.db
        current = store.get_session(db, session.id)
        if (
            current is None
            or current.status is not GrillSessionStatus.ACTIVE
            or self._has_stalled_turn(session.id)
        ):
            return False
        try:
            lock = locks.acquire(db, locks.repo_lock_key(repo.id))
        except locks.LockHeld:
            return False
        with lock:
            lock.keep_alive()
            turn = store.next_queued_turn(db, session.id)
            if turn is None:
                return False
            turn = store.update_turn(db, turn, status=GrillTurnStatus.RUNNING)
            store.append_event(
                db,
                current,
                GrillEventKind.STATUS,
                {"turn_id": turn.id, "state": "working"},
            )
            try:
                result_status = await self._execute(repo, current, turn)
            except asyncio.CancelledError:
                store.update_turn(
                    db,
                    turn,
                    status=GrillTurnStatus.NEEDS_RECONCILIATION,
                    result={
                        "error": (
                            "The server stopped during this turn; inspect the worktree "
                            "before continuing."
                        )
                    },
                )
                raise
            except Exception as exc:
                log.exception("Intention Foundation Grill turn %s failed", turn.id)
                failed = store.update_turn(
                    db,
                    turn,
                    status=GrillTurnStatus.FAILED,
                    result={"error": str(exc)},
                )
                store.append_event(
                    db,
                    current,
                    GrillEventKind.ERROR,
                    {"turn_id": turn.id, "error": str(exc)},
                )
                store.append_event(
                    db,
                    current,
                    GrillEventKind.STATUS,
                    {"turn_id": turn.id, "state": "failed"},
                )
                turn = failed
                result_status = GrillTurnStatus.FAILED
        if result_status is GrillTurnStatus.STOPPED:
            return None
        return True

    async def stop(self, session_id: str) -> None:
        run = self.running.get(session_id)
        if run is not None:
            await run.stop()

    async def shutdown(self) -> None:
        for session_id in list(self.running):
            await self.stop(session_id)
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task

    def recover(self) -> int:
        """Mark in-flight turns ambiguous rather than replaying a possibly applied prompt."""
        interrupted = store.mark_interrupted(self.server.db)
        for repo in records.select(self.server.db, Repo):
            for session in store.sessions(self.server.db, repo.id):
                documents.migrate_session_documents(self.server.home, repo, session)
        return interrupted

    async def _execute(self, repo: Repo, session: GrillSession, turn: GrillTurn) -> GrillTurnStatus:
        db = self.server.db
        defaults = self.server.config.defaults
        if session.requested_engine is None:
            session.requested_engine = defaults.engine
            session.requested_model = defaults.model
            records.update(db, session)
        if (
            defaults.engine != session.requested_engine
            or defaults.model != session.requested_model
        ):
            raise RuntimeError(
                "The configured engine or model changed after this Grill session started; "
                "start a new session to use the current configuration."
            )
        engine = self.server.engines.get(session.engine)
        engine_status = self.server.engines.statuses.get(session.engine)
        if engine_status is None or not engine_status.ready:
            reason = (
                "; ".join(engine_status.problems)
                if engine_status is not None and engine_status.problems
                else "readiness has not been discovered"
            )
            raise RuntimeError(f"{session.engine} is not ready for this Grill session: {reason}")
        if not engine.resumes_sessions:
            raise RuntimeError(f"{session.engine} no longer supports resumable Grill sessions")
        cwd = Path(session.worktree_path).resolve()
        allowed_root = (self.server.home.worktrees / repo.name / "grill").resolve()
        if not cwd.is_relative_to(allowed_root) or not cwd.is_dir():
            raise RuntimeError("The Grill worktree is missing or outside its managed directory")
        engine.install(cwd, worktree=True)
        prompt = self._prompt(session, turn)
        resumed_from = session.engine_session_id
        options = EngineOptions(
            model=session.model,
            engine_options={
                **self.server.config.engines.get(session.engine, {}),
                "transport": "sdk",
                "stream_text": True,
            },
            resume_session=session.engine_session_id,
            transcript=self.server.home.run_dir(turn.id) / "transcript.jsonl",
        )
        run = engine.start(EngineTask.skill("intention-foundation-grill", prompt), cwd, options)
        self.running[session.id] = run
        message_events = 0
        streams: dict[str, _Stream] = {}
        last_thought = ""
        activity_ids: dict[str, list[int]] = {}
        calls: dict[str, dict[str, object]] = {}
        changed_files: dict[str, str] = {}
        task_states: dict[str, str] = {}
        try:
            async for event in with_stall_notices(run.events()):
                if isinstance(event, TextDeltaEvent):
                    stream = streams.setdefault(event.message_id, _Stream())
                    stream.add(event.text)
                    if stream.due() and stream.chunks < _STREAM_MAX_CHUNKS:
                        store.append_event(
                            db,
                            session,
                            GrillEventKind.PROGRESS,
                            {
                                "turn_id": turn.id,
                                "stage": "stream",
                                "message_id": _clean_text(event.message_id, 80),
                                "index": stream.chunks,
                                "text": stream.take(),
                            },
                        )
                elif isinstance(event, MessageEvent):
                    streams.clear()
                    message_events += 1
                    store.append_event(
                        db,
                        session,
                        GrillEventKind.MESSAGE,
                        {"turn_id": turn.id, "role": "assistant", "text": event.text},
                    )
                elif isinstance(event, ProgressEvent):
                    payload = _progress_payload(event)
                    if payload is not None and payload.get("detail"):
                        if payload["detail"] == last_thought:
                            payload = None  # Copilot reports one reasoning twice
                        else:
                            last_thought = payload["detail"]
                    if payload is not None:
                        store.append_event(
                            db,
                            session,
                            GrillEventKind.PROGRESS,
                            {"turn_id": turn.id, **payload},
                        )
                elif isinstance(event, PlanEvent):
                    plan = _plan_payload(event)
                    if plan is not None:
                        store.append_event(
                            db,
                            session,
                            GrillEventKind.PROGRESS,
                            {"turn_id": turn.id, **plan},
                        )
                elif isinstance(event, ToolCallEvent):
                    summary = _activity_summary(event.name, event.input, cwd)
                    category = str(summary["category"])
                    activity = store.append_event(
                        db,
                        session,
                        GrillEventKind.ACTIVITY,
                        {
                            "turn_id": turn.id,
                            **summary,
                            **call_details(category, event.input),
                            **({"subagent": True} if event.parent_call_id else {}),
                            "state": "running",
                        },
                    )
                    call_id = _normalize_call_id(event.call_id)
                    activity_ids.setdefault(call_id, []).append(activity.seq)
                    path = summary.get("path")
                    calls.setdefault(call_id, {"category": category})
                    if category == "file_change" and isinstance(path, str):
                        calls[call_id]["file"] = (path, file_action(cwd, path))
                elif isinstance(event, ToolResultEvent):
                    call_id = _normalize_call_id(event.call_id)
                    activity_seqs = activity_ids.pop(call_id, []) or [None]
                    call = calls.pop(call_id, {})
                    result_info = result_details(
                        str(call.get("category", "other")), event.output, event.is_error
                    )
                    changed = call.get("file")
                    if changed and not event.is_error:
                        path, action = changed  # type: ignore[misc]
                        changed_files[path] = changed_files.get(path) or action
                    for activity_seq in activity_seqs:
                        completion: dict[str, object] = {
                            "turn_id": turn.id,
                            "state": "failed" if event.is_error else "done",
                            **({"result": result_info} if result_info else {}),
                        }
                        if activity_seq is not None:
                            completion["activity_seq"] = activity_seq
                        if event.duration_ms is not None:
                            completion["duration_ms"] = max(0, event.duration_ms)
                        store.append_event(db, session, GrillEventKind.ACTIVITY, completion)
                elif isinstance(event, NoticeEvent):
                    notice = notice_payload(event)
                    signature = (event.category, event.label, event.severity)
                    if notice is not None and (
                        event.category not in ("model", "mcp")
                        or self._last_notice.get((session.id, event.category)) != signature
                    ):
                        self._last_notice[(session.id, event.category)] = signature
                        store.append_event(
                            db, session, GrillEventKind.PROGRESS, {"turn_id": turn.id, **notice}
                        )
                elif isinstance(event, TaskEvent):
                    task = task_payload(event)
                    if task is not None and (
                        event.state != "running" or task["task_id"] not in task_states
                    ):
                        task_states[str(task["task_id"])] = event.state
                        store.append_event(
                            db, session, GrillEventKind.PROGRESS, {"turn_id": turn.id, **task}
                        )
                elif isinstance(event, UsageEvent):
                    store.append_event(
                        db,
                        session,
                        GrillEventKind.USAGE,
                        {"turn_id": turn.id, **asdict(event.usage)},
                    )
            result = run.result
        finally:
            self.running.pop(session.id, None)

        session.engine_session_id = result.session_id or session.engine_session_id
        records.update(db, session)
        if result.final_text.strip() and message_events == 0:
            store.append_event(
                db,
                session,
                GrillEventKind.MESSAGE,
                {
                    "turn_id": turn.id,
                    "role": "assistant",
                    "text": result.final_text,
                },
            )
        if changed_files:
            try:  # the index follows the documents; a failure must not fail the turn
                index.refresh_index(Path(session.worktree_path))
            except (OSError, ValueError):
                log.warning("Could not refresh the Intention index", exc_info=True)
            store.append_event(
                db,
                session,
                GrillEventKind.PROGRESS,
                {
                    "turn_id": turn.id,
                    "stage": "files",
                    "label": "Files changed",
                    "items": [
                        {"path": path, "action": action}
                        for path, action in list(changed_files.items())[:50]
                    ],
                },
            )
        usage = asdict(result.usage)
        usage_checkpoint = usage.copy()
        if (
            session.engine == "copilot"
            and resumed_from is not None
            and result.session_id == resumed_from
        ):
            previous = records.select(
                db,
                GrillTurn,
                "session_id = ? AND seq < ? AND result_json IS NOT NULL",
                (session.id, turn.seq),
                "seq DESC LIMIT 1",
            )
            if previous:
                earlier_result = previous[0].result or {}
                if earlier_result.get("engine_session_id") == resumed_from:
                    earlier = earlier_result.get("usage_checkpoint") or {}
                    for field in (
                        "input_tokens",
                        "output_tokens",
                        "cache_read_tokens",
                        "cache_write_tokens",
                        "cost_usd",
                        "turns",
                    ):
                        usage[field] = max(0, usage[field] - earlier.get(field, 0))
        status = GrillTurnStatus(result.status)
        store.update_turn(
            db,
            turn,
            status=status,
            result={
                "status": result.status,
                "error": result.error,
                "usage": usage,
                "usage_checkpoint": usage_checkpoint,
                "engine_session_id": session.engine_session_id,
                "model": result.model,
                "duration_ms": result.duration_ms,
            },
        )
        store.append_event(
            db,
            session,
            GrillEventKind.STATUS,
            {"turn_id": turn.id, "state": status.value},
        )
        if status is GrillTurnStatus.FAILED:
            store.append_event(
                db,
                session,
                GrillEventKind.ERROR,
                {"turn_id": turn.id, "error": result.error or "The engine failed"},
            )
        return status

    def _prompt(self, session: GrillSession, turn: GrillTurn) -> str:
        selected = (
            session.custom_document_paths
            if session.custom_document_paths is not None
            else list(presets.paths(session.preset))
        )
        label = (
            "Custom selection"
            if session.custom_document_paths is not None
            else presets.LABELS[presets.parse_preset(session.preset)]
        )
        if session.coverage_mode is GrillCoverageMode.MANDATORY:
            document_paths = "\n".join(f"- {path}" for path in selected)
            document_guidance = (
                f"Document coverage mode: {session.coverage_mode.value}\n"
                f"Required documents from the {label}:\n"
                f"{document_paths or '(none)'}\n"
                "Other catalog documents are optional, but may be created when useful.\n"
            )
        else:
            selected_paths = "\n".join(f"- {path}" for path in selected)
            document_guidance = (
                f"Document coverage mode: {session.coverage_mode.value}\n"
                f"Document selection reference: {label}\n"
                "Prioritize these documents, but use the conversation to decide which are "
                "actually needed. Other catalog documents are also available:\n"
                f"{selected_paths or '(none selected)'}\n"
            )
        attachments = list_attachments(self.server.db, session.id)
        attachment_paths = "\n".join(
            f"- {attachment.relative_path}: {attachment.worktree_path}"
            for attachment in attachments
        )
        return (
            f"Project intention: {session.intention}\n"
            f"{document_guidance}\n"
            "Uploaded source material, read-only context outside the Foundation review diff:\n"
            f"{attachment_paths or '(none)'}\n\n"
            "Documents:\n"
            "When the user's message settles something, write it into the matching `.intention/` "
            "documents in this same turn, before your next question, and say which files "
            "changed. Do not leave settled decisions only in the conversation.\n\n"
            "Question cards:\n"
            "For decisions with multiple alternatives, provide clickable options in a "
            "`grill-question` JSON fence, not only in prose. For `single_select` and "
            "`multi_select`, always try to recommend the best fit: mark exactly one option with "
            '`"recommended": true` and explain why in its `description`. If trade-offs are '
            "close, still choose a tentative recommendation and explain the uncertainty. Use "
            "one card per distinct decision; reserve text cards for genuinely open-ended "
            "questions, and do not repeat a card question in prose.\n\n"
            f"User message:\n{turn.payload.get('text', '')}"
        )

    def _has_unfinished_turn(self, session_id: str) -> bool:
        return (
            self._has_stalled_turn(session_id)
            or self.server.db.execute(
                "SELECT 1 FROM grill_turns WHERE session_id = ? AND status = 'queued' LIMIT 1",
                (session_id,),
            ).fetchone()
            is not None
        )

    def _has_stalled_turn(self, session_id: str) -> bool:
        return (
            self.server.db.execute(
                "SELECT 1 FROM grill_turns WHERE session_id = ?"
                " AND status IN ('running', 'needs_reconciliation') LIMIT 1",
                (session_id,),
            ).fetchone()
            is not None
        )

    @staticmethod
    def _remove_new_worktree(repo_root: Path, worktree: Path, branch: str) -> None:
        if worktree.exists():
            git.run_git(repo_root, "worktree", "remove", "--force", str(worktree), check=False)
        git.run_git(repo_root, "branch", "-D", branch, check=False)
        git.worktree_prune(repo_root)
