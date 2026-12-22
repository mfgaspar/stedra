"""Git evidence for a work item's current branch, without changing its checkout."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from stedra.core.models import Feature, Repo
from stedra.repos import git
from stedra.workitems import assessment


def _models(path: Path, worktree: Path | None = None) -> tuple[Repo, Feature]:
    repo = Repo(id="repo", name="app", path=str(path), default_branch="main")
    feature = Feature(
        id="feature", repo_id=repo.id, number=1, slug="change", name="001-change",
        branch="001-change", worktree_path=str(worktree) if worktree else None,
    )
    return repo, feature


def _commit(path: Path, run_git: Callable[..., str], name: str, content: str) -> str:
    (path / name).write_text(content)
    run_git(path, "add", name)
    run_git(path, "commit", "-qm", f"change {name}")
    return run_git(path, "rev-parse", "HEAD")


def test_fast_forward_and_already_integrated(
    git_repo: Path, run_git: Callable[..., str]
) -> None:
    repo, feature = _models(git_repo)
    base = run_git(git_repo, "rev-parse", "main")
    run_git(git_repo, "switch", "-q", "-c", feature.branch)
    head = _commit(git_repo, run_git, "new.txt", "feature\n")
    result = assessment.assess_merge(repo, feature)
    assert (result["status"], result["trial"], result["target_sha"], result["feature_sha"]) == (
        "fast_forward", "not_needed", base, head,
    )
    assert result["uncommitted_changes"] is None

    run_git(git_repo, "update-ref", "refs/heads/main", head)
    assert assessment.assess_merge(repo, feature)["status"] == "already_integrated"


def test_diverged_clean_merge_cannot_fast_forward(
    git_repo: Path, run_git: Callable[..., str]
) -> None:
    repo, feature = _models(git_repo, git_repo)
    run_git(git_repo, "switch", "-q", "-c", feature.branch)
    feature_head = _commit(git_repo, run_git, "feature.txt", "feature\n")
    run_git(git_repo, "switch", "-q", "main")
    target_head = _commit(git_repo, run_git, "main.txt", "main\n")
    run_git(git_repo, "switch", "-q", feature.branch)
    before = run_git(git_repo, "status", "--porcelain")
    result = assessment.assess_merge(repo, feature)
    assert (result["status"], result["trial"], result["target_sha"], result["feature_sha"]) == (
        "diverged", "clean", target_head, feature_head,
    )
    assert result["conflicting_paths"] == []
    assert result["uncommitted_changes"] is False
    assert run_git(git_repo, "status", "--porcelain") == before
    assert run_git(git_repo, "rev-parse", "main") == target_head
    assert run_git(git_repo, "rev-parse", feature.branch) == feature_head


def test_conflict_paths_with_spaces_and_uncommitted_work(
    git_repo: Path, run_git: Callable[..., str]
) -> None:
    repo, feature = _models(git_repo, git_repo)
    _commit(git_repo, run_git, "file with spaces.txt", "base\n")
    run_git(git_repo, "switch", "-q", "-c", feature.branch)
    _commit(git_repo, run_git, "file with spaces.txt", "feature\n")
    run_git(git_repo, "switch", "-q", "main")
    _commit(git_repo, run_git, "file with spaces.txt", "main\n")
    run_git(git_repo, "switch", "-q", feature.branch)
    (git_repo / "extra file.txt").write_text("untracked\n")
    run_git(git_repo, "add", "extra file.txt")
    (git_repo / "untracked.txt").write_text("untracked\n")
    (git_repo / "README.md").write_text("working\n")
    result = assessment.assess_merge(repo, feature)
    assert result["status"] == "diverged"
    assert result["trial"] == "conflicts"
    assert result["conflicting_paths"] == ["file with spaces.txt"]
    assert result["uncommitted_changes"] is True
    assert (git_repo / "extra file.txt").exists()


def test_missing_target_ref_is_unknown(
    git_repo: Path, run_git: Callable[..., str]
) -> None:
    repo, feature = _models(git_repo)
    run_git(git_repo, "switch", "-q", "-c", feature.branch)
    head = _commit(git_repo, run_git, "feature.txt", "feature\n")
    run_git(git_repo, "branch", "-D", "main")
    result = assessment.assess_merge(repo, feature)
    assert result["status"] == "unknown"
    assert result["target_sha"] is None
    assert result["feature_sha"] == head
    assert "main" in (result["reason"] or "")


def test_missing_refs_and_empty_conflict_paths(
    git_repo: Path, run_git: Callable[..., str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, feature = _models(git_repo)
    assert assessment.assess_merge(repo, feature)["status"] == "unknown"
    assert assessment.assess_merge(repo, feature)["reason"]
    run_git(git_repo, "switch", "-q", "-c", feature.branch)
    _commit(git_repo, run_git, "feature.txt", "feature\n")
    run_git(git_repo, "switch", "-q", "main")
    _commit(git_repo, run_git, "main.txt", "main\n")
    original = assessment.git.run_git

    def fake_run(cwd: Path, *args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
        if args[0] == "merge-tree":
            return subprocess.CompletedProcess(args, 1, "tree-oid\0", "")
        return original(cwd, *args, **kwargs)

    monkeypatch.setattr(assessment.git, "run_git", fake_run)
    result = assessment.assess_merge(repo, feature)
    assert result["trial"] == "conflicts"
    assert result["conflicting_paths"] == []


def test_git_operational_error_is_not_a_conflict(
    git_repo: Path, run_git: Callable[..., str], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, feature = _models(git_repo)
    run_git(git_repo, "switch", "-q", "-c", feature.branch)
    _commit(git_repo, run_git, "feature.txt", "feature\n")
    run_git(git_repo, "switch", "-q", "main")
    _commit(git_repo, run_git, "main.txt", "main\n")
    original = assessment.git.run_git

    def fake_run(cwd: Path, *args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
        if args[0] == "merge-tree":
            return subprocess.CompletedProcess(args, 128, "", "merge-tree unavailable")
        return original(cwd, *args, **kwargs)

    monkeypatch.setattr(assessment.git, "run_git", fake_run)
    with pytest.raises(git.GitError, match="merge-tree unavailable"):
        assessment.assess_merge(repo, feature)
