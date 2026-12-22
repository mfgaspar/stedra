"""The files a work item changed, and their content, for the app to list and show.

The item's change is its feature branch against where the branch started: read from the
item's worktree while it has one (uncommitted edits and new files included), else from the
branch's last commit. An item that never ran has none.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from stedra.core import store
from stedra.core.db import Database
from stedra.core.models import Feature, Repo
from stedra.repos import files, git
from stedra.tracking.diff import ChangeSummary, diff_checkout, diff_trees
from stedra.workitems.models import WorkItem


class NoChanges(LookupError):
    """The item has no branch to compare yet."""


def _feature(db: Database, item: WorkItem) -> Feature | None:
    return store.get(db, Feature, item.feature_id) if item.feature_id else None


def _worktree(feature: Feature) -> Path | None:
    path = Path(feature.worktree_path) if feature.worktree_path else None
    return path if path is not None and git.is_work_tree(path) else None


def _base(repo: Repo, branch: str) -> str | None:
    """Where the item's branch started: the oldest entry of its reflog (the branch's
    creation, still right once the branch is merged into the default branch), else, with
    no reflog (a clone, an expired log), its merge base with the default branch."""
    root = Path(repo.path)
    log = git.run_git(root, "reflog", "show", "--format=%H", f"refs/heads/{branch}", check=False)
    shas = log.stdout.split() if log.returncode == 0 else []
    if shas and git.is_ancestor(root, shas[-1], branch):
        return shas[-1]
    default = repo.default_branch or git.default_branch(root)
    proc = git.run_git(root, "merge-base", default, branch, check=False)
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None


def _where(db: Database, repo: Repo, item: WorkItem) -> tuple[Feature, str, Path | None] | None:
    feature = _feature(db, item)
    if feature is None or not git.branch_exists(Path(repo.path), feature.branch):
        return None
    base = _base(repo, feature.branch)
    if base is None:
        return None
    return feature, base, _worktree(feature)


def changed_files(db: Database, repo: Repo, item: WorkItem) -> dict[str, Any]:
    """``{branch, base, source, files, totals}``; ``source`` is ``worktree`` or ``branch``,
    null with no files before the item's first run."""
    where = _where(db, repo, item)
    if where is None:
        empty = ChangeSummary(0, 0, 0)
        return {
            "branch": None, "base": None, "source": None, "files": [],
            "totals": {"files": empty.files, "added": empty.added, "removed": empty.removed},
        }  # fmt: skip
    feature, base, worktree = where
    if worktree is not None:
        changes = diff_checkout(worktree, base)
        source = "worktree"
    else:
        root = Path(repo.path)
        changes = diff_trees(root, base, git.rev_parse(root, feature.branch))
        source = "branch"
    totals = ChangeSummary.of(changes)
    return {
        "branch": feature.branch,
        "base": base,
        "source": source,
        "files": [
            {
                "path": c.path,
                "old_path": c.old_path,
                "status": c.status.value,
                "added": c.added,
                "removed": c.removed,
            }
            for c in changes
        ],
        "totals": {"files": totals.files, "added": totals.added, "removed": totals.removed},
    }


def file_content(db: Database, repo: Repo, item: WorkItem, path: str) -> dict[str, Any]:
    """One changed file as it is now (its worktree, else its branch); a deleted one as it
    was at the base. LookupError when the item has no such file."""
    where = _where(db, repo, item)
    if where is None:
        raise NoChanges(f"{item.id} has no changes yet")
    feature, base, worktree = where
    root = Path(repo.path)
    found = (
        files.read_checkout(worktree, path)
        if worktree is not None
        else files.read_commit(root, feature.branch, path, source="branch")
    )
    if found is None:
        found = files.read_commit(root, base, path, source="base")
    if found is None:
        raise LookupError(f"No file {path!r} in {item.id}")
    return found.json()
