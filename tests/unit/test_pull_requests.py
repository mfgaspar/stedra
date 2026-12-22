from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from stedra.repos import git, pull_requests


def _process(
    returncode: int = 0, stdout: str = "", stderr: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


def _publish(
    repo: Path,
) -> pull_requests.PullRequestResult:
    return pull_requests.publish_github_pull_request(
        repo, "feature/my-change", "main", "My change", "## Changes\nDetails."
    )


def test_skips_without_origin(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(pull_requests.git, "origin_url", lambda _: None)

    result = _publish(tmp_path)

    assert result.state == "skipped"
    assert result.reason and "origin" in result.reason


@pytest.mark.parametrize(
    "origin",
    ["https://gitlab.com/example/project.git", "git@gitlab.com:example/project.git"],
)
def test_skips_non_github_remote(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, origin: str
) -> None:
    monkeypatch.setattr(pull_requests.git, "origin_url", lambda _: origin)
    monkeypatch.setattr(pull_requests.shutil, "which", lambda _: "/usr/bin/gh")

    result = _publish(tmp_path)

    assert result.state == "skipped"
    assert result.reason and "GitHub" in result.reason


def test_skips_when_gh_is_unavailable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        pull_requests.git, "origin_url", lambda _: "https://github.com/example/project.git"
    )
    monkeypatch.setattr(pull_requests.shutil, "which", lambda _: None)

    result = _publish(tmp_path)

    assert result.state == "skipped"
    assert result.reason and "gh" in result.reason


def test_skips_when_gh_is_not_authenticated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        pull_requests.git, "origin_url", lambda _: "git@github.com:example/project.git"
    )
    monkeypatch.setattr(pull_requests.shutil, "which", lambda _: "/usr/bin/gh")
    monkeypatch.setattr(
        pull_requests.subprocess,
        "run",
        lambda *args, **kwargs: _process(returncode=1, stderr="not logged in"),
    )

    result = _publish(tmp_path)

    assert result.state == "skipped"
    assert result.reason and "authenticated" in result.reason


def test_pushes_and_opens_pull_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        pull_requests.git, "origin_url", lambda _: "https://github.com/example/project.git"
    )
    monkeypatch.setattr(pull_requests.shutil, "which", lambda _: "/usr/bin/gh")
    git_calls: list[tuple[str, ...]] = []

    def run_git(_: Path, *args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
        git_calls.append(args)
        return _process()

    monkeypatch.setattr(pull_requests.git, "run_git", run_git)
    gh_calls: list[tuple[list[str], dict[str, object]]] = []

    def run_gh(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        gh_calls.append((args, kwargs))
        if args[1:3] == ["pr", "view"]:
            return _process(returncode=1, stderr="no pull requests found for branch")
        if args[1:3] == ["pr", "create"]:
            return _process(stdout="https://github.com/example/project/pull/42\n")
        return _process()

    monkeypatch.setattr(pull_requests.subprocess, "run", run_gh)

    result = _publish(tmp_path)

    assert result.state == "opened"
    assert result.url == "https://github.com/example/project/pull/42"
    assert git_calls == [("push", "--set-upstream", "origin", "feature/my-change")]
    assert [call[0][1:3] for call in gh_calls] == [
        ["auth", "status"],
        ["pr", "view"],
        ["pr", "create"],
    ]
    create_args, create_kwargs = gh_calls[-1]
    assert create_args[1:] == [
        "pr",
        "create",
        "--base",
        "main",
        "--head",
        "feature/my-change",
        "--title",
        "My change",
        "--body-file",
        "-",
    ]
    assert create_kwargs["input"] == "## Changes\nDetails."


def test_returns_existing_pull_request_without_creating_another(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        pull_requests.git, "origin_url", lambda _: "git@github.com:example/project.git"
    )
    monkeypatch.setattr(pull_requests.shutil, "which", lambda _: "/usr/bin/gh")
    git_calls: list[tuple[str, ...]] = []

    def run_git(_: Path, *args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
        git_calls.append(args)
        return _process()

    monkeypatch.setattr(pull_requests.git, "run_git", run_git)
    gh_calls: list[list[str]] = []

    def run_gh(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        gh_calls.append(args)
        if args[1:3] == ["pr", "view"]:
            return _process(stdout="https://github.com/example/project/pull/9\n")
        return _process()

    monkeypatch.setattr(pull_requests.subprocess, "run", run_gh)

    result = _publish(tmp_path)

    assert result.state == "existing"
    assert result.url == "https://github.com/example/project/pull/9"
    assert git_calls == [("push", "--set-upstream", "origin", "feature/my-change")]
    assert [call[1:3] for call in gh_calls] == [["auth", "status"], ["pr", "view"]]


def test_push_failure_is_reported(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        pull_requests.git, "origin_url", lambda _: "https://github.com/example/project.git"
    )
    monkeypatch.setattr(pull_requests.shutil, "which", lambda _: "/usr/bin/gh")
    monkeypatch.setattr(pull_requests.subprocess, "run", lambda *args, **kwargs: _process())

    def fail_push(_: Path, *args: str, **kwargs: object) -> subprocess.CompletedProcess[str]:
        raise git.GitError(args, 1, "permission denied")

    monkeypatch.setattr(pull_requests.git, "run_git", fail_push)

    with pytest.raises(pull_requests.PullRequestError, match="push"):
        _publish(tmp_path)


def test_create_failure_is_reported(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        pull_requests.git, "origin_url", lambda _: "https://github.com/example/project.git"
    )
    monkeypatch.setattr(pull_requests.shutil, "which", lambda _: "/usr/bin/gh")
    monkeypatch.setattr(
        pull_requests.git, "run_git", lambda *args, **kwargs: _process()
    )
    gh_calls: list[list[str]] = []

    def run_gh(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        gh_calls.append(args)
        if args[1:3] == ["auth", "status"]:
            return _process()
        if args[1:3] == ["pr", "view"]:
            return _process(returncode=1, stderr="no pull requests found for branch")
        return _process(returncode=1, stderr="API unavailable")

    monkeypatch.setattr(pull_requests.subprocess, "run", run_gh)

    with pytest.raises(pull_requests.PullRequestError, match="API unavailable"):
        _publish(tmp_path)
