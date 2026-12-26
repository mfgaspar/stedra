"""User configuration, loaded from ``$STEDRA_HOME/config.yml``."""

from __future__ import annotations

import ipaddress
import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
)

from stedra.core.home import Home

TOKEN_ENV = "STEDRA_API_TOKEN"
SAMPLE_DATA_ENV = "STEDRA_SAMPLE_DATA"
_TRUE = frozenset({"1", "true", "yes", "on"})
_HTTP_URL = TypeAdapter(AnyHttpUrl)


class ConfigError(Exception):
    """The config file exists but cannot be used."""


def secure_outbound_url(value: str) -> str:
    """Validate a server-side URL's scheme, credentials and fragment."""
    url = _HTTP_URL.validate_python(value)
    if url.username or url.password or url.fragment:
        raise ValueError("outbound URLs cannot contain credentials or fragments")
    if url.scheme != "https":
        host = (url.host or "").strip("[]").lower()
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = host == "localhost"
        if url.scheme != "http" or not loopback:
            raise ValueError("outbound URLs must use HTTPS, except for loopback HTTP URLs")
    return str(url)


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ServerConfig(_Section):
    name: str = "Stedra"  # what clients call this server (GET /server)
    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=1, le=65535)
    token: str | None = None
    cors_origins: list[str] = Field(default_factory=list)  # browser origins allowed to call
    # starting capacity (work item runs created or running at once); an Admin's
    # PUT /server/settings takes precedence once made
    capacity: int | None = Field(default=None, ge=1, le=50)
    # made-up test scores for completed items (sted serve --sample-data)
    sample_data: bool = False


class AuthConfig(_Section):
    # sign-in through an OpenID Connect issuer (Dex); without an issuer the server is open
    # (or guarded by server.token alone), as before
    issuer: str | None = None
    client_ids: list[str] = Field(default_factory=list)  # accepted token audiences
    public_client_id: str = "stedra-desktop"  # the client id GET /server tells clients
    admin_groups: list[str] = Field(default_factory=list)  # token groups that make an Admin
    groups_claim: str = "groups"


class IntegrationGrant(_Section):
    """What one project's backlog integrations may use of the server's own access."""

    secrets: list[str] = Field(default_factory=list)  # STEDRA_INTEGRATION_* variable names
    # what the server's signed-in gh, az and acli may read for the project:
    # github:OWNER/REPO, azure_devops:ORGANIZATION/PROJECT, jira:HOST/PROJECT_KEY
    cli: list[str] = Field(default_factory=list)


class CredentialsConfig(_Section):
    # server environment variables a webhook step may send as its Bearer token, each with
    # the hosts it may be sent to; a variable that isn't listed is refused
    webhook_tokens: dict[str, list[str]] = Field(default_factory=dict)
    # per project name. A server with sign-in or a token refuses what isn't listed; one
    # without either has a single user, whose integrations may use any
    integrations: dict[str, IntegrationGrant] = Field(default_factory=dict)


class LimitsConfig(_Section):
    # what a run may spend when its workflow sets no limits.max_cost_usd; null: no cap
    default_run_cost_usd: float | None = Field(default=50.0, gt=0)
    # the most a workflow's own limits.max_cost_usd can allow; null: any amount
    max_run_cost_usd: float | None = Field(default=200.0, gt=0)

    def run_cap(self, wanted: float | None) -> float | None:
        """The cap of a run whose workflow asks for ``wanted``."""
        caps = [wanted or self.default_run_cost_usd, self.max_run_cost_usd]
        return min((cap for cap in caps if cap is not None), default=None)


class DefaultsConfig(_Section):
    engine: str = "auto"
    model: str = "auto"
    workflow: str = "automated"  # what sted run starts when no workflow is named


class AgentDiscoveryConfig(_Section):
    refresh_interval_seconds: int = Field(default=300, gt=0)


class FeaturesConfig(_Section):
    # a completed feature run fast-forwards the default branch to the feature branch
    merge: bool = True


class NotificationsConfig(_Section):
    enabled: bool = True  # desktop notifications when a run waits for a person or ends


class TelemetryConfig(_Section):
    # export runs as OpenTelemetry traces and metrics (needs stedra[otel]); where they go
    # is set by the standard OTEL_EXPORTER_OTLP_* environment variables
    enabled: bool = False
    service_name: str = "stedra"


class Config(_Section):
    server: ServerConfig = Field(default_factory=ServerConfig)
    auth: AuthConfig = Field(default_factory=AuthConfig)
    defaults: DefaultsConfig = Field(default_factory=DefaultsConfig)
    credentials: CredentialsConfig = Field(default_factory=CredentialsConfig)
    limits: LimitsConfig = Field(default_factory=LimitsConfig)
    agent_discovery: AgentDiscoveryConfig = Field(default_factory=AgentDiscoveryConfig)
    features: FeaturesConfig = Field(default_factory=FeaturesConfig)
    notifications: NotificationsConfig = Field(default_factory=NotificationsConfig)
    telemetry: TelemetryConfig = Field(default_factory=TelemetryConfig)
    # default engine_options per engine, under the workflow's and step's own
    engines: dict[str, dict[str, Any]] = Field(default_factory=dict)


def is_shared(config: Config) -> bool:
    """Whether several people may use this server: it has sign-in or a token."""
    return bool(config.auth.issuer or config.server.token)


def _format_validation_error(path: Path, err: ValidationError) -> str:
    lines = [f"Invalid stedra config in {path}:"]
    for item in err.errors():
        where = ".".join(str(p) for p in item["loc"]) or "(root)"
        lines.append(f"  {where}: {item['msg']}")
    return "\n".join(lines)


def load_config(home: Home) -> Config:
    """Load the config file; a missing file means all defaults.

    ``STEDRA_API_TOKEN`` overrides ``server.token``; ``STEDRA_SAMPLE_DATA``, when set,
    ``server.sample_data`` (``1``, ``true``, ``yes`` or ``on`` turn it on).
    """
    path = home.config_path
    data: object = {}
    if path.exists():
        try:
            data = yaml.safe_load(path.read_text()) or {}
        except yaml.YAMLError as exc:
            raise ConfigError(f"Cannot parse stedra config {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ConfigError(f"Invalid stedra config in {path}: top level must be a mapping")
        server = data.get("server")
        if isinstance(server, dict) and "backlog_hooks" in server:
            raise ConfigError(
                f"Invalid stedra config in {path}: server.backlog_hooks is no longer supported; "
                "recreate connections in project settings."
            )
    try:
        config = Config.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(_format_validation_error(path, exc)) from exc
    token = os.environ.get(TOKEN_ENV)
    if token:
        config.server.token = token
    sample = os.environ.get(SAMPLE_DATA_ENV)
    if sample is not None:
        config.server.sample_data = sample.strip().lower() in _TRUE
    return config
