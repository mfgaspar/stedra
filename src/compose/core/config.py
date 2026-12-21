"""User configuration, loaded from ``$COMPOSE_HOME/config.yml``."""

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
    field_validator,
    model_validator,
)

from compose.core.home import Home

TOKEN_ENV = "COMPOSE_API_TOKEN"
SAMPLE_DATA_ENV = "COMPOSE_SAMPLE_DATA"
_TRUE = frozenset({"1", "true", "yes", "on"})


class ConfigError(Exception):
    """The config file exists but cannot be used."""


def secure_outbound_url(value: str) -> str:
    """Validate a server-side URL's scheme, credentials and fragment."""
    url = TypeAdapter(AnyHttpUrl).validate_python(value)
    if url.username or url.password or url.fragment:
        raise ValueError("outbound URLs cannot contain credentials or fragments")
    if url.scheme != "https":
        host = url.host.strip("[]").lower()
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = host == "localhost"
        if url.scheme != "http" or not loopback:
            raise ValueError("outbound URLs must use HTTPS, except for loopback HTTP URLs")
    return str(url)


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BacklogHook(_Section):
    """A trusted server-side REST endpoint that returns normalized backlog issues."""

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(min_length=1)
    url: AnyHttpUrl
    token_env: str | None = None
    items_path: str = "items"
    fields: dict[str, str] = Field(
        default_factory=lambda: {
            "source_key": "id",
            "title": "title",
            "type": "type",
            "spec": "description",
        }
    )

    @field_validator("url")
    @classmethod
    def secure_url(cls, value: AnyHttpUrl) -> AnyHttpUrl:
        secure_outbound_url(str(value))
        return value

    @model_validator(mode="after")
    def validate_mapping(self) -> BacklogHook:
        required = {"source_key", "title", "type", "spec"}
        missing = sorted(required - self.fields.keys())
        unsupported = sorted(self.fields.keys() - required - {"engine", "source_url"})
        empty_paths = sorted(key for key, path in self.fields.items() if not path.strip())
        if missing or unsupported or empty_paths or not self.items_path.strip():
            raise ValueError(
                "backlog hook fields must map source_key, title, type and spec to JSON paths"
            )
        return self


class ServerConfig(_Section):
    name: str = "compose"  # what clients call this server (GET /server)
    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=1, le=65535)
    token: str | None = None
    cors_origins: list[str] = Field(default_factory=list)  # browser origins allowed to call
    # starting capacity (work item runs created or running at once); an Admin's
    # PUT /server/settings takes precedence once made
    capacity: int | None = Field(default=None, ge=1, le=50)
    # made-up backlogs and quality scores for trying the import flow (compose serve --sample-data)
    sample_data: bool = False
    backlog_hooks: list[BacklogHook] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_backlog_hooks(self) -> ServerConfig:
        ids = [hook.id for hook in self.backlog_hooks]
        if len(ids) != len(set(ids)):
            raise ValueError("backlog_hooks ids must be unique")
        collisions = sorted({"jira", "azure_devops", "github"}.intersection(ids))
        if collisions:
            names = ", ".join(collisions)
            raise ValueError(f"backlog_hooks ids cannot use reserved names: {names}")
        return self


class AuthConfig(_Section):
    # sign-in through an OpenID Connect issuer (Dex); without an issuer the server is open
    # (or guarded by server.token alone), as before
    issuer: str | None = None
    client_ids: list[str] = Field(default_factory=list)  # accepted token audiences
    public_client_id: str = "compose-desktop"  # the client id GET /server tells clients
    admin_groups: list[str] = Field(default_factory=list)  # token groups that make an Admin
    groups_claim: str = "groups"


class DefaultsConfig(_Section):
    engine: str = "claude"
    model: str | None = None
    workflow: str = "automated"  # what compose run starts when no workflow is named


class FeaturesConfig(_Section):
    # a completed feature run fast-forwards the default branch to the feature branch
    merge: bool = True


class NotificationsConfig(_Section):
    enabled: bool = True  # desktop notifications when a run waits for a person or ends


class TelemetryConfig(_Section):
    # export runs as OpenTelemetry traces and metrics (needs compose-sdd[otel]); where they go
    # is set by the standard OTEL_EXPORTER_OTLP_* environment variables
    enabled: bool = False
    service_name: str = "compose"


class Config(_Section):
    server: ServerConfig = Field(default_factory=ServerConfig)
    auth: AuthConfig = Field(default_factory=AuthConfig)
    defaults: DefaultsConfig = Field(default_factory=DefaultsConfig)
    features: FeaturesConfig = Field(default_factory=FeaturesConfig)
    notifications: NotificationsConfig = Field(default_factory=NotificationsConfig)
    telemetry: TelemetryConfig = Field(default_factory=TelemetryConfig)
    # default engine_options per engine, under the workflow's and step's own
    engines: dict[str, dict[str, Any]] = Field(default_factory=dict)


def _format_validation_error(path: Path, err: ValidationError) -> str:
    lines = [f"Invalid compose config in {path}:"]
    for item in err.errors():
        where = ".".join(str(p) for p in item["loc"]) or "(root)"
        lines.append(f"  {where}: {item['msg']}")
    return "\n".join(lines)


def load_config(home: Home) -> Config:
    """Load the config file; a missing file means all defaults.

    ``COMPOSE_API_TOKEN`` overrides ``server.token``; ``COMPOSE_SAMPLE_DATA``, when set,
    ``server.sample_data`` (``1``, ``true``, ``yes`` or ``on`` turn it on).
    """
    path = home.config_path
    data: object = {}
    if path.exists():
        try:
            data = yaml.safe_load(path.read_text()) or {}
        except yaml.YAMLError as exc:
            raise ConfigError(f"Cannot parse compose config {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ConfigError(f"Invalid compose config in {path}: top level must be a mapping")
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
