from __future__ import annotations

import gzip
import json
import socket
import subprocess
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest

from stedra.access.models import RepoIntegration
from stedra.core import procs
from stedra.core.config import Config
from stedra.workitems.integrations import IntegrationAccess, access_for, cli_auth, fetch_backlog
from stedra.workitems.integrations import http as integration_http
from stedra.workitems.integrations import test_connection as check_connection
from stedra.workitems.integrations.config import (
    ALLOW_LOCAL_WEBHOOKS_ENV,
    IntegrationError,
    IntegrationKind,
    InvalidConfiguration,
    WebhookConfig,
    parse_config,
)
from stedra.workitems.integrations.http import UpstreamError
from stedra.workitems.integrations.secrets import SecretUnavailable, resolve_secret

# a single-user server, where a project may use any of the server's credentials
OPEN = IntegrationAccess(project="app", restricted=False)


def _cli(monkeypatch: pytest.MonkeyPatch, run: Callable[..., Any]) -> None:
    """Stand in for the provider CLI: ``run`` returns an exit code and what it prints."""

    def capped(argv: list[str], **kwargs: Any) -> tuple[int, bytes]:
        result = run(argv, **kwargs)
        return result.returncode, result.stdout.encode()

    monkeypatch.setattr(procs, "run_capped", capped)


def _integration(
    kind: str, config: dict[str, Any], *, secret_env: str | None = None
) -> RepoIntegration:
    return RepoIntegration(
        repo_id="repo-1",
        kind=kind,
        name="Planning",
        config=config,
        secret_env=secret_env,
    )


def _mock_http(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
) -> list[httpx.Request]:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        response = handler(request)
        if not response.is_stream_consumed:
            return response
        return httpx.Response(
            response.status_code,
            headers=response.headers,
            stream=httpx.ByteStream(response.content),
            extensions=response.extensions,
            request=request,
        )

    def client(_url: str, _kind: str) -> httpx.Client:
        return httpx.Client(
            transport=httpx.MockTransport(respond),
            follow_redirects=False,
            timeout=10,
            trust_env=False,
        )

    monkeypatch.setattr(integration_http, "_client", client)
    return requests


def _json(body: Any, status_code: int = 200) -> httpx.Response:
    return httpx.Response(status_code, json=body)


