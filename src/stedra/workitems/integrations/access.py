"""Which of the server's own credentials a project's integrations may use.

Project settings name a credential (``secret_env``) and what to read with it, but they are
edited by the project's Superuser, not by the server's operator. The operator's config
(``credentials.integrations``) says which are the project's to name.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

from stedra.access.models import RepoIntegration
from stedra.core.config import Config, is_shared
from stedra.workitems.integrations.config import (
    AzureDevOpsConfig,
    GitHubConfig,
    IntegrationError,
    IntegrationKind,
    JiraConfig,
    parse_config,
)


@dataclass(frozen=True)
class IntegrationAccess:
    project: str
    restricted: bool  # False: a single-user server, where every project is the operator's
    secrets: frozenset[str] = frozenset()
    cli_targets: frozenset[str] = frozenset()  # casefolded

    def check_secret(self, secret_env: str | None) -> None:
        if self.restricted and secret_env is not None and secret_env not in self.secrets:
            raise IntegrationError(
                f"{secret_env} is not available to this project: an operator must list it under"
                f" credentials.integrations.{self.project}.secrets in the Stedra config"
            )

    def allows_cli(self, integration: RepoIntegration) -> bool:
        """Whether the server's own provider CLI sign-in may read what it points at."""
        if not self.restricted:
            return True
        target = cli_target(integration)
        return target is not None and target.casefold() in self.cli_targets


def access_for(config: Config, project: str) -> IntegrationAccess:
    grant = config.credentials.integrations.get(project)
    return IntegrationAccess(
        project=project,
        restricted=is_shared(config),
        secrets=frozenset(grant.secrets if grant else ()),
        cli_targets=frozenset(target.casefold() for target in (grant.cli if grant else ())),
    )


def cli_target(integration: RepoIntegration) -> str | None:
    """What an integration reads, as ``credentials.integrations.<project>.cli`` lists it."""
    kind: IntegrationKind
    for kind in ("github", "azure_devops", "jira"):
        if integration.kind == kind:
            config = parse_config(kind, integration.config)
            if isinstance(config, GitHubConfig):
                return f"github:{config.owner}/{config.repo}"
            if isinstance(config, AzureDevOpsConfig):
                return f"azure_devops:{config.organization}/{config.project}"
            if isinstance(config, JiraConfig):
                return f"jira:{urlsplit(config.base_url).hostname}/{config.project_key}"
    return None
