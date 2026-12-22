"""Webhook integration adapter and shared backlog item normalization."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from pydantic import AnyHttpUrl, TypeAdapter, ValidationError

from compose.access.models import RepoIntegration
from compose.workitems.models import ENGINE_NAMES

_HTTP_URL = TypeAdapter(AnyHttpUrl)


class BacklogHookError(Exception):
    """A webhook response could not be normalized into backlog items."""


@dataclass(frozen=True)
class WebhookMapping:
    id: str
    name: str
    url: str
    fields: dict[str, str]
    items_path: str = "items"


def fetch_integration(integration: RepoIntegration, repo_name: str) -> dict[str, Any]:
    """Fetch a project-owned webhook through the safe shared HTTP adapter."""
    from compose.workitems.integrations.config import IntegrationError, WebhookConfig, parse_config
    from compose.workitems.integrations.http import check_item_count, request_json
    from compose.workitems.integrations.secrets import resolve_secret

    config = parse_config("webhook", integration.config)
    if not isinstance(config, WebhookConfig):
        raise IntegrationError("Invalid webhook configuration")
    hook = WebhookMapping(
        id="project-integration",
        name=integration.name,
        url=config.url,
        items_path=config.items_path,
        fields=config.fields,
    )
    token = resolve_secret(integration.secret_env, required=False)
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    payload, _ = request_json("GET", config.url, kind="webhook", headers=headers)
    raw_items = _lookup(payload, config.items_path)
    if not isinstance(raw_items, list):
        raise IntegrationError("webhook items_path must resolve to a JSON array")
    check_item_count("webhook", len(raw_items))
    try:
        items = [_normalize_item(hook, item, index) for index, item in enumerate(raw_items)]
    except BacklogHookError as exc:
        raise IntegrationError(str(exc)) from None
    return {
        "provider": integration.kind,
        "name": integration.name,
        "connected": True,
        "board": f"{repo_name.upper()} · {integration.name}",
        "sample": False,
        "items": items,
    }


def test_integration_connection(integration: RepoIntegration) -> None:
    """Validate webhook credentials and read access without returning its items."""
    from compose.workitems.integrations.config import IntegrationError, WebhookConfig, parse_config
    from compose.workitems.integrations.http import request_json
    from compose.workitems.integrations.secrets import resolve_secret

    config = parse_config("webhook", integration.config)
    if not isinstance(config, WebhookConfig):
        raise IntegrationError("Invalid webhook configuration")
    token = resolve_secret(integration.secret_env, required=False)
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request_json("GET", config.url, kind="webhook", headers=headers)


def _normalize_item(hook: WebhookMapping, raw: Any, index: int) -> dict[str, str]:
    if not isinstance(raw, dict):
        raise BacklogHookError(f"Web hook {hook.id!r} item {index} must be a JSON object")

    mapped: dict[str, str] = {}
    for field, path in hook.fields.items():
        value = _lookup(raw, path)
        if field == "source_url" and value in (None, ""):
            continue
        if value is None or isinstance(value, (dict, list, bool)):
            raise BacklogHookError(f"Web hook {hook.id!r} item {index} has an invalid {field}")
        mapped[field] = str(value).strip()
        if field == "source_url":
            try:
                source_url = mapped[field]
                parsed_url = urlsplit(source_url)
                if (
                    parsed_url.username is not None
                    or parsed_url.password is not None
                    or parsed_url.fragment
                    or "#" in source_url
                ):
                    raise ValueError
                mapped[field] = str(_HTTP_URL.validate_python(source_url))
            except (ValidationError, ValueError):
                raise BacklogHookError(
                    f"Web hook {hook.id!r} item {index} has an invalid source_url"
                ) from None
        if not mapped[field]:
            if field == "source_url":
                mapped.pop(field)
                continue
            raise BacklogHookError(f"Web hook {hook.id!r} item {index} has an empty {field}")

    item_type = mapped["type"].lower()
    if item_type not in {"feature", "bug"}:
        raise BacklogHookError(f"Web hook {hook.id!r} item {index} type must be 'feature' or 'bug'")
    mapped["type"] = item_type
    mapped.setdefault("engine", "auto")
    if mapped["engine"] not in ENGINE_NAMES:
        allowed = ", ".join(repr(name) for name in ENGINE_NAMES)
        raise BacklogHookError(f"Web hook {hook.id!r} item {index} engine must be one of {allowed}")
    return mapped


def _lookup(value: Any, path: str) -> Any:
    current = value
    for part in path.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdecimal():
            index = int(part)
            current = current[index] if index < len(current) else None
        else:
            return None
    return current