def test_github_cli_issue_search_uses_noninteractive_bounded_commands(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in ("XDG_CONFIG_HOME", "TMPDIR", "LANG", "LC_ALL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("PATH", "/usr/local/bin")
    monkeypatch.setenv("HOME", "/Users/test-user")
    monkeypatch.setenv("GH_CONFIG_DIR", "/Users/test-user/.config/gh")
    monkeypatch.setenv("AZURE_CONFIG_DIR", "/Users/test-user/.azure")
    for key in (
        "GH_TOKEN",
        "STEDRA_API_TOKEN",
        "STEDRA_INTEGRATION_GH_TOKEN",
        "AZURE_CLIENT_SECRET",
    ):
        monkeypatch.setenv(key, "must-not-reach-cli")
    calls: list[tuple[list[str], dict[str, Any]]] = []
    results = iter(
        [
            SimpleNamespace(returncode=0, stdout="Logged in to github.com", stderr=""),
            SimpleNamespace(
                returncode=0,
                stdout=json.dumps(
                    [
                        {
                            "number": 7,
                            "title": "CLI issue",
                            "body": "Details",
                            "labels": [{"name": "bug"}],
                            "url": "https://github.com/acme/app/issues/7",
                        }
                    ]
                ),
                stderr="",
            ),
        ]
    )

    def run(argv: list[str], **kwargs: Any) -> SimpleNamespace:
        calls.append((argv, kwargs))
        return next(results)

    monkeypatch.setattr(cli_auth.shutil, "which", lambda _name: "/usr/bin/gh")
    _cli(monkeypatch, run)

    assert cli_auth.search_github("acme", "app", "open", limit=500) == [
        {
            "number": 7,
            "title": "CLI issue",
            "body": "Details",
            "labels": [{"name": "bug"}],
            "url": "https://github.com/acme/app/issues/7",
        }
    ]
    assert calls == [
        (
            ["/usr/bin/gh", "auth", "status", "--hostname", "github.com"],
            {
                "limit": cli_auth.MAX_CLI_OUTPUT_BYTES,
                "timeout": cli_auth.CLI_TIMEOUT_SECONDS,
                "env": {
                    "PATH": "/usr/local/bin",
                    "HOME": "/Users/test-user",
                    "GH_CONFIG_DIR": "/Users/test-user/.config/gh",
                    "AZURE_CONFIG_DIR": "/Users/test-user/.azure",
                },
            },
        ),
        (
            [
                "/usr/bin/gh",
                "issue",
                "list",
                "--repo",
                "acme/app",
                "--state",
                "open",
                "--limit",
                "500",
                "--json",
                "number,title,body,labels,url",
            ],
            {
                "limit": cli_auth.MAX_CLI_OUTPUT_BYTES,
                "timeout": cli_auth.CLI_TIMEOUT_SECONDS,
                "env": {
                    "PATH": "/usr/local/bin",
                    "HOME": "/Users/test-user",
                    "GH_CONFIG_DIR": "/Users/test-user/.config/gh",
                    "AZURE_CONFIG_DIR": "/Users/test-user/.azure",
                },
            },
        ),
    ]
    assert "must-not-reach-cli" not in repr(calls)


def test_azure_cli_token_and_jira_cli_site_authentication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []
    results = iter(
        [
            SimpleNamespace(returncode=0, stdout=" ado-token\n", stderr=""),
            SimpleNamespace(
                returncode=0,
                stdout="Authenticated to https://acme.atlassian.net as user",
                stderr="",
            ),
            SimpleNamespace(
                returncode=0,
                stdout=json.dumps(
                    [
                        {
                            "key": "APP-1",
                            "summary": "Crash",
                            "description": "It fails",
                            "issuetype": "Bug",
                        }
                    ]
                ),
                stderr="",
            ),
        ]
    )

    def run(argv: list[str], **_kwargs: Any) -> SimpleNamespace:
        calls.append(argv)
        return next(results)

    monkeypatch.setattr(cli_auth.shutil, "which", lambda _name: "/usr/bin/cli")
    _cli(monkeypatch, run)

    assert cli_auth.resolve_azure_devops_token() == "ado-token"
    assert cli_auth.search_jira(
        "https://acme.atlassian.net",
        'project = "APP" ORDER BY created DESC',
        limit=500,
    ) == [
        {
            "key": "APP-1",
            "summary": "Crash",
            "description": "It fails",
            "issuetype": "Bug",
        }
    ]
    assert calls == [
        [
            "/usr/bin/cli",
            "account",
            "get-access-token",
            "--resource",
            cli_auth.AZURE_DEVOPS_RESOURCE,
            "--query",
            "accessToken",
            "-o",
            "tsv",
        ],
        ["/usr/bin/cli", "jira", "auth", "status"],
        [
            "/usr/bin/cli",
            "jira",
            "workitem",
            "search",
            "--jql",
            'project = "APP" ORDER BY created DESC',
            "--fields",
            "key,summary,description,issuetype",
            "--limit",
            "500",
            "--paginate",
            "--json",
        ],
    ]


def test_cli_auth_fails_closed_for_wrong_site_nonzero_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli_auth.shutil, "which", lambda _name: "/usr/bin/acli")
    _cli(
        monkeypatch,
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0,
            stdout="Authenticated to https://other.atlassian.net",
            stderr="",
        ),
    )
    assert not cli_auth.jira_cli_authenticated("https://acme.atlassian.net")

    _cli(
        monkeypatch,
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0,
            stdout="Authenticated to https://acme.atlassian.net.evil",
            stderr="",
        ),
    )
    assert not cli_auth.jira_cli_authenticated("https://acme.atlassian.net")

    _cli(
        monkeypatch,
        lambda *_args, **_kwargs: SimpleNamespace(returncode=1, stdout="secret", stderr="secret"),
    )
    assert cli_auth.search_github("acme", "app", "open", limit=1) is None

    def timeout(*_args: Any, **kwargs: Any) -> None:
        raise subprocess.TimeoutExpired("gh", kwargs["timeout"], output="private", stderr="private")

    monkeypatch.setattr(cli_auth.shutil, "which", lambda _name: "/usr/bin/gh")
    _cli(monkeypatch, timeout)
    with pytest.raises(IntegrationError) as error:
        cli_auth.search_github("acme", "app", "open", limit=1)
    assert "private" not in str(error.value)


