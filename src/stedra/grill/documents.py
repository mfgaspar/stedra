"""Live reads of Foundation documents in a Grill worktree or default branch."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from stedra.core.home import Home
from stedra.core.models import Repo
from stedra.grill.models import GrillSession
from stedra.repos import files as repo_files
from stedra.repos import git


class GrillDocumentError(ValueError):
    """Foundation documents could not be read safely."""


def migrate_foundation_documents(root: Path) -> None:
    legacy = root / ".fidelity"
    canonical = root / ".intention"
    if legacy.is_symlink() or canonical.is_symlink():
        raise GrillDocumentError("Foundation document directories must not be symbolic links")
    if canonical.exists() and not canonical.is_dir():
        raise GrillDocumentError("The .intention path must be a directory")
    if not legacy.exists():
        return
    if not legacy.is_dir():
        raise GrillDocumentError("The .fidelity path must be a directory")
    if canonical.exists():
        raise GrillDocumentError(
            "Both .fidelity and .intention exist; resolve the document conflict before continuing"
        )
    for item in legacy.rglob("*"):
        if item.is_symlink():
            raise GrillDocumentError("Foundation documents in .fidelity must not be symbolic links")
        if not item.is_dir() and not item.is_file():
            raise GrillDocumentError(f"Cannot migrate non-file Foundation entry {item}")
    legacy.rename(canonical)


def _line_changes(checkout: Path, repo: Repo) -> dict[str, dict[str, Any]]:
    """Per document: lines added and removed against the default branch, and whether the
    document is new there. Documents identical to it are absent."""
    try:
        base = repo.default_branch or git.default_branch(Path(repo.path))
        known = set(
            git.run_git(
                checkout, "ls-tree", "-r", "--name-only", base, "--", ".intention"
            ).stdout.splitlines()
        )
        changes: dict[str, dict[str, Any]] = {}
        numstat = git.run_git(checkout, "diff", "--numstat", base, "--", ".intention").stdout
        for line in numstat.splitlines():
            added, removed, path = line.split("\t", 2)
            if added == "-":  # binary
                continue
            changes[path] = {"added": int(added), "removed": int(removed), "new": path not in known}
        untracked = git.run_git(
            checkout, "ls-files", "--others", "--exclude-standard", "--", ".intention"
        ).stdout.splitlines()
        for path in untracked:
            try:
                text = (checkout / path).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            changes[path] = {"added": len(text.splitlines()), "removed": 0, "new": True}
        return changes
    except (git.GitError, ValueError, OSError):
        return {}


def list_documents(home: Home, repo: Repo, session: GrillSession | None = None) -> dict[str, Any]:
    checkout = session_worktree(home, repo, session) if session is not None else None
    changes: dict[str, dict[str, Any]] = {}
    if checkout is None:
        source = "default_branch"
        entries = _default_documents(repo)
    else:
        source = "worktree"
        changes = _line_changes(checkout, repo)
        entries = []
        for path in repo_files.document_paths(checkout):
            if not path.startswith(".intention/"):
                continue
            target = checkout / path
            try:
                stat = target.stat()
            except FileNotFoundError:
                continue  # the agent removed it between listing and stat
            entries.append(
                {
                    "path": path,
                    "size": stat.st_size,
                    "modified": stat.st_mtime_ns,
                }
            )
    entries.sort(key=lambda item: str(item["path"]))
    version_material = "\n".join(
        f"{item['path']}\t{item['size']}\t{item['modified']}" for item in entries
    )
    return {
        "source": source,
        "version": hashlib.sha256(version_material.encode()).hexdigest()[:16],
        "documents": [
            {
                "path": item["path"],
                "size": item["size"],
                "modified": item["modified"],
                **({"change": changes[str(item["path"])]} if str(item["path"]) in changes else {}),
            }
            for item in entries
        ],
    }


def read_document(
    home: Home,
    repo: Repo,
    path: str,
    session: GrillSession | None = None,
) -> repo_files.FileContent | None:
    rel = repo_files.clean_path(path)
    if not rel.startswith(".intention/"):
        raise repo_files.FileError(f"{path!r} is not an Intention Foundation document")
    checkout = session_worktree(home, repo, session) if session is not None else None
    if checkout is not None:
        _reject_symlinks(checkout, rel)
        return repo_files.read_checkout(checkout, rel)
    return repo_files.read_commit(
        Path(repo.path),
        repo.default_branch or git.default_branch(Path(repo.path)),
        rel,
        source="default_branch",
    )


def session_worktree(home: Home, repo: Repo, session: GrillSession | None) -> Path | None:
    if session is None:
        return None
    candidate = Path(session.worktree_path)
    if candidate.is_symlink():
        raise GrillDocumentError("The Grill worktree must not be a symbolic link")
    worktree = candidate.resolve()
    managed = (home.worktrees / repo.name / "grill").resolve()
    if not worktree.is_relative_to(managed):
        raise GrillDocumentError("The Grill worktree is outside its managed directory")
    if not worktree.is_dir():
        raise GrillDocumentError("The Grill worktree is missing")
    matches = [
        item
        for item in git.worktree_list(Path(repo.path))
        if item.path == worktree and item.branch == session.branch
    ]
    if not matches:
        raise GrillDocumentError("The Grill worktree is no longer registered with Git")
    return worktree


def migrate_session_documents(home: Home, repo: Repo, session: GrillSession) -> None:
    worktree = session_worktree(home, repo, session)
    if worktree is not None:
        migrate_foundation_documents(worktree)


def _default_documents(repo: Repo) -> list[dict[str, Any]]:
    root = Path(repo.path)
    ref = repo.default_branch or git.default_branch(root)
    result = git.run_git(root, "ls-tree", "-r", "-z", "--long", ref, "--", ".intention")
    if result.returncode:
        raise GrillDocumentError(f"Could not list Foundation documents on {ref!r}")
    entries: list[dict[str, Any]] = []
    for row in filter(None, result.stdout.split("\0")):
        metadata, path = row.split("\t", 1)
        mode, kind, _, size = metadata.split()
        if (
            kind == "blob"
            and mode in {"100644", "100755"}
            and path.startswith(".intention/")
            and repo_files.is_document(path)
        ):
            entries.append({"path": path, "size": int(size), "modified": None})
    return entries


def _reject_symlinks(root: Path, relative: str) -> None:
    current = root
    for part in Path(relative).parts:
        current = current / part
        if current.is_symlink():
            raise repo_files.FileError(f"{relative!r} traverses a symbolic link")
