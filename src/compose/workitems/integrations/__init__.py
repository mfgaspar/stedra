"""Safe live-read adapters for project-owned backlog integrations."""

from __future__ import annotations

from typing import Any

from compose.access.models import RepoIntegration
from compose.workitems.integrations.azure_devops import fetch as _fetch_azure
from compose.workitems.integrations.azure_devops import test_connection as _test_azure
from compose.workitems.integrations.config import (
    IntegrationError,
    IntegrationKind,
    InvalidConfiguration,
    ProviderConfig,
    parse_config,
)
from compose.workitems.integrations.github import fetch as _fetch_github
from compose.workitems.integrations.github import test_connection as _test_github
from compose.workitems.integrations.jira import fetch as _fetch_jira
from compose.workitems.integrations.jira import test_connection as _test_jira
from compose.workitems.integrations.secrets import SecretUnavailable, resolve_secret

__all__ = [
    "IntegrationError",
    "IntegrationKind",
    "InvalidConfiguration",
    "ProviderConfig",
    "SecretUnavailable",
    "fetch_backlog",
    "parse_config",
    "resolve_secret",
    "test_connection",
]


def fetch_backlog(integration: RepoIntegration, repo_name: str) -> dict[str, Any]:
    """Fetch normalized, secret-free backlog items from one stored connection."""
    if integration.kind == "jira":
        return _fetch_jira(integration, repo_name)
    if integration.kind == "azure_devops":
        return _fetch_azure(integration, repo_name)
    if integration.kind == "github":
        return _fetch_github(integration, repo_name)
    if integration.kind == "webhook":
        from compose.workitems.backlog_hooks import fetch_integration

        return fetch_integration(integration, repo_name)
    raise InvalidConfiguration(f"Unsupported integration kind: {integration.kind}")


def test_connection(integration: RepoIntegration) -> None:
    """Validate provider authentication and read access without importing items."""
    if integration.kind == "jira":
        _test_jira(integration)
        return
    if integration.kind == "azure_devops":
        _test_azure(integration)
        return
    if integration.kind == "github":
        _test_github(integration)
        return
    if integration.kind == "webhook":
        from compose.workitems.backlog_hooks import test_integration_connection

        test_integration_connection(integration)
        return
    raise InvalidConfiguration(f"Unsupported integration kind: {integration.kind}")