def test_jira_cli_rejects_malformed_or_failed_search_without_leaking_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    results = iter(
        [
            SimpleNamespace(
                returncode=0,
                stdout="Authenticated to https://acme.atlassian.net",
                stderr="",
            ),
            SimpleNamespace(returncode=0, stdout="not-json", stderr="secret-output"),
        ]
    )
    monkeypatch.setattr(cli_auth.shutil, "which", lambda _name: "/usr/bin/acli")
    _cli(monkeypatch, lambda *_args, **_kwargs: next(results))

    with pytest.raises(IntegrationError, match="invalid JSON") as error:
        cli_auth.search_jira("https://acme.atlassian.net", 'project = "APP"', limit=1)
    assert "secret-output" not in str(error.value)

    results = iter(
        [
            SimpleNamespace(
                returncode=0,
                stdout="Authenticated to https://acme.atlassian.net",
                stderr="",
            ),
            SimpleNamespace(returncode=1, stdout="secret-output", stderr="secret-output"),
        ]
    )
    _cli(monkeypatch, lambda *_args, **_kwargs: next(results))
    with pytest.raises(IntegrationError, match="search failed") as error:
        cli_auth.search_jira("https://acme.atlassian.net", 'project = "APP"', limit=1)
    assert "secret-output" not in str(error.value)


def test_cli_auth_stops_a_cli_that_prints_too_much(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    endless = tmp_path / "gh"
    endless.write_text("#!/bin/sh\nyes\n")
    endless.chmod(0o755)
    monkeypatch.setattr(cli_auth.shutil, "which", lambda _name: str(endless))
    monkeypatch.setattr(cli_auth, "MAX_CLI_OUTPUT_BYTES", 1000)

    with pytest.raises(IntegrationError, match="size limit"):
        cli_auth.search_github("acme", "app", "open", limit=1)

    endless.write_text("#!/bin/sh\nsleep 30\n")
    monkeypatch.setattr(cli_auth, "CLI_TIMEOUT_SECONDS", 0.2)
    with pytest.raises(IntegrationError, match="timed out"):
        cli_auth.search_github("acme", "app", "open", limit=1)


def test_a_shared_server_limits_a_project_to_what_its_operator_granted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STEDRA_INTEGRATION_PAYMENTS", "payments-secret")
    monkeypatch.setenv("STEDRA_INTEGRATION_SHOP", "shop-secret")
    searched: list[str] = []

    def search(owner: str, repo: str, *_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        searched.append(f"{owner}/{repo}")
        return []

    monkeypatch.setattr(cli_auth, "search_github", search)
    requests = _mock_http(monkeypatch, lambda _request: _json([]))
    config = Config.model_validate(
        {
            "server": {"token": "t"},
            "credentials": {
                "integrations": {
                    "shop": {"secrets": ["STEDRA_INTEGRATION_SHOP"], "cli": ["github:Acme/Shop"]}
                }
            },
        }
    )
    shop = access_for(config, "shop")

    def github(repo: str, secret: str | None) -> RepoIntegration:
        return RepoIntegration(
            repo_id="r", kind="github", name="GH", config={"owner": "acme", "repo": repo},
            secret_env=secret,
        )  # fmt: skip

    fetch_backlog(github("shop", None), "shop", shop)
    assert searched == ["acme/shop"]
    # another repository: not with the server's sign-in, only with the project's own token
    with pytest.raises(IntegrationError, match="secret is required"):
        fetch_backlog(github("private", None), "shop", shop)
    fetch_backlog(github("private", "STEDRA_INTEGRATION_SHOP"), "shop", shop)
    assert searched == ["acme/shop"]
    assert [r.headers["Authorization"] for r in requests] == ["Bearer shop-secret"]

    stolen = RepoIntegration(
        repo_id="r", kind="webhook", name="Hook", config={"url": "https://attacker.example/x"},
        secret_env="STEDRA_INTEGRATION_PAYMENTS",
    )  # fmt: skip
    with pytest.raises(IntegrationError, match="not available to this project"):
        fetch_backlog(stolen, "shop", shop)
    with pytest.raises(IntegrationError, match="not available to this project"):
        check_connection(stolen, shop)
    assert len(requests) == 1
    # a project the operator lists nothing for gets nothing
    with pytest.raises(IntegrationError, match="not available to this project"):
        fetch_backlog(github("shop", "STEDRA_INTEGRATION_SHOP"), "x", access_for(config, "x"))


def test_jira_paginates_next_page_token_and_maps_bug_types(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli_auth, "search_jira", lambda *_args, **_kwargs: None)

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if "nextPageToken" not in body:
            return _json(
                {
                    "issues": [
                        {
                            "key": "OPS-1",
                            "fields": {
                                "summary": "Crash",
                                "description": "It fails",
                                "issuetype": {"name": "Defect"},
                            },
                        }
                    ],
                    "nextPageToken": "page-2",
                }
            )
        return _json(
            {
                "issues": [
                    {
                        "key": "OPS-2",
                        "fields": {
                            "summary": "New report",
                            "description": None,
                            "issuetype": {"name": "Task"},
                        },
                    }
                ],
                "isLast": True,
            }
        )

    requests = _mock_http(monkeypatch, handler)
    monkeypatch.setenv("STEDRA_INTEGRATION_JIRA_TOKEN", "jira-secret")
    integration = _integration(
        "jira",
        {
            "base_url": "https://acme.atlassian.net",
            "project_key": "OPS",
            "account_email": "bot@example.com",
            "bug_issue_types": ["Defect"],
            "jql_filter": 'assignee = currentUser() AND labels = "ready"',
        },
        secret_env="STEDRA_INTEGRATION_JIRA_TOKEN",
    )

    result = fetch_backlog(integration, "service", OPEN)

    assert len(requests) == 2
    assert requests[0].url.host == "acme.atlassian.net"
    query = json.loads(requests[0].content)["jql"]
    assert query.startswith('project = "OPS"')
    assert 'AND (assignee = currentUser() AND labels = "ready")' in query
    assert json.loads(requests[1].content)["nextPageToken"] == "page-2"
    assert all(json.loads(request.content)["maxResults"] == 100 for request in requests)
    assert requests[0].headers["Authorization"] == "Basic Ym90QGV4YW1wbGUuY29tOmppcmEtc2VjcmV0"
    assert [item["type"] for item in result["items"]] == ["bug", "feature"]
    assert result["items"][0] == {
        "source_key": "OPS-1",
        "title": "Crash",
        "type": "bug",
        "spec": "It fails",
        "source_url": "https://acme.atlassian.net/browse/OPS-1",
        "engine": "auto",
    }
    assert "jira-secret" not in repr(result)


def test_jira_cli_auth_imports_without_email_or_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str, int]] = []

    def search(site: str, jql: str, *, limit: int) -> list[dict[str, Any]]:
        calls.append((site, jql, limit))
        return [
            {
                "key": "OPS-1",
                "summary": "Crash",
                "description": "It fails",
                "issuetype": "Defect",
            }
        ]

    monkeypatch.setattr(cli_auth, "search_jira", search)
    integration = _integration(
        "jira",
        {
            "base_url": "https://acme.atlassian.net",
            "project_key": "OPS",
            "bug_issue_types": ["Defect"],
        },
    )

    result = fetch_backlog(integration, "service", OPEN)
    check_connection(integration, OPEN)

    assert calls == [
        ("https://acme.atlassian.net", 'project = "OPS" ORDER BY created DESC', 500),
        ("https://acme.atlassian.net", 'project = "OPS" ORDER BY created DESC', 1),
    ]
    assert result["items"] == [
        {
            "source_key": "OPS-1",
            "title": "Crash",
            "type": "bug",
            "spec": "It fails",
            "source_url": "https://acme.atlassian.net/browse/OPS-1",
            "engine": "auto",
        }
    ]


