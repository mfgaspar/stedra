"""Current-branch change evidence; no probability or production outcome is inferred."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, TypedDict

from compose.core.db import utcnow
from compose.core.models import Feature, Repo
from compose.repos import git


class MergeAssessment(TypedDict):
    status: Literal["fast_forward", "diverged", "already_integrated", "unknown"]
    target_branch: str
    target_sha: str | None
    feature_sha: str | None
    trial: Literal["clean", "conflicts", "not_needed", "unknown"]
    conflicting_paths: list[str]
    uncommitted_changes: bool | None
    reason: str | None


def _branch_sha(root: Path, branch: str) -> str | None:
    ref = f"refs/heads/{branch}"
    found = git.run_git(root, "show-ref", "--verify", "--quiet", ref, check=False)
    if found.returncode == 1:
        return None
    if found.returncode:
        raise git.GitError(["show-ref", "--verify", "--quiet", ref], found.returncode, found.stderr)
    return git.rev_parse(root, ref)


def _ancestor(root: Path, parent: str, child: str) -> bool:
    args = ("merge-base", "--is-ancestor", parent, child)
    result = git.run_git(root, *args, check=False)
    if result.returncode not in (0, 1):
        raise git.GitError(args, result.returncode, result.stderr)
    return result.returncode == 0


def _working_changes(feature: Feature | None) -> bool | None:
    if feature is None or not feature.worktree_path:
        return None
    path = Path(feature.worktree_path)
    if not git.is_work_tree(path) or git.current_branch(path) != feature.branch:
        return None
    return bool(git.run_git(path, "status", "--porcelain", "-z", "--untracked-files=all").stdout)


def assess_merge(repo: Repo, feature: Feature | None) -> MergeAssessment:
    """Assess committed snapshots against Stedra's fast-forward-only merge policy."""
    root = Path(repo.path)
    branch = repo.default_branch or git.default_branch(root)
    target = _branch_sha(root, branch)
    head = _branch_sha(root, feature.branch) if feature is not None else None
    result: MergeAssessment = {
        "status": "unknown",
        "target_branch": branch,
        "target_sha": target,
        "feature_sha": head,
        "trial": "unknown",
        "conflicting_paths": [],
        "uncommitted_changes": _working_changes(feature),
        "reason": None,
    }
    if target is None or head is None:
        missing = branch if target is None else feature.branch if feature is not None else "feature"
        result["reason"] = f"No committed {missing} branch to assess"
        return result
    if target == head or _ancestor(root, head, target):
        result["status"] = "already_integrated"
        result["trial"] = "not_needed"
        result["reason"] = "Already in default branch"
    elif _ancestor(root, target, head):
        result["status"] = "fast_forward"
        result["trial"] = "not_needed"
    else:
        args = (
            "merge-tree", "--write-tree", "-z", "--name-only", "--no-messages", target, head,
        )
        trial = git.run_git(root, *args, check=False)
        if trial.returncode not in (0, 1):
            raise git.GitError(args, trial.returncode, trial.stderr)
        parts = trial.stdout.split("\0")
        if not parts[0] or len(parts) < 2:
            raise git.GitError(args, trial.returncode, "unexpected merge-tree output")
        result["status"] = "diverged"
        result["trial"] = "conflicts" if trial.returncode == 1 else "clean"
        result["conflicting_paths"] = [path for path in parts[1:] if path]
        result["reason"] = "Default branch advanced; Stedra requires a fast-forward"
    return result


def assess_change(repo: Repo, feature: Feature | None) -> dict[str, Any]:
    """Current Git evidence and explicit gaps in deployment-impact evidence."""
    merge = assess_merge(repo, feature)
    return {
        "version": 1,
        "as_of": utcnow().isoformat(),
        "merge": merge,
        "blast_radius": {
            "status": "unknown",
            "reason": "No deployable mapping configured",
        },
        "production_disruption": {
            "status": "unknown",
            "reason": "No linked deployment and production telemetry",
        },
    }
