"""Backlog providers currently available from server configuration."""

from compose.core.config import Config
from compose.workitems import samples


def available_provider_ids(config: Config) -> set[str]:
    """Return provisioned hooks and sample providers when sample mode is enabled."""
    provider_ids = {hook.id for hook in config.server.backlog_hooks}
    if config.server.sample_data:
        provider_ids.update(samples.PROVIDERS)
    return provider_ids
