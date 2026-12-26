"""Publish a Grill session's Intention documents: commit them and merge into the default branch."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from stedra.grill import index
from stedra.repos import git

DOCS = (".intention", ".stedra/memory")  # the foundation documents and the constitution


class PublishError(Exception):
    """The documents could not be published; nothing was merged."""


@dataclass(frozen=True)
class Published:
    branch: str  # the default branch that now holds the documents
    committed: list[str]  # document files committed on the session branch just now
    merged: bool  # False when the default branch already had everything


def publish(repo_root: Path, worktree: Path, session_branch: str, default_branch: str) -> Published:
    """Commit the worktree's ``.intention/`` and ``.stedra/memory/`` changes on the session
    branch, then merge that branch into the default branch checked out at ``repo_root``.
    Never pushes."""
    if git.current_branch(repo_root) != default_branch:
        raise PublishError(
            f"The project folder is on {git.current_branch(repo_root) or 'a detached HEAD'}; "
            f"check out {default_branch} first so the documents can be merged into it"
        )
    index.refresh_index(worktree)  # never publish a stale index
    changed = git.changed_paths(worktree, *DOCS)
    present = _present(worktree)  # git add/commit fail on a pathspec that matches nothing
    if changed and present:
        ident = {} if git.user_name(worktree) else _identity()
        git.run_git(worktree, "add", "-A", "--", *present)
        git.run_git(
            worktree,
            "commit",
            "--quiet",
            "-m",
            "Intention foundation: update documents",
            "--",
            *present,
            env=ident,
        )
    if git.is_ancestor(repo_root, session_branch, default_branch):
        return Published(default_branch, changed, merged=False)
    others = _other_changes(repo_root, session_branch, default_branch)
    if others:
        shown = ", ".join(others[:5]) + (f" and {len(others) - 5} more" if len(others) > 5 else "")
        raise PublishError(
            f"The session's branch also changes files that aren't Foundation documents: {shown}."
            f" Nothing was merged; review {session_branch} and merge it yourself if they belong"
        )
    try:
        git.merge(repo_root, session_branch)
    except git.GitError as exc:
        conflicts = git.conflicted_files(repo_root)
        git.merge_abort(repo_root)
        detail = f"conflicts in {', '.join(conflicts)}" if conflicts else str(exc).strip()
        raise PublishError(
            f"Could not merge into {default_branch}: {detail}. Nothing was changed on it"
        ) from exc
    return Published(default_branch, changed, merged=True)


def _other_changes(repo_root: Path, session_branch: str, default_branch: str) -> list[str]:
    """Files outside the document folders that merging the session's branch would change."""
    out = git.run_git(
        repo_root,
        "diff",
        "--name-only",
        "--no-renames",
        "-z",
        f"{default_branch}...{session_branch}",
        "--",
        ".",
        *(f":(exclude){folder}" for folder in DOCS),
    ).stdout
    return [path for path in out.split("\0") if path]


def _present(worktree: Path) -> list[str]:
    """The document folders git can act on: on disk, or still tracked."""
    return [d for d in DOCS if (worktree / d).exists() or git.is_tracked(worktree, d)]


def is_unpublished(worktree: Path, session_branch: str, default_branch: str) -> bool:
    """Documents written but not yet on the default branch: uncommitted changes under the
    document folders, or committed ones the default branch lacks."""
    if git.changed_paths(worktree, *DOCS):
        return True
    return not git.is_ancestor(worktree, session_branch, default_branch)


def _identity() -> dict[str, str]:
    name, email = "Stedra", "stedra@localhost"
    return {
        "GIT_AUTHOR_NAME": name,
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": name,
        "GIT_COMMITTER_EMAIL": email,
    }
