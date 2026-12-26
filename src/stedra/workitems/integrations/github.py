"""Read-only GitHub Issues backlog adapter."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from stedra.access.models import RepoIntegration
from stedra.workitems.integrations import cli_auth
from stedra.workitems.integrations.config import GitHubConfig, IntegrationError, parse_config
from stedra.workitems.integrations.http import (
    MAX_ITEMS,
    _next_link,
    check_item_count,
    request_json,
)
from stedra.workitems.integrations.secrets import resolve_secret


def fetch(integration: RepoIntegration, repo_name: str, *, cli: bool) -> dict[str, Any]:
    config = _config(integration)
    secret = resolve_secret(integration.secret_env, required=False)
    cli_issues = cli_auth.search_github(
        config.owner,
        config.repo,
        config.state,
        limit=MAX_ITEMS,
    ) if cli else None
    if cli_issues is not None:
        check_item_count("github", len(cli_issues))
        normalized_cli_items = [
            _normalize_issue(config, issue)
            for issue in cli_issues
            if "pull_request" not in issue
        ]
        return _result(integration, repo_name, normalized_cli_items)
    token = secret or resolve_secret(integration.secret_env, required=True)
    assert token is not None
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    url: str | None = _issues_url(config, per_page=100)
    seen: set[str] = set()
    items: list[dict[str, str]] = []
    raw_count = 0
    while url is not None:
        if url in seen:
            raise IntegrationError("github returned invalid pagination")
        seen.add(url)
        payload, response_headers = request_json(
            "GET", url, kind="github", headers=headers
        )
        if not isinstance(payload, list):
            raise IntegrationError("github returned an invalid issue collection")
        raw_count += len(payload)
        check_item_count("github", raw_count)
        for issue in payload:
            if not isinstance(issue, dict):
                raise IntegrationError("github returned an invalid issue")
            if "pull_request" not in issue:
                items.append(_normalize_issue(config, issue))
        url = _next_link(response_headers)
        if url is not None and raw_count == MAX_ITEMS:
            check_item_count("github", raw_count + 1)
    return _result(integration, repo_name, items)


def test_connection(integration: RepoIntegration, *, cli: bool) -> None:
    config = _config(integration)
    secret = resolve_secret(integration.secret_env, required=False)
    cli_issues = cli_auth.search_github(
        config.owner,
        config.repo,
        config.state,
        limit=1,
    ) if cli else None
    if cli_issues is not None:
        check_item_count("github", len(cli_issues))
        return
    token = secret or resolve_secret(integration.secret_env, required=True)
    assert token is not None
    payload, _ = request_json(
        "GET",
        _issues_url(config, per_page=1),
        kind="github",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    if not isinstance(payload, list):
        raise IntegrationError("github returned an invalid connection response")


def _config(integration: RepoIntegration) -> GitHubConfig:
    config = parse_config("github", integration.config)
    if not isinstance(config, GitHubConfig):
        raise IntegrationError("Invalid github configuration")
    return config


def _issues_url(config: GitHubConfig, *, per_page: int) -> str:
    return (
        f"https://api.github.com/repos/{quote(config.owner, safe='')}/"
        f"{quote(config.repo, safe='')}/issues?state={config.state}&per_page={per_page}"
    )


def _normalize_issue(config: GitHubConfig, issue: Any) -> dict[str, str]:
    if not isinstance(issue, dict):
        raise IntegrationError("github returned an invalid issue")
    number = issue.get("number")
    title = issue.get("title")
    if (
        not isinstance(number, int)
        or isinstance(number, bool)
        or number <= 0
        or not isinstance(title, str)
        or not title.strip()
    ):
        raise IntegrationError("github returned an invalid issue")
    raw_labels = issue.get("labels", [])
    if not isinstance(raw_labels, list):
        raise IntegrationError("github returned an invalid issue")
    labels = {
        label.get("name", "").casefold()
        for label in raw_labels
        if isinstance(label, dict) and isinstance(label.get("name"), str)
    }
    bug_labels = {label.casefold() for label in config.bug_labels}
    body = issue.get("body")
    return {
        "source_key": f"#{number}",
        "title": title.strip(),
        "type": "bug" if labels & bug_labels else "feature",
        "spec": body if isinstance(body, str) else "",
        "source_url": (
            f"https://github.com/{quote(config.owner, safe='')}/"
            f"{quote(config.repo, safe='')}/issues/{number}"
        ),
        "engine": "auto",
    }


def _result(
    integration: RepoIntegration, repo_name: str, items: list[dict[str, str]]
) -> dict[str, Any]:
    return {
        "provider": integration.kind,
        "name": integration.name,
        "connected": True,
        "board": f"{repo_name.upper()} · {integration.name}",
        "sample": False,
        "items": items,
    }
