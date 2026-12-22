from __future__ import annotations

import gzip
import json
import socket
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest

from compose.access.models import RepoIntegration
from compose.workitems.integrations import fetch_backlog
from compose.workitems.integrations import http as integration_http
from compose.workitems.integrations import test_connection as check_connection
from compose.workitems.integrations.config import (
    IntegrationError,
    IntegrationKind,
    InvalidConfiguration,
    parse_config,
)
from compose.workitems.integrations.http import UpstreamError
from compose.workitems.integrations.secrets import SecretUnavailable, resolve_secret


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


def test_jira_paginates_next_page_token_and_maps_bug_types(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
    monkeypatch.setenv("COMPOSE_INTEGRATION_JIRA_TOKEN", "jira-secret")
    integration = _integration(
        "jira",
        {
            "base_url": "https://acme.atlassian.net",
            "project_key": "OPS",
            "account_email": "bot@example.com",
            "bug_issue_types": ["Defect"],
            "jql_filter": 'assignee = currentUser() AND labels = "ready"',
        },
        secret_env="COMPOSE_INTEGRATION_JIRA_TOKEN",
    )

    result = fetch_backlog(integration, "service")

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


def test_azure_devops_runs_wiql_and_fetches_work_item_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
    monkeypatch.setenv("COMPOSE_INTEGRATION_ADO_PAT", "ado-secret")
    integration = _integration(
        "azure_devops",
        {
            "organization": "fabrikam",
            "project": "Commerce",
            "bug_work_item_types": ["Bug"],
            "wiql_query": "[System.State] = 'Active'",
        },
        secret_env="COMPOSE_INTEGRATION_ADO_PAT",
    )

    result = fetch_backlog(integration, "commerce")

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
    requests = _mock_http(
        monkeypatch, lambda _request: _json({"workItems": []})
    )
    monkeypatch.setenv("COMPOSE_INTEGRATION_ADO_PAT", "ado-secret")
    integration = _integration(
        "azure_devops",
        {"organization": "fabrikam", "project": "Commerce"},
        secret_env="COMPOSE_INTEGRATION_ADO_PAT",
    )

    fetch_backlog(integration, "commerce")

    assert json.loads(requests[0].content)["query"] == (
        "SELECT [System.Id] FROM WorkItems "
        "WHERE [System.TeamProject] = 'Commerce' "
        "AND [System.State] <> 'Removed' ORDER BY [System.ChangedDate] DESC"
    )


def test_github_paginates_maps_bug_labels_and_excludes_pull_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
    monkeypatch.setenv("COMPOSE_INTEGRATION_GH_TOKEN", "github-secret")
    integration = _integration(
        "github",
        {"owner": "acme", "repo": "app", "bug_labels": ["defect"], "state": "all"},
        secret_env="COMPOSE_INTEGRATION_GH_TOKEN",
    )

    result = fetch_backlog(integration, "app")

    assert len(requests) == 2
    assert requests[0].headers["Authorization"] == "Bearer github-secret"
    assert requests[0].url.params["state"] == "all"
    assert requests[0].url.params["per_page"] == "100"
    assert [item["source_key"] for item in result["items"]] == ["#8", "#9"]
    assert [item["type"] for item in result["items"]] == ["feature", "bug"]
    assert "github-secret" not in repr(result)


def test_webhook_maps_configured_fields_and_keeps_explicit_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests = _mock_http(
        monkeypatch,
        lambda _request: _json(
            {"data": [{"id": 7, "name": "Broken", "kind": "BUG", "details": "Fix it"}]}
        ),
    )
    monkeypatch.setenv("COMPOSE_INTEGRATION_HOOK_TOKEN", "hook-secret")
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
        secret_env="COMPOSE_INTEGRATION_HOOK_TOKEN",
    )

    result = fetch_backlog(integration, "app")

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
        fetch_backlog(integration, "app")

    assert "link-secret" not in str(error.value)


def test_missing_secret_and_invalid_environment_names_are_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("COMPOSE_INTEGRATION_MISSING_TOKEN", raising=False)
    with pytest.raises(SecretUnavailable, match="MISSING_TOKEN"):
        resolve_secret("COMPOSE_INTEGRATION_MISSING_TOKEN", required=True)
    assert resolve_secret(None, required=False) is None
    with pytest.raises(SecretUnavailable):
        resolve_secret("TOKEN; echo unsafe", required=False)
    with pytest.raises(SecretUnavailable, match="COMPOSE_INTEGRATION_"):
        resolve_secret("COMPOSE_API_TOKEN", required=False)

    integration = _integration(
        "github",
        {"owner": "acme", "repo": "app"},
        secret_env="COMPOSE_INTEGRATION_MISSING_TOKEN",
    )
    with pytest.raises(SecretUnavailable):
        fetch_backlog(integration, "app")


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
        fetch_backlog(integration, "app")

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
        fetch_backlog(integration, "app")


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
        fetch_backlog(integration, "app")

    assert not decoded_reads


def test_upstream_errors_are_sanitized(monkeypatch: pytest.MonkeyPatch) -> None:
    integration = _integration(
        "github",
        {"owner": "acme", "repo": "app"},
        secret_env="COMPOSE_INTEGRATION_GH_TOKEN",
    )
    monkeypatch.setenv("COMPOSE_INTEGRATION_GH_TOKEN", "top-secret")
    _mock_http(
        monkeypatch,
        lambda _request: httpx.Response(503, text="provider leaked top-secret and private details"),
    )

    with pytest.raises(UpstreamError) as error:
        fetch_backlog(integration, "app")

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
        "compose.workitems.integrations.http.socket.getaddrinfo", private_dns
    )

    integration = _integration("webhook", {"url": "https://planning.example.com/items"})
    with pytest.raises(IntegrationError, match="unsafe destination"):
        fetch_backlog(integration, "app")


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
        "compose.workitems.integrations.http.httpx.HTTPTransport",
        lambda **_options: transport,
    )
    integration = _integration("webhook", {"url": "https://planning.example.com/items"})

    with pytest.raises(UpstreamError, match="302"):
        fetch_backlog(integration, "app")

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
        "compose.workitems.integrations.http.httpx.HTTPTransport",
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
    requests = _mock_http(
        monkeypatch,
        lambda _request: _json({"total": 1, "issues": [{"key": "OPS-1"}]}),
    )
    monkeypatch.setenv("COMPOSE_INTEGRATION_JIRA_TOKEN", "jira-secret")
    integration = _integration(
        "jira",
        {
            "base_url": "https://acme.atlassian.net",
            "project_key": "OPS",
            "account_email": "bot@example.com",
        },
        secret_env="COMPOSE_INTEGRATION_JIRA_TOKEN",
    )

    check_connection(integration)
    assert len(requests) == 1
    assert json.loads(requests[0].content)["jql"] == 'project = "OPS" ORDER BY created DESC'
    assert "jira-secret" not in repr(requests[0].headers)


def test_github_connection_check_requires_issues_read_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests = _mock_http(
        monkeypatch,
        lambda _request: httpx.Response(403, text="Issues permission is missing"),
    )
    monkeypatch.setenv("COMPOSE_INTEGRATION_GH_TOKEN", "github-secret")
    integration = _integration(
        "github",
        {"owner": "acme", "repo": "app"},
        secret_env="COMPOSE_INTEGRATION_GH_TOKEN",
    )

    with pytest.raises(UpstreamError, match="403"):
        check_connection(integration)

    assert len(requests) == 1
    assert requests[0].url.path == "/repos/acme/app/issues"
    assert requests[0].url.params["state"] == "open"
    assert requests[0].url.params["per_page"] == "1"
