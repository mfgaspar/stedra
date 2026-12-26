from __future__ import annotations

from pathlib import Path

import pytest

from stedra.core.db import Database
from stedra.core.home import Home
from stedra.core.models import Repo
from stedra.grill import store
from stedra.grill.attachments import (
    MAX_ATTACHMENT_FILES,
    MAX_ATTACHMENT_SIZE,
    MAX_REQUEST_SIZE,
    AttachmentInput,
    GrillAttachmentError,
    attach_files,
    list_attachments,
    validate_uploads,
)
from stedra.grill.models import GrillSession
from stedra.repos import git, registry


def _session(db: Database, home: Home, git_repo: Path) -> tuple[Repo, GrillSession]:
    repo = registry.add_repo(db, home, str(git_repo))
    session_id = "grill_attachment_test"
    branch = f"intention-foundation/{session_id}"
    worktree = home.worktrees / repo.name / "grill" / session_id
    git.create_branch(git_repo, branch, "main")
    git.worktree_add(git_repo, worktree, branch)
    session = store.create_session(
        db,
        repo,
        session_id=session_id,
        by="Root",
        intention="Build a project",
        preset="minimum",
        engine="copilot",
        model="test",
        branch=branch,
        worktree_path=str(worktree),
    )
    return repo, session


def test_attachments_preserve_folder_paths_outside_the_branch(
    db: Database, home: Home, git_repo: Path
) -> None:
    _, session = _session(db, home, git_repo)

    saved = attach_files(
        db,
        home,
        session,
        [
            AttachmentInput(
                "research/interviews/notes.md",
                b"# Interview notes\n",
                "text/markdown",
            )
        ],
        by="Root",
    )

    attachment = saved[0]
    source = (
        home.root / "grill" / session.id / "attachments" / attachment.id / attachment.relative_path
    )
    materialized = Path(session.worktree_path) / attachment.worktree_path
    assert source.read_bytes() == b"# Interview notes\n"
    assert materialized.read_bytes() == b"# Interview notes\n"
    assert attachment.relative_path == "research/interviews/notes.md"
    assert git.is_ignored(Path(session.worktree_path), attachment.worktree_path)
    assert list_attachments(db, session.id) == saved


@pytest.mark.parametrize(
    "paths",
    [
        [("../outside.md", "x")],
        [("/absolute.md", "x")],
        [("folder/../notes.md", "x")],
        [("same.md", "one"), ("same.md", "two")],
        [("notes.md", "one"), ("notes.md/child.txt", "two")],
        [("unsupported.exe", "x")],
    ],
)
def test_attachments_reject_unsafe_or_conflicting_paths(
    db: Database, home: Home, git_repo: Path, paths: list[tuple[str, str]]
) -> None:
    _, session = _session(db, home, git_repo)

    with pytest.raises(GrillAttachmentError):
        attach_files(
            db,
            home,
            session,
            [AttachmentInput(path, data.encode(), None) for path, data in paths],
            by="Root",
        )


def test_attachments_enforce_count_individual_and_total_limits(
    db: Database, home: Home, git_repo: Path
) -> None:
    _, session = _session(db, home, git_repo)
    too_many = [
        AttachmentInput(f"{index}.txt", b"x", None) for index in range(MAX_ATTACHMENT_FILES + 1)
    ]
    too_large = [AttachmentInput("large.txt", b"x" * (MAX_ATTACHMENT_SIZE + 1), None)]
    aggregate = [
        AttachmentInput(f"{index}.txt", b"x" * MAX_ATTACHMENT_SIZE, None) for index in range(3)
    ]

    for uploads in (too_many, too_large, aggregate):
        with pytest.raises(GrillAttachmentError):
            attach_files(db, home, session, uploads, by="Root")

    assert MAX_REQUEST_SIZE < 3 * MAX_ATTACHMENT_SIZE
    assert list_attachments(db, session.id) == []


@pytest.mark.parametrize("path", ["C:notes.md", "docs/notes.md:hidden.md"])
def test_uploads_reject_windows_drives_and_streams(path: str) -> None:
    with pytest.raises(GrillAttachmentError, match="colon"):
        validate_uploads([AttachmentInput(path, b"x")])


def test_validate_uploads_returns_normalized_relative_paths() -> None:
    uploads = [AttachmentInput("design/notes.md", b"notes", "text/markdown")]

    assert validate_uploads(uploads) == [("design/notes.md", uploads[0])]
