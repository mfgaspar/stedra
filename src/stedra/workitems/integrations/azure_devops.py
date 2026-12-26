"""Read-only Azure DevOps backlog adapter."""

from __future__ import annotations

import base64
from html.parser import HTMLParser
from typing import Any
from urllib.parse import quote

from stedra.access.models import RepoIntegration
from stedra.workitems.integrations import cli_auth
from stedra.workitems.integrations.config import (
    AzureDevOpsConfig,
    IntegrationError,
    parse_config,
)
from stedra.workitems.integrations.http import check_item_count, request_json
from stedra.workitems.integrations.secrets import resolve_secret

_API_VERSION = "7.1"
_FIELDS = (
    "System.Id",
    "System.Title",
    "System.WorkItemType",
    "System.Description",
)


def fetch(integration: RepoIntegration, repo_name: str, *, cli: bool) -> dict[str, Any]:
    config = _config(integration)
    headers = _headers(integration, cli=cli)
    query_url = _wiql_url(config)
    query = _wiql(config)
    payload, _ = request_json(
        "POST",
        query_url,
        kind="azure_devops",
        headers=headers,
        json_body={"query": query},
    )
    work_items = payload.get("workItems") if isinstance(payload, dict) else None
    if not isinstance(work_items, list):
        raise IntegrationError("azure_devops returned an invalid WIQL response")
    check_item_count("azure_devops", len(work_items))
    ids: list[int] = []
    for ref in work_items:
        item_id = ref.get("id") if isinstance(ref, dict) else None
        if not isinstance(item_id, int) or isinstance(item_id, bool) or item_id <= 0:
            raise IntegrationError("azure_devops returned an invalid work item reference")
        ids.append(item_id)

    items: list[dict[str, str]] = []
    for offset in range(0, len(ids), 200):
        batch = ids[offset : offset + 200]
        url = (
            f"https://dev.azure.com/{quote(config.organization, safe='')}/"
            f"{quote(config.project, safe='')}/_apis/wit/workitems"
            f"?ids={','.join(str(item_id) for item_id in batch)}"
            f"&fields={','.join(_FIELDS)}&api-version={_API_VERSION}"
        )
        details, _ = request_json(
            "GET", url, kind="azure_devops", headers=headers
        )
        rows = details.get("value") if isinstance(details, dict) else None
        if not isinstance(rows, list):
            raise IntegrationError("azure_devops returned invalid work item details")
        items.extend(_normalize_item(config, row) for row in rows)
    check_item_count("azure_devops", len(items))
    return _result(integration, repo_name, items)


def test_connection(integration: RepoIntegration, *, cli: bool) -> None:
    config = _config(integration)
    payload, _ = request_json(
        "POST",
        _wiql_url(config, top=1),
        kind="azure_devops",
        headers=_headers(integration, cli=cli),
        json_body={"query": _wiql(config)},
    )
    if not isinstance(payload, dict) or not isinstance(payload.get("workItems"), list):
        raise IntegrationError("azure_devops returned an invalid connection response")


def _config(integration: RepoIntegration) -> AzureDevOpsConfig:
    config = parse_config("azure_devops", integration.config)
    if not isinstance(config, AzureDevOpsConfig):
        raise IntegrationError("Invalid azure_devops configuration")
    return config


def _headers(integration: RepoIntegration, *, cli: bool) -> dict[str, str]:
    secret = resolve_secret(integration.secret_env, required=False)
    token = cli_auth.resolve_azure_devops_token() if cli else None
    if token:
        return {"Accept": "application/json", "Authorization": f"Bearer {token}"}
    token = secret or resolve_secret(integration.secret_env, required=True)
    assert token is not None
    credential = base64.b64encode(f":{token}".encode()).decode("ascii")
    return {"Accept": "application/json", "Authorization": f"Basic {credential}"}


def _wiql_url(config: AzureDevOpsConfig, *, top: int | None = None) -> str:
    url = (
        f"https://dev.azure.com/{quote(config.organization, safe='')}/"
        f"{quote(config.project, safe='')}/_apis/wit/wiql?api-version={_API_VERSION}"
    )
    return f"{url}&$top={top}" if top is not None else url


def _wiql(config: AzureDevOpsConfig) -> str:
    escaped = config.project.replace("'", "''")
    extra_filter = f" AND ({config.wiql_query})" if config.wiql_query else ""
    return (
        "SELECT [System.Id] FROM WorkItems "
        f"WHERE [System.TeamProject] = '{escaped}' "
        f"AND [System.State] <> 'Removed'{extra_filter} "
        "ORDER BY [System.ChangedDate] DESC"
    )


def _normalize_item(config: AzureDevOpsConfig, row: Any) -> dict[str, str]:
    if not isinstance(row, dict) or not isinstance(row.get("fields"), dict):
        raise IntegrationError("azure_devops returned an invalid work item")
    fields = row["fields"]
    item_id = row.get("id", fields.get("System.Id"))
    title = fields.get("System.Title")
    if (
        not isinstance(item_id, int)
        or isinstance(item_id, bool)
        or not isinstance(title, str)
        or not title.strip()
    ):
        raise IntegrationError("azure_devops returned an invalid work item")
    type_name = fields.get("System.WorkItemType")
    item_type = "bug" if isinstance(type_name, str) and type_name.casefold() in {
        name.casefold() for name in config.bug_work_item_types
    } else "feature"
    source_key = f"AB#{item_id}"
    return {
        "source_key": source_key,
        "title": title.strip(),
        "type": item_type,
        "spec": _plain_text(fields.get("System.Description")),
        "source_url": (
            f"https://dev.azure.com/{quote(config.organization, safe='')}/"
            f"{quote(config.project, safe='')}/_workitems/edit/{item_id}"
        ),
        "engine": "auto",
    }


class _TextOnly(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if text:
            self.parts.append(text)


def _plain_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    parser = _TextOnly()
    parser.feed(value)
    return " ".join(parser.parts)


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