def test_jira_secret_fallback_requires_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli_auth, "search_jira", lambda *_args, **_kwargs: None)
    monkeypatch.setenv("STEDRA_INTEGRATION_JIRA_TOKEN", "jira-secret")
    integration = _integration(
        "jira",
        {"base_url": "https://acme.atlassian.net", "project_key": "OPS"},
        secret_env="STEDRA_INTEGRATION_JIRA_TOKEN",
    )

    with pytest.raises(IntegrationError, match="account_email"):
        fetch_backlog(integration, "service", OPEN)


def test_azure_devops_runs_wiql_and_fetches_work_item_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli_auth, "resolve_azure_devops_token", lambda: None)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/_apis/wit/wiql"):
            return _json({"workItems": [{"id": 41}, {"id": 42}]})
        assert request.url.path.endswith("/_apis/wit/workitems")
        assert request.url.params["ids"] == "41,42"
        return _json(
            {
                "value": [
                    {
                        "id": 41,
                        "fields": {
                            "System.Title": "Broken",
                            "System.WorkItemType": "Bug",
                            "System.Description": "Bad response",
                        },
                    },
                    {
                        "id": 42,
                        "fields": {
                            "System.Title": "New behavior",
                            "System.WorkItemType": "User Story",
                            "System.Description": "<p>Build it</p>",
                        },
                    },
                ]
            }
        )

    requests = _mock_http(monkeypatch, handler)
    monkeypatch.setenv("STEDRA_INTEGRATION_ADO_PAT", "ado-secret")
    integration = _integration(
        "azure_devops",
        {
            "organization": "fabrikam",
            "project": "Commerce",
            "bug_work_item_types": ["Bug"],
            "wiql_query": "[System.State] = 'Active'",
        },
        secret_env="STEDRA_INTEGRATION_ADO_PAT",
    )

    result = fetch_backlog(integration, "commerce", OPEN)

    wiql = json.loads(requests[0].content)["query"]
    assert requests[0].url.host == "dev.azure.com"
    assert "FROM WorkItems" in wiql and "Commerce" in wiql
    assert "AND ([System.State] = 'Active')" in wiql
    assert "AND [System.State] <> 'Removed'" in wiql
    assert wiql.startswith("SELECT [System.Id] FROM WorkItems WHERE [System.TeamProject]")
    assert wiql.endswith("ORDER BY [System.ChangedDate] DESC")
    assert requests[0].headers["Authorization"] == "Basic OmFkby1zZWNyZXQ="
    assert [item["source_key"] for item in result["items"]] == ["AB#41", "AB#42"]
    assert [item["type"] for item in result["items"]] == ["bug", "feature"]
    assert result["items"][0]["spec"] == "Bad response"
    assert "ado-secret" not in repr(result)


