"""Read-only Jira Cloud backlog adapter."""

from __future__ import annotations

import base64
from typing import Any
from urllib.parse import quote

from stedra.access.models import RepoIntegration
from stedra.workitems.integrations import cli_auth
from stedra.workitems.integrations.config import IntegrationError, JiraConfig, parse_config
from stedra.workitems.integrations.http import MAX_ITEMS, check_item_count, request_json
from stedra.workitems.integrations.secrets import resolve_secret


def fetch(integration: RepoIntegration, repo_name: str, *, cli: bool) -> dict[str, Any]:
    config = _config(integration)
    token = resolve_secret(integration.secret_env, required=False)
    jql = _jql(config)
    cli_issues = cli_auth.search_jira(config.base_url, jql, limit=MAX_ITEMS) if cli else None
    if cli_issues is not None:
        check_item_count("jira", len(cli_issues))
        return _result(
            integration,
            repo_name,
            [_normalize_cli_issue(config, issue) for issue in cli_issues],
        )
    if token is None:
        if config.account_email is None:
            raise IntegrationError(
                "Jira requires a matching authenticated acli session or "
                "account_email and an API token"
            )
        token = resolve_secret(integration.secret_env, required=True)
    assert token is not None
    if config.account_email is None:
        raise IntegrationError("account_email is required when using a Jira API token")
    headers = _headers(config.account_email, token)
    url = f"{config.base_url}/rest/api/3/search/jql"
    items: list[dict[str, str]] = []
    token_page: str | None = None
    seen_tokens: set[str] = set()
    while True:
        body: dict[str, Any] = {
            "jql": jql,
            "fields": ["summary", "description", "issuetype"],
            "maxResults": 100,
        }
        if token_page:
            body["nextPageToken"] = token_page
        payload, _ = request_json("POST", url, kind="jira", headers=headers, json_body=body)
        issues = payload.get("issues") if isinstance(payload, dict) else None
        if not isinstance(issues, list):
            raise IntegrationError("jira returned an invalid issue collection")
        check_item_count("jira", len(items) + len(issues))
        items.extend(_normalize_issue(config, issue) for issue in issues)
        next_token = payload.get("nextPageToken")
        if not next_token or payload.get("isLast") is True:
            break
        if len(items) == MAX_ITEMS:
            check_item_count("jira", len(items) + 1)
        if not isinstance(next_token, str) or next_token in seen_tokens:
            raise IntegrationError("jira returned invalid pagination")
        seen_tokens.add(next_token)
        token_page = next_token
    return _result(integration, repo_name, items)


def test_connection(integration: RepoIntegration, *, cli: bool) -> None:
    config = _config(integration)
    jql = _jql(config)
    token = resolve_secret(integration.secret_env, required=False)
    cli_issues = cli_auth.search_jira(config.base_url, jql, limit=1) if cli else None
    if cli_issues is not None:
        check_item_count("jira", len(cli_issues))
        return
    if token is None:
        if config.account_email is None:
            raise IntegrationError(
                "Jira requires a matching authenticated acli session or "
                "account_email and an API token"
            )
        token = resolve_secret(integration.secret_env, required=True)
    assert token is not None
    if config.account_email is None:
        raise IntegrationError("account_email is required when using a Jira API token")
    payload, _ = request_json(
        "POST",
        f"{config.base_url}/rest/api/3/search/jql",
        kind="jira",
        headers=_headers(config.account_email, token),
        json_body={"jql": jql, "fields": ["key"], "maxResults": 1},
    )
    if not isinstance(payload, dict) or not isinstance(payload.get("issues"), list):
        raise IntegrationError("jira returned an invalid connection response")


def _config(integration: RepoIntegration) -> JiraConfig:
    config = parse_config("jira", integration.config)
    if not isinstance(config, JiraConfig):
        raise IntegrationError("Invalid jira configuration")
    return config


def _headers(email: str, token: str) -> dict[str, str]:
    credentials = base64.b64encode(f"{email}:{token}".encode()).decode("ascii")
    return {"Accept": "application/json", "Authorization": f"Basic {credentials}"}


def _jql_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _jql(config: JiraConfig) -> str:
    project = f'project = "{_jql_value(config.project_key)}"'
    filter_clause = f" AND ({config.jql_filter})" if config.jql_filter else ""
    return f"{project}{filter_clause} ORDER BY created DESC"


def _normalize_cli_issue(config: JiraConfig, issue: dict[str, Any]) -> dict[str, str]:
    fields = issue.get("fields")
    if not isinstance(fields, dict):
        fields = issue
    issue_type = fields.get("issuetype", fields.get("issueType"))
    if isinstance(issue_type, str):
        fields = {**fields, "issuetype": {"name": issue_type}}
    return _normalize_issue(
        config,
        {"key": issue.get("key"), "fields": fields},
    )


def _normalize_issue(config: JiraConfig, issue: Any) -> dict[str, str]:
    if not isinstance(issue, dict) or not isinstance(issue.get("fields"), dict):
        raise IntegrationError("jira returned an invalid issue")
    fields = issue["fields"]
    key = issue.get("key")
    title = fields.get("summary")
    if not isinstance(key, str) or not key or not isinstance(title, str) or not title.strip():
        raise IntegrationError("jira returned an invalid issue")
    issue_type = fields.get("issuetype")
    type_name = issue_type.get("name") if isinstance(issue_type, dict) else ""
    item_type = "bug" if isinstance(type_name, str) and type_name.casefold() in {
        name.casefold() for name in config.bug_issue_types
    } else "feature"
    item = {
        "source_key": key,
        "title": title.strip(),
        "type": item_type,
        "spec": _description(fields.get("description")),
        "source_url": f"{config.base_url}/browse/{quote(key, safe='')}",
        "engine": "auto",
    }
    return item


def _description(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return "\n".join(part for part in (_description(item) for item in value) if part)
    if isinstance(value, dict):
        text = value.get("text")
        if isinstance(text, str):
            return text
        return "\n".join(
            part
            for part in (_description(item) for item in value.values())
            if part
        )
    return ""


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
