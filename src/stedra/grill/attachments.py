"""Session-owned source attachments, materialized outside Git's review diff."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from stedra.core.home import Home
from stedra.core.ids import new_id
from stedra.grill import store
from stedra.grill.models import GrillAttachment, GrillSessionStatus
from stedra.repos import files as repo_files
from stedra.repos import git

if TYPE_CHECKING:
    from stedra.core.db import Database
    from stedra.grill.models import GrillSession

MAX_ATTACHMENT_FILES = 10
MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024
MAX_REQUEST_SIZE = 25 * 1024 * 1024
_SESSION_ID = re.compile(r"[A-Za-z0-9_-]+\Z")


class GrillAttachmentError(ValueError):
    """An attachment batch is unsupported, unsafe, or outside its size limits."""


class GrillAttachmentTooLarge(GrillAttachmentError):
    """An attachment exceeds an individual or request size limit."""


@dataclass(frozen=True)
class AttachmentInput:
    relative_path: str
    data: bytes
    content_type: str | None = None


def attach_files(
    db: Database,
    home: Home,
    session: GrillSession,
    uploads: list[AttachmentInput],
    *,
    by: str | None,
) -> list[GrillAttachment]:
    """Persist uploads outside the branch and expose ignored copies to the SDK."""
    if session.status is not GrillSessionStatus.ACTIVE:
        raise GrillAttachmentError("Archived Grill sessions cannot accept attachments")
    if not _SESSION_ID.fullmatch(session.id):
        raise GrillAttachmentError("Invalid Grill session identifier")
    validated = validate_uploads(uploads)
    candidate_worktree = Path(session.worktree_path)
    if candidate_worktree.is_symlink():
        raise GrillAttachmentError("The Grill worktree must not be a symbolic link")
    worktree = candidate_worktree.resolve()
    managed_worktrees = home.worktrees.resolve()
    if not worktree.is_relative_to(managed_worktrees) or not worktree.is_dir():
        raise GrillAttachmentError("The Grill worktree is missing or unmanaged")

    source_root = home.root / "grill" / session.id / "attachments"
    if any(
        path.is_symlink()
        for path in (
            home.root / "grill",
            home.root / "grill" / session.id,
            source_root,
        )
    ):
        raise GrillAttachmentError("Attachment storage must not contain symbolic links")
    if not source_root.resolve().is_relative_to(home.root.resolve()):
        raise GrillAttachmentError("Attachment storage is outside the Stedra home")
    source_root.mkdir(parents=True, exist_ok=True)
    workspace_root = Path(".stedra") / "grill-context" / session.id
    exclude_pattern = f"/{workspace_root.as_posix()}/"
    _exclude_from_git(worktree, exclude_pattern)

    saved: list[GrillAttachment] = []
    created_dirs: list[Path] = []
    try:
        for rel_path, upload in validated:
            attachment_id = new_id("grillattachment")
            source_dir = source_root / attachment_id
            workspace_dir = worktree / workspace_root / attachment_id
            _check_target(source_root, source_dir)
            _check_target(worktree, workspace_dir)
            source_dir.mkdir(parents=True, exist_ok=False)
            created_dirs.append(source_dir)
            workspace_dir.mkdir(parents=True, exist_ok=False)
            created_dirs.append(workspace_dir)
            relative = PurePosixPath(rel_path)
            source = source_dir.joinpath(*relative.parts)
            materialized = workspace_dir.joinpath(*relative.parts)
            _check_target(source_dir, source)
            _check_target(workspace_dir, materialized)
            source.parent.mkdir(parents=True, exist_ok=True)
            materialized.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(upload.data)
            materialized.write_bytes(upload.data)
            saved.append(
                GrillAttachment(
                    id=attachment_id,
                    session_id=session.id,
                    relative_path=rel_path,
                    worktree_path=(
                        workspace_root / attachment_id / Path(*relative.parts)
                    ).as_posix(),
                    size=len(upload.data),
                    content_type=upload.content_type,
                    created_by=by,
                )
            )
        with db.transaction():
            for attachment in saved:
                store.insert_attachment(db, attachment)
    except Exception:
        for directory in reversed(created_dirs):
            shutil.rmtree(directory, ignore_errors=True)
        raise
    return saved


def list_attachments(db: Database, session_id: str) -> list[GrillAttachment]:
    return store.attachments(db, session_id)


def attachments_by_id(
    db: Database, session_id: str, attachment_ids: list[str]
) -> list[GrillAttachment]:
    found: list[GrillAttachment] = []
    for attachment_id in attachment_ids:
        attachment = store.get_attachment(db, attachment_id)
        if attachment is None or attachment.session_id != session_id:
            raise GrillAttachmentError(f"Attachment {attachment_id!r} is not in this session")
        found.append(attachment)
    return found


def validate_uploads(uploads: list[AttachmentInput]) -> list[tuple[str, AttachmentInput]]:
    """Validate a batch and return normalized relative paths with their uploads."""
    if not uploads:
        raise GrillAttachmentError("Attach at least one file")
    if len(uploads) > MAX_ATTACHMENT_FILES:
        raise GrillAttachmentError(f"Attach at most {MAX_ATTACHMENT_FILES} files at once")
    validated: list[tuple[str, AttachmentInput]] = []
    seen: set[str] = set()
    total = 0
    for upload in uploads:
        try:
            path = repo_files.clean_path(upload.relative_path)
        except repo_files.FileError as exc:
            raise GrillAttachmentError(str(exc)) from exc
        if ":" in path:  # a drive or an alternate data stream on Windows
            raise GrillAttachmentError(f"{path!r} must not contain a colon")
        if not path.lower().endswith(repo_files.DOCUMENT_EXTENSIONS):
            raise GrillAttachmentError(
                f"{path!r} has an unsupported file type; use a supported document format"
            )
        collision_path = path.casefold()
        if collision_path in seen:
            raise GrillAttachmentError(f"Duplicate attachment path {path!r}")
        if any(
            existing.startswith(f"{collision_path}/") or collision_path.startswith(f"{existing}/")
            for existing in seen
        ):
            raise GrillAttachmentError(f"Conflicting attachment path {path!r}")
        if len(upload.data) > MAX_ATTACHMENT_SIZE:
            raise GrillAttachmentTooLarge(f"{path!r} exceeds the 10 MiB per-file limit")
        total += len(upload.data)
        if total > MAX_REQUEST_SIZE:
            raise GrillAttachmentTooLarge("The attachment batch exceeds the 25 MiB total limit")
        seen.add(collision_path)
        validated.append((path, upload))
    return validated


def _check_target(base: Path, target: Path) -> None:
    if not target.resolve().is_relative_to(base.resolve()):
        raise GrillAttachmentError("Attachment path leaves its storage directory")
    cursor = target
    while cursor != base:
        if cursor.is_symlink():
            raise GrillAttachmentError("Attachment path contains a symbolic link")
        cursor = cursor.parent


def _exclude_from_git(worktree: Path, pattern: str) -> None:
    raw = git.git(worktree, "rev-parse", "--git-path", "info/exclude")
    exclude = Path(raw)
    if not exclude.is_absolute():
        exclude = worktree / exclude
    if exclude.is_symlink():
        raise GrillAttachmentError("Git's local exclude file must not be a symbolic link")
    existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    if pattern in existing.splitlines():
        return
    exclude.parent.mkdir(parents=True, exist_ok=True)
    with exclude.open("a", encoding="utf-8") as stream:
        if existing and not existing.endswith("\n"):
            stream.write("\n")
        stream.write(f"\n# Session-owned Intention Foundation Grill context\n{pattern}\n")