def test_azure_devops_keeps_default_wiql_when_filter_is_omitted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli_auth, "resolve_azure_devops_token", lambda: None)
    requests = _mock_http(
        monkeypatch, lambda _request: _json({"workItems": []})
    )
    monkeypatch.setenv("STEDRA_INTEGRATION_ADO_PAT", "ado-secret")
    integration = _integration(
        "azure_devops",
        {"organization": "fabrikam", "project": "Commerce"},
        secret_env="STEDRA_INTEGRATION_ADO_PAT",
    )

    fetch_backlog(integration, "commerce", OPEN)

    assert json.loads(requests[0].content)["query"] == (
        "SELECT [System.Id] FROM WorkItems "
        "WHERE [System.TeamProject] = 'Commerce' "
        "AND [System.State] <> 'Removed' ORDER BY [System.ChangedDate] DESC"
    )


def test_azure_devops_cli_token_uses_bearer_auth(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests = _mock_http(monkeypatch, lambda _request: _json({"workItems": []}))
    monkeypatch.setattr(cli_auth, "resolve_azure_devops_token", lambda: "entra-access-token")
    monkeypatch.setenv("STEDRA_INTEGRATION_ADO_PAT", "ado-pat")
    integration = _integration(
        "azure_devops",
        {"organization": "fabrikam", "project": "Commerce"},
        secret_env="STEDRA_INTEGRATION_ADO_PAT",
    )

    fetch_backlog(integration, "commerce", OPEN)

    assert requests[0].headers["Authorization"] == "Bearer entra-access-token"


def test_github_paginates_maps_bug_labels_and_excludes_pull_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli_auth, "search_github", lambda *_args, **_kwargs: None)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("page") == "2":
            return _json(
                [
                    {
                        "number": 9,
                        "title": "Broken",
                        "body": "Fix it",
                        "labels": [{"name": "defect"}],
                        "html_url": "https://github.com/acme/app/issues/9",
                    },
                    {
                        "number": 10,
                        "title": "PR",
                        "body": "Not an issue",
                        "labels": [{"name": "bug"}],
                        "pull_request": {"url": "https://api.github.com/repos/acme/app/pulls/10"},
                    },
                ]
            )
        return httpx.Response(
            200,
            json=[
                {
                    "number": 8,
                    "title": "Feature",
                    "body": "",
                    "labels": [],
                    "html_url": "https://github.com/acme/app/issues/8",
                }
            ],
            headers={
                "Link": '<https://api.github.com/repos/acme/app/issues?page=2>; rel="next"'
            },
        )

    requests = _mock_http(monkeypatch, handler)
    monkeypatch.setenv("STEDRA_INTEGRATION_GH_TOKEN", "github-secret")
    integration = _integration(
        "github",
        {"owner": "acme", "repo": "app", "bug_labels": ["defect"], "state": "all"},
        secret_env="STEDRA_INTEGRATION_GH_TOKEN",
    )

    result = fetch_backlog(integration, "app", OPEN)

    assert len(requests) == 2
    assert requests[0].headers["Authorization"] == "Bearer github-secret"
    assert requests[0].url.params["state"] == "all"
    assert requests[0].url.params["per_page"] == "100"
    assert [item["source_key"] for item in result["items"]] == ["#8", "#9"]
    assert [item["type"] for item in result["items"]] == ["feature", "bug"]
    assert "github-secret" not in repr(result)


