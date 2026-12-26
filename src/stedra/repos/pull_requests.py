"""Publish feature branches as GitHub pull requests through the GitHub CLI."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from stedra.core.child_env import git_env
from stedra.repos import git


class PullRequestError(Exception):
    """A GitHub branch push or pull request operation failed."""


@dataclass(frozen=True)
class PullRequestResult:
    state: Literal["opened", "existing", "skipped"]
    url: str | None = None
    reason: str | None = None


def _is_github_remote(url: str) -> bool:
    """Recognize GitHub HTTPS, SSH URL, and SCP-style remotes."""
    if url.startswith("git@github.com:"):
        return True
    parsed = urlsplit(url)
    return parsed.scheme in {"http", "https", "ssh"} and parsed.hostname == "github.com"


def _run_gh(
    gh: str,
    repo: Path,
    *args: str,
    input_: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [gh, *args],
        cwd=repo,
        input=input_,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
        env=git_env(network=True),
    )


def _pull_request_url(output: str, operation: str) -> str:
    url = output.strip()
    if not url.startswith("https://github.com/") or "/pull/" not in url:
        raise PullRequestError(f"GitHub CLI {operation} returned no pull request URL")
    return url


def publish_github_pull_request(
    repo: Path, branch: str, base: str, title: str, body: str
) -> PullRequestResult:
    """Push ``branch`` and create a GitHub PR, or return an explicit skip reason."""
    origin = git.origin_url(repo)
    if origin is None:
        return PullRequestResult("skipped", reason="No origin remote is configured.")
    if not _is_github_remote(origin):
        return PullRequestResult("skipped", reason="The origin remote is not hosted on GitHub.")
    gh = shutil.which("gh")
    if gh is None:
        return PullRequestResult("skipped", reason="The GitHub CLI (`gh`) is not installed.")
    if _run_gh(gh, repo, "auth", "status").returncode != 0:
        return PullRequestResult("skipped", reason="The GitHub CLI (`gh`) is not authenticated.")

    try:
        git.run_git(repo, "push", "--set-upstream", "origin", branch)
    except (git.GitError, OSError, subprocess.TimeoutExpired) as exc:
        raise PullRequestError(f"Could not push feature branch {branch}: {exc}") from exc

    viewed = _run_gh(gh, repo, "pr", "view", branch, "--json", "url", "--jq", ".url")
    if viewed.returncode == 0:
        return PullRequestResult(
            "existing", url=_pull_request_url(viewed.stdout, "lookup")
        )
    if "no pull requests found for branch" not in viewed.stderr.lower():
        detail = viewed.stderr.strip() or f"exit code {viewed.returncode}"
        raise PullRequestError(f"Could not look up pull request for {branch}: {detail}")

    created = _run_gh(
        gh,
        repo,
        "pr",
        "create",
        "--base",
        base,
        "--head",
        branch,
        "--title",
        title,
        "--body-file",
        "-",
        input_=body,
    )
    if created.returncode != 0:
        detail = created.stderr.strip() or f"exit code {created.returncode}"
        raise PullRequestError(f"Could not create pull request for {branch}: {detail}")
    return PullRequestResult("opened", url=_pull_request_url(created.stdout, "creation"))
