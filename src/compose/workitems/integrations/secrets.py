"""Server-process-only resolution of project integration credentials."""

from __future__ import annotations

import os

from compose.workitems.integrations.config import IntegrationError, validate_secret_env


class SecretUnavailable(IntegrationError):
    """A configured environment-variable secret is invalid or unavailable."""


def resolve_secret(secret_env: str | None, *, required: bool) -> str | None:
    """Resolve an environment variable without returning its name or value to callers."""
    try:
        validate_secret_env(secret_env)
    except IntegrationError:
        raise SecretUnavailable("Integration secret environment variable is invalid") from None
    if secret_env is None:
        if required:
            raise SecretUnavailable("Integration secret is required")
        return None
    value = os.environ.get(secret_env)
    if not value:
        if required:
            raise SecretUnavailable(
                f"Integration requires environment variable {secret_env}"
            ) from None
        return None
    return value