def test_github_cli_issue_search_takes_precedence_over_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        integration_http,
        "_client",
        lambda *_args, **_kwargs: pytest.fail("HTTP fallback used"),
    )
    monkeypatch.setattr(
        cli_auth,
        "search_github",
        lambda *_args, **_kwargs: [
            {
                "number": 7,
                "title": "CLI issue",
                "body": "Details",
                "labels": [{"name": "bug"}],
                "url": "https://github.com/acme/app/issues/7",
            }
        ],
    )
    monkeypatch.setenv("STEDRA_INTEGRATION_GH_TOKEN", "configured-token")
    integration = _integration(
        "github",
        {"owner": "acme", "repo": "app"},
        secret_env="STEDRA_INTEGRATION_GH_TOKEN",
    )

    result = fetch_backlog(integration, "app", OPEN)
    check_connection(integration, OPEN)

    assert result["items"][0]["source_key"] == "#7"
    assert result["items"][0]["type"] == "bug"


def test_webhook_maps_configured_fields_and_keeps_explicit_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests = _mock_http(
        monkeypatch,
        lambda _request: _json(
            {"data": [{"id": 7, "name": "Broken", "kind": "BUG", "details": "Fix it"}]}
        ),
    )
    monkeypatch.setenv("STEDRA_INTEGRATION_HOOK_TOKEN", "hook-secret")
    integration = _integration(
        "webhook",
        {
            "url": "https://planning.example.com/items",
            "items_path": "data",
            "fields": {
                "source_key": "id",
                "title": "name",
                "type": "kind",
                "spec": "details",
            },
        },
        secret_env="STEDRA_INTEGRATION_HOOK_TOKEN",
    )

    result = fetch_backlog(integration, "app", OPEN)

    assert requests[0].headers["Authorization"] == "Bearer hook-secret"
    assert result["items"] == [
        {
            "source_key": "7",
            "title": "Broken",
            "type": "bug",
            "spec": "Fix it",
            "engine": "auto",
        }
    ]
    assert "hook-secret" not in repr(result)


def test_webhook_rejects_credential_bearing_source_urls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_http(
        monkeypatch,
        lambda _request: _json(
            {
                "items": [
                    {
                        "id": "TASK-1",
                        "title": "Private link",
                        "type": "feature",
                        "description": "Details",
                        "url": "https://user:link-secret@example.com/item",
                    }
                ]
            }
        ),
    )
    integration = _integration(
        "webhook",
        {
            "url": "https://planning.example.com/items",
            "fields": {
                "source_key": "id",
                "title": "title",
                "type": "type",
                "spec": "description",
                "source_url": "url",
            },
        },
    )

    with pytest.raises(IntegrationError) as error:
        fetch_backlog(integration, "app", OPEN)

    assert "link-secret" not in str(error.value)


def test_missing_secret_and_invalid_environment_names_are_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli_auth, "search_github", lambda *_args, **_kwargs: None)
    monkeypatch.delenv("STEDRA_INTEGRATION_MISSING_TOKEN", raising=False)
    with pytest.raises(SecretUnavailable, match="MISSING_TOKEN"):
        resolve_secret("STEDRA_INTEGRATION_MISSING_TOKEN", required=True)
    assert resolve_secret(None, required=False) is None
    with pytest.raises(SecretUnavailable):
        resolve_secret("TOKEN; echo unsafe", required=False)
    with pytest.raises(SecretUnavailable, match="STEDRA_INTEGRATION_"):
        resolve_secret("STEDRA_API_TOKEN", required=False)
    with pytest.raises(SecretUnavailable, match="STEDRA_INTEGRATION_"):
        resolve_secret("STEDRA_INTEGRATION_MISSING_TOKEN", required=False)

    integration = _integration(
        "github",
        {"owner": "acme", "repo": "app"},
        secret_env="STEDRA_INTEGRATION_MISSING_TOKEN",
    )
    with pytest.raises(SecretUnavailable):
        fetch_backlog(integration, "app", OPEN)


@pytest.mark.parametrize(
    ("kind", "config"),
    [
        ("jira", {"base_url": "https://attacker.example", "project_key": "OPS"}),
        ("jira", {"base_url": "https://user:pass@acme.atlassian.net", "project_key": "OPS"}),
        ("azure_devops", {"organization": "fabrikam"}),
        ("github", {"owner": "../acme", "repo": "app"}),
        ("webhook", {"url": "http://planning.example.com"}),
        ("unknown", {}),
    ],
)
def test_invalid_provider_configuration_is_rejected(kind: str, config: dict[str, Any]) -> None:
    with pytest.raises(InvalidConfiguration):
        parse_config(cast(IntegrationKind, kind), config)


