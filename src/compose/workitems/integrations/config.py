"""Validated, provider-specific configuration for live backlog connections."""

from __future__ import annotations

import ipaddress
import os
import re
from dataclasses import dataclass
from typing import Any, Literal, TypeAlias, cast
from urllib.parse import SplitResult, urlsplit

IntegrationKind: TypeAlias = Literal["jira", "azure_devops", "github", "webhook"]
ALLOW_LOCAL_WEBHOOKS_ENV = "COMPOSE_ALLOW_LOCAL_WEBHOOKS"
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SECRET_ENV_PREFIX = "COMPOSE_INTEGRATION_"
_MAX_FILTER_LENGTH = 2000
_WEBHOOK_FIELDS = frozenset(
    {"source_key", "title", "type", "spec", "engine", "source_url"}
)
_REQUIRED_WEBHOOK_FIELDS = frozenset({"source_key", "title", "type", "spec"})


class IntegrationError(Exception):
    """A project integration could not be used safely."""


class InvalidConfiguration(IntegrationError):
    """A project integration has invalid provider configuration."""


@dataclass(frozen=True)
class JiraConfig:
    base_url: str
    project_key: str
    account_email: str | None
    jql_filter: str | None
    bug_issue_types: tuple[str, ...]


@dataclass(frozen=True)
class AzureDevOpsConfig:
    organization: str
    project: str
    wiql_query: str | None
    bug_work_item_types: tuple[str, ...]


@dataclass(frozen=True)
class GitHubConfig:
    owner: str
    repo: str
    state: Literal["open", "closed", "all"]
    bug_labels: tuple[str, ...]


@dataclass(frozen=True)
class WebhookConfig:
    url: str
    items_path: str
    fields: dict[str, str]


ProviderConfig: TypeAlias = JiraConfig | AzureDevOpsConfig | GitHubConfig | WebhookConfig


def parse_config(kind: IntegrationKind, config: dict[str, Any]) -> ProviderConfig:
    """Validate and normalize the public JSON configuration for a provider."""
    if not isinstance(config, dict):
        raise InvalidConfiguration("Integration config must be an object")

    if kind == "jira":
        _keys(
            config,
            {
                "base_url",
                "url",
                "project_key",
                "account_email",
                "email",
                "jql_filter",
                "bug_issue_types",
                "bug_types",
            },
        )
        base_url = _one_of(config, "base_url", "url")
        email = _one_of(config, "account_email", "email")
        bug_types = _one_of(config, "bug_issue_types", "bug_types")
        return JiraConfig(
            base_url=_provider_url(base_url, kind),
            project_key=_text(config.get("project_key"), "project_key"),
            account_email=_optional_text(email, "account_email"),
            jql_filter=_query_filter(config.get("jql_filter"), "jql_filter"),
            bug_issue_types=_names(
                ["Bug"] if bug_types is None else bug_types, "bug_issue_types"
            ),
        )

    if kind == "azure_devops":
        _keys(
            config,
            {"organization", "project", "wiql_query", "bug_work_item_types", "bug_types"},
        )
        bug_types = _one_of(config, "bug_work_item_types", "bug_types")
        return AzureDevOpsConfig(
            organization=_path_part(config.get("organization"), "organization"),
            project=_path_part(config.get("project"), "project"),
            wiql_query=_query_filter(config.get("wiql_query"), "wiql_query"),
            bug_work_item_types=_names(
                ["Bug"] if bug_types is None else bug_types, "bug_work_item_types"
            ),
        )

    if kind == "github":
        _keys(config, {"owner", "repo", "state", "bug_labels"})
        state = config.get("state", "open")
        if not isinstance(state, str) or state not in {"open", "closed", "all"}:
            raise InvalidConfiguration("state must be open, closed, or all")
        return GitHubConfig(
            owner=_path_part(config.get("owner"), "owner"),
            repo=_path_part(config.get("repo"), "repo"),
            state=cast(Literal["open", "closed", "all"], state),
            bug_labels=_names(config.get("bug_labels", ["bug"]), "bug_labels"),
        )

    if kind == "webhook":
        _keys(config, {"url", "items_path", "fields"})
        url = _webhook_url(config.get("url"))
        items_path = _text(config.get("items_path", "items"), "items_path")
        raw_fields = config.get(
            "fields",
            {
                "source_key": "id",
                "title": "title",
                "type": "type",
                "spec": "description",
            },
        )
        if not isinstance(raw_fields, dict):
            raise InvalidConfiguration("fields must be an object")
        if _REQUIRED_WEBHOOK_FIELDS - raw_fields.keys() or raw_fields.keys() - _WEBHOOK_FIELDS:
            raise InvalidConfiguration(
                "fields must map source_key, title, type and spec; optional fields are "
                "engine and source_url"
            )
        fields = {
            _text(key, "field name"): _text(path, f"fields.{key}")
            for key, path in raw_fields.items()
        }
        return WebhookConfig(url=url, items_path=items_path, fields=fields)

    raise InvalidConfiguration(f"Unsupported integration kind: {kind}")


