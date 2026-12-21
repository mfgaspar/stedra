"""Server-configured REST web hooks for importing upstream backlog items."""

from __future__ import annotations

import json
import os
from typing import Any

import httpx
from pydantic import AnyHttpUrl, TypeAdapter, ValidationError

from compose.core.config import BacklogHook
from compose.workitems.models import ENGINE_NAMES

MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_ITEMS = 500
REQUEST_TIMEOUT_SECONDS = 10
_HTTP_URL = TypeAdapter(AnyHttpUrl)


class BacklogHookError(Exception):
    """A configured upstream REST web hook could not provide a valid backlog."""


def fetch(hook: BacklogHook, repo_name: str) -> dict[str, Any]:
    """Fetch and normalize a hook response without exposing credentials to the client."""
    headers = {"Accept": "application/json"}
    if hook.token_env:
        token = os.environ.get(hook.token_env)
        if not token:
            raise BacklogHookError(
                f"Web hook {hook.id!r} requires environment variable {hook.token_env}"
            )
        headers["Authorization"] = f"Bearer {token}"

    body = bytearray()
    try:
        with httpx.stream(
            "GET",
            str(hook.url),
            headers=headers,
            follow_redirects=False,
            timeout=REQUEST_TIMEOUT_SECONDS,
        ) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                    raise BacklogHookError(
                        f"Web hook {hook.id!r} response exceeds {MAX_RESPONSE_BYTES} bytes"
                    )
                body.extend(chunk)
    except httpx.HTTPStatusError as exc:
        raise BacklogHookError(
            f"Web hook {hook.id!r} returned HTTP {exc.response.status_code}"
        ) from None
    except httpx.HTTPError as exc:
        raise BacklogHookError(
            f"Web hook {hook.id!r} request failed ({type(exc).__name__})"
        ) from None

    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BacklogHookError(f"Web hook {hook.id!r} did not return valid JSON") from None

    raw_items = _lookup(payload, hook.items_path)
    if not isinstance(raw_items, list):
        raise BacklogHookError(f"Web hook {hook.id!r} items_path must resolve to a JSON array")
    if len(raw_items) > MAX_ITEMS:
        raise BacklogHookError(f"Web hook {hook.id!r} returned more than {MAX_ITEMS} items")

    items = [_normalize_item(hook, item, index) for index, item in enumerate(raw_items)]
    return {
        "provider": hook.id,
        "connected": True,
        "board": f"{repo_name.upper()} · {hook.name}",
        "sample": False,
        "items": items,
    }


def _normalize_item(hook: BacklogHook, raw: Any, index: int) -> dict[str, str]:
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
                mapped[field] = str(_HTTP_URL.validate_python(mapped[field]))
            except ValidationError:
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