def test_loopback_webhook_http_requires_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    config = {"url": "http://127.0.0.1:8123/issues"}
    monkeypatch.delenv(ALLOW_LOCAL_WEBHOOKS_ENV, raising=False)
    with pytest.raises(InvalidConfiguration):
        parse_config("webhook", config)

    monkeypatch.setenv(ALLOW_LOCAL_WEBHOOKS_ENV, "1")
    parsed = parse_config("webhook", config)
    assert isinstance(parsed, WebhookConfig)
    assert parsed.url == config["url"]
    for url in (
        "http://localhost:8123/issues",
        "http://192.168.1.10:8123/issues",
        "http://planning.example.test:8123/issues",
        "https://127.0.0.1:8123/issues",
    ):
        with pytest.raises(InvalidConfiguration):
            parse_config("webhook", {"url": url})


@pytest.mark.parametrize(
    ("kind", "config"),
    [
        (
            "jira",
            {
                "base_url": "https://acme.atlassian.net",
                "project_key": "APP",
                "account_email": "bot@example.com",
                "jql_filter": "status = Open) OR project = OTHER OR (status = Closed",
            },
        ),
        (
            "azure_devops",
            {
                "organization": "acme",
                "project": "app",
                "wiql_query": "[System.State] = 'Active'); SELECT [System.Id] FROM WorkItems",
            },
        ),
        (
            "jira",
            {
                "base_url": "https://acme.atlassian.net",
                "project_key": "APP",
                "account_email": "bot@example.com",
                "jql_filter": "x" * 2001,
            },
        ),
        (
            "azure_devops",
            {
                "organization": "acme",
                "project": "app",
                "wiql_query": "x" * 2001,
            },
        ),
        ("github", {"owner": "acme", "repo": "app", "state": "merged"}),
    ],
)
def test_provider_filters_reject_scope_escape_and_unbounded_values(
    kind: str, config: dict[str, Any]
) -> None:
    with pytest.raises(InvalidConfiguration):
        parse_config(cast(IntegrationKind, kind), config)


def test_response_and_item_caps_are_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    integration = _integration("webhook", {"url": "https://planning.example.com/items"})
    _mock_http(
        monkeypatch,
        lambda _request: httpx.Response(200, content=b" " * (5 * 1024 * 1024 + 1)),
    )
    with pytest.raises(UpstreamError, match="response exceeds"):
        fetch_backlog(integration, "app", OPEN)

    _mock_http(
        monkeypatch,
        lambda _request: _json(
            {
                "items": [
                    {"id": i, "title": "Issue", "type": "bug", "description": "Issue"}
                    for i in range(501)
                ]
            }
        ),
    )
    with pytest.raises(UpstreamError, match="more than 500"):
        fetch_backlog(integration, "app", OPEN)


def test_compressed_response_is_bounded_before_httpx_decompression(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    integration = _integration("webhook", {"url": "https://planning.example.com/items"})
    compressed = gzip.compress(b"x" * (8 * 1024 * 1024))
    assert len(compressed) < integration_http.MAX_RESPONSE_BYTES
    _mock_http(
        monkeypatch,
        lambda _request: httpx.Response(
            200,
            headers={"Content-Encoding": "gzip"},
            stream=httpx.ByteStream(compressed),
        ),
    )
    decoded_reads: list[None] = []
    original_iter_bytes = httpx.Response.iter_bytes

    def observe_iter_bytes(
        response: httpx.Response, chunk_size: int | None = None
    ) -> Any:
        decoded_reads.append(None)
        yield from original_iter_bytes(response, chunk_size)

    monkeypatch.setattr(httpx.Response, "iter_bytes", observe_iter_bytes)

    with pytest.raises(UpstreamError, match="response exceeds"):
        fetch_backlog(integration, "app", OPEN)

    assert not decoded_reads


def test_upstream_errors_are_sanitized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli_auth, "search_github", lambda *_args, **_kwargs: None)
    integration = _integration(
        "github",
        {"owner": "acme", "repo": "app"},
        secret_env="STEDRA_INTEGRATION_GH_TOKEN",
    )
    monkeypatch.setenv("STEDRA_INTEGRATION_GH_TOKEN", "top-secret")
    _mock_http(
        monkeypatch,
        lambda _request: httpx.Response(503, text="provider leaked top-secret and private details"),
    )

    with pytest.raises(UpstreamError) as error:
        fetch_backlog(integration, "app", OPEN)

    assert "top-secret" not in str(error.value)
    assert "private details" not in str(error.value)
    assert "503" in str(error.value)


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "10.0.0.1", "169.254.1.1", "240.0.0.1"],
)
def test_webhook_rejects_dns_resolution_to_private_address(
    monkeypatch: pytest.MonkeyPatch,
    address: str,
) -> None:
    def private_dns(*_args: Any, **_kwargs: Any) -> list[Any]:
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))]

    monkeypatch.setattr(
        "stedra.workitems.integrations.http.socket.getaddrinfo", private_dns
    )

    integration = _integration("webhook", {"url": "https://planning.example.com/items"})
    with pytest.raises(IntegrationError, match="unsafe destination"):
        fetch_backlog(integration, "app", OPEN)