def validate_secret_env(secret_env: str | None) -> None:
    if secret_env is None:
        return
    if not isinstance(secret_env, str) or not _ENV_NAME.fullmatch(secret_env):
        raise InvalidConfiguration("secret_env must be a valid environment variable name")
    if not secret_env.startswith(_SECRET_ENV_PREFIX) or len(secret_env) == len(_SECRET_ENV_PREFIX):
        raise InvalidConfiguration(
            "secret_env must start with COMPOSE_INTEGRATION_ and include a variable name"
        )


def _query_filter(value: Any, name: str) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    query = _text(value, name)
    if len(query) > _MAX_FILTER_LENGTH:
        raise InvalidConfiguration(f"{name} must be at most {_MAX_FILTER_LENGTH} characters")
    if (
        any(ord(char) < 32 or ord(char) == 127 for char in query)
        or ";" in query
        or "--" in query
        or "/*" in query
        or "*/" in query
    ):
        raise InvalidConfiguration(
            f"{name} must be a single bounded query condition without comments or separators"
        )

    depth = 0
    quote: str | None = None
    index = 0
    while index < len(query):
        char = query[index]
        if quote is not None:
            if char == "\\":
                index += 2
                continue
            if char == quote:
                if index + 1 < len(query) and query[index + 1] == quote:
                    index += 2
                    continue
                quote = None
        elif char in {"'", '"'}:
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                raise InvalidConfiguration(f"{name} must have balanced parentheses")
        index += 1

    if quote is not None or depth != 0:
        raise InvalidConfiguration(f"{name} must have balanced quotes and parentheses")
    return query


def _keys(config: dict[str, Any], allowed: set[str]) -> None:
    unexpected = config.keys() - allowed
    if unexpected:
        raise InvalidConfiguration(f"Unsupported configuration field: {sorted(unexpected)[0]}")


def _one_of(config: dict[str, Any], first: str, second: str) -> Any:
    left, right = config.get(first), config.get(second)
    if left is not None and right is not None:
        raise InvalidConfiguration(f"Specify only one of {first} or {second}")
    return left if left is not None else right


def _text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InvalidConfiguration(f"{name} must be a non-empty string")
    return value.strip()


def _optional_text(value: Any, name: str) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return _text(value, name)


def _path_part(value: Any, name: str) -> str:
    result = _text(value, name)
    if result in {".", ".."} or "/" in result or "\\" in result or "?" in result or "#" in result:
        raise InvalidConfiguration(f"{name} must be a single path segment")
    return result


def _names(value: Any, name: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise InvalidConfiguration(f"{name} must be a non-empty array of strings")
    return tuple(dict.fromkeys(_text(item, name) for item in value))


def _provider_url(value: Any, kind: IntegrationKind) -> str:
    url = _text(value, "base_url")
    parsed = urlsplit(url)
    _validate_https_url(parsed, url)
    host = (parsed.hostname or "").lower().rstrip(".")
    allowed = (kind == "jira" and host.endswith(".atlassian.net")) or (
        kind == "azure_devops"
        and (host == "dev.azure.com" or host.endswith(".visualstudio.com"))
    )
    if not allowed or parsed.query:
        raise InvalidConfiguration(f"Invalid {kind} service URL")
    return url.rstrip("/")


def _webhook_url(value: Any) -> str:
    url = _text(value, "url")
    parsed = urlsplit(url)
    _validate_https_url(parsed, url, allow_local_http=True)
    try:
        host = (parsed.hostname or "").rstrip(".")
        ipaddress.ip_address(host)
    except ValueError:
        host = parsed.hostname or ""
    if not host:
        raise InvalidConfiguration("url must include a hostname")
    return url


def local_loopback_http_enabled(parsed: SplitResult) -> bool:
    if os.environ.get(ALLOW_LOCAL_WEBHOOKS_ENV) != "1" or parsed.scheme.lower() != "http":
        return False
    try:
        return ipaddress.ip_address(parsed.hostname or "").is_loopback
    except ValueError:
        return False


def _validate_https_url(
    parsed: Any, raw_url: str, *, allow_local_http: bool = False
) -> None:
    try:
        local_http = allow_local_http and local_loopback_http_enabled(parsed)
        invalid = (
            (parsed.scheme.lower() != "https" and not local_http)
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or bool(parsed.fragment)
            or "#" in raw_url
            or (parsed.port not in {None, 443} and not local_http)
        )
    except ValueError:
        invalid = True
    if invalid:
        raise InvalidConfiguration(
            "URLs must use HTTPS without credentials, fragments, or custom ports"
        )
