"""Safe live-read adapters for project-owned backlog integrations."""

from __future__ import annotations

from typing import Any

from stedra.access.models import RepoIntegration
from stedra.workitems.integrations.access import IntegrationAccess, access_for
from stedra.workitems.integrations.azure_devops import fetch as _fetch_azure
from stedra.workitems.integrations.azure_devops import test_connection as _test_azure
from stedra.workitems.integrations.config import (
    IntegrationError,
    IntegrationKind,
    InvalidConfiguration,
    ProviderConfig,
    parse_config,
)
from stedra.workitems.integrations.github import fetch as _fetch_github
from stedra.workitems.integrations.github import test_connection as _test_github
from stedra.workitems.integrations.jira import fetch as _fetch_jira
from stedra.workitems.integrations.jira import test_connection as _test_jira
from stedra.workitems.integrations.secrets import SecretUnavailable, resolve_secret

__all__ = [
    "IntegrationAccess",
    "IntegrationError",
    "IntegrationKind",
    "InvalidConfiguration",
    "ProviderConfig",
    "SecretUnavailable",
    "access_for",
    "fetch_backlog",
    "parse_config",
    "resolve_secret",
    "test_connection",
]


def fetch_backlog(
    integration: RepoIntegration, repo_name: str, access: IntegrationAccess
) -> dict[str, Any]:
    """Fetch normalized, secret-free backlog items from one stored connection."""
    access.check_secret(integration.secret_env)
    cli = access.allows_cli(integration)
    if integration.kind == "jira":
        return _fetch_jira(integration, repo_name, cli=cli)
    if integration.kind == "azure_devops":
        return _fetch_azure(integration, repo_name, cli=cli)
    if integration.kind == "github":
        return _fetch_github(integration, repo_name, cli=cli)
    if integration.kind == "webhook":
        from stedra.workitems.backlog_hooks import fetch_integration

        return fetch_integration(integration, repo_name)
    raise InvalidConfiguration(f"Unsupported integration kind: {integration.kind}")


def test_connection(integration: RepoIntegration, access: IntegrationAccess) -> None:
    """Validate provider authentication and read access without importing items."""
    access.check_secret(integration.secret_env)
    cli = access.allows_cli(integration)
    if integration.kind == "jira":
        _test_jira(integration, cli=cli)
        return
    if integration.kind == "azure_devops":
        _test_azure(integration, cli=cli)
        return
    if integration.kind == "github":
        _test_github(integration, cli=cli)
        return
    if integration.kind == "webhook":
        from stedra.workitems.backlog_hooks import test_integration_connection

        test_integration_connection(integration)
        return
    raise InvalidConfiguration(f"Unsupported integration kind: {integration.kind}")