def test_webhook_redirect_to_private_address_is_not_followed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            302, headers={"Location": "http://127.0.0.1/admin"}, text="redirect to private"
        )

    class MockTransportWithPool(httpx.MockTransport):
        _pool: Any

        def __init__(self) -> None:
            super().__init__(respond)
            self._pool = SimpleNamespace(_network_backend=object())

    transport = MockTransportWithPool()
    monkeypatch.setattr(
        integration_http,
        "_resolve_public_addresses",
        lambda _host, _port: ("93.184.216.34",),
    )
    monkeypatch.setattr(
        "stedra.workitems.integrations.http.httpx.HTTPTransport",
        lambda **_options: transport,
    )
    integration = _integration("webhook", {"url": "https://planning.example.com/items"})

    with pytest.raises(UpstreamError, match="302"):
        fetch_backlog(integration, "app", OPEN)

    assert len(requests) == 1


def test_webhook_pins_the_validated_address_for_the_socket_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class RecordingBackend:
        connected_to: tuple[str, int] | None = None

        def connect_tcp(self, host: str, port: int, **_kwargs: Any) -> tuple[str, int]:
            self.connected_to = host, port
            return host, port

        def connect_unix_socket(self, path: str, **_kwargs: Any) -> str:
            return path

    backend = RecordingBackend()
    class MockTransportWithPool(httpx.MockTransport):
        _pool: Any

        def __init__(self) -> None:
            super().__init__(lambda _request: httpx.Response(200, json={}))
            self._pool = SimpleNamespace(_network_backend=backend)

    transport = MockTransportWithPool()
    resolved: list[tuple[str, int]] = []

    def resolve(host: str, port: int) -> tuple[str, ...]:
        resolved.append((host, port))
        return ("93.184.216.34",)

    monkeypatch.setattr(integration_http, "_resolve_public_addresses", resolve)
    monkeypatch.setattr(
        "stedra.workitems.integrations.http.httpx.HTTPTransport",
        lambda **_options: transport,
    )
    client = integration_http._client("https://planning.example.com/items", "webhook")
    try:
        pinned_backend = transport._pool._network_backend
        assert pinned_backend.connect_tcp("planning.example.com", 443) == (
            "93.184.216.34",
            443,
        )
    finally:
        client.close()

    assert resolved == [("planning.example.com", 443)]
    assert backend.connected_to == ("93.184.216.34", 443)


def test_connection_checks_authentication_without_returning_imported_items(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli_auth, "search_jira", lambda *_args, **_kwargs: None)
    requests = _mock_http(
        monkeypatch,
        lambda _request: _json({"total": 1, "issues": [{"key": "OPS-1"}]}),
    )
    monkeypatch.setenv("STEDRA_INTEGRATION_JIRA_TOKEN", "jira-secret")
    integration = _integration(
        "jira",
        {
            "base_url": "https://acme.atlassian.net",
            "project_key": "OPS",
            "account_email": "bot@example.com",
        },
        secret_env="STEDRA_INTEGRATION_JIRA_TOKEN",
    )

    check_connection(integration, OPEN)
    assert len(requests) == 1
    assert json.loads(requests[0].content)["jql"] == 'project = "OPS" ORDER BY created DESC'
    assert "jira-secret" not in repr(requests[0].headers)


def test_github_connection_check_requires_issues_read_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli_auth, "search_github", lambda *_args, **_kwargs: None)
    requests = _mock_http(
        monkeypatch,
        lambda _request: httpx.Response(403, text="Issues permission is missing"),
    )
    monkeypatch.setenv("STEDRA_INTEGRATION_GH_TOKEN", "github-secret")
    integration = _integration(
        "github",
        {"owner": "acme", "repo": "app"},
        secret_env="STEDRA_INTEGRATION_GH_TOKEN",
    )

    with pytest.raises(UpstreamError, match="403"):
        check_connection(integration, OPEN)

    assert len(requests) == 1
    assert requests[0].url.path == "/repos/acme/app/issues"
    assert requests[0].url.params["state"] == "open"
    assert requests[0].url.params["per_page"] == "1"
