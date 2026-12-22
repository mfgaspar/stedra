"""Bounded access to provider CLI authentication on the Compose server."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from compose.workitems.integrations.config import IntegrationError, IntegrationKind

CLI_TIMEOUT_SECONDS = 10
MAX_CLI_OUTPUT_BYTES = 5 * 1024 * 1024
AZURE_DEVOPS_RESOURCE = "499b84ac-1321-427f-aa17-267ca6975798"

_CLI_NAMES: dict[IntegrationKind, str] = {
    "jira": "acli",
    "azure_devops": "az",
    "github": "gh",
    "webhook": "",
}


@dataclass(frozen=True)
class _CommandResult:
    returncode: int
    stdout: str


def provider_cli_available(kind: IntegrationKind) -> bool:
    """Whether the provider CLI is installed for this server process."""
    executable = _CLI_NAMES[kind]
    return bool(executable and shutil.which(executable))


def search_github(
    owner: str,
    repo: str,
    state: str,
    *,
    limit: int,
) -> list[dict[str, Any]] | None:
    """Search GitHub Issues with the authenticated CLI, if available."""
    status = _run_cli("gh", "auth", "status", "--hostname", "github.com")
    if status is None or status.returncode != 0:
        return None
    result = _run_cli(
        "gh",
        "issue",
        "list",
        "--repo",
        f"{owner}/{repo}",
        "--state",
        state,
        "--limit",
        str(limit),
        "--json",
        "number,title,body,labels,url",
    )
    if result is None:
        return None
    if result.returncode != 0:
        raise IntegrationError("github CLI issue search failed")
    return _issue_list(result.stdout, "github")


def resolve_azure_devops_token() -> str | None:
    result = _run_cli(
        "az",
        "account",
        "get-access-token",
        "--resource",
        AZURE_DEVOPS_RESOURCE,
        "--query",
        "accessToken",
        "-o",
        "tsv",
    )
    if result is None or result.returncode != 0:
        return None
    return _token(result.stdout)


def jira_cli_authenticated(site: str) -> bool:
    result = _run_cli("acli", "jira", "auth", "status")
    if result is None or result.returncode != 0:
        return False
    host = (urlsplit(site).hostname or "").casefold().rstrip(".")
    reported_hosts = re.findall(
        r"(?<![A-Za-z0-9.-])([A-Za-z0-9.-]+\.atlassian\.net)(?![A-Za-z0-9.-])",
        result.stdout,
        flags=re.IGNORECASE,
    )
    return bool(host and host in {value.casefold().rstrip(".") for value in reported_hosts})


def search_jira(site: str, jql: str, *, limit: int) -> list[dict[str, Any]] | None:
    """Search with a matching authenticated Atlassian CLI site, if available."""
    if not jira_cli_authenticated(site):
        return None
    result = _run_cli(
        "acli",
        "jira",
        "workitem",
        "search",
        "--jql",
        jql,
        "--fields",
        "key,summary,description,issuetype",
        "--limit",
        str(limit),
        "--paginate",
        "--json",
    )
    if result is None:
        return None
    if result.returncode != 0:
        raise IntegrationError("jira CLI search failed")
    return _issue_list(result.stdout, "jira")


def _issue_list(output: str, kind: str) -> list[dict[str, Any]]:
    try:
        payload = json.loads(output)
    except json.JSONDecodeError:
        raise IntegrationError(f"{kind} CLI returned invalid JSON") from None
    if not isinstance(payload, list) or any(not isinstance(item, dict) for item in payload):
        raise IntegrationError(f"{kind} CLI returned an invalid issue collection")
    return payload


def _token(output: str) -> str | None:
    token = output.strip()
    return token or None


def _run_cli(*argv: str) -> _CommandResult | None:
    executable = shutil.which(argv[0])
    if executable is None:
        return None
    command = [executable, *argv[1:]]
    try:
        result = subprocess.run(
            command,
            env=_cli_environment(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=CLI_TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError:
        return None
    except subprocess.TimeoutExpired:
        raise IntegrationError(f"{argv[0]} CLI command timed out") from None
    except OSError as exc:
        raise IntegrationError(
            f"{argv[0]} CLI could not be started ({type(exc).__name__})"
        ) from None
    if len(result.stdout.encode("utf-8")) > MAX_CLI_OUTPUT_BYTES:
        raise IntegrationError(f"{argv[0]} CLI output exceeds the size limit")
    return _CommandResult(returncode=result.returncode, stdout=result.stdout)


def _cli_environment() -> dict[str, str]:
    allowed = (
        "PATH",
        "HOME",
        "XDG_CONFIG_HOME",
        "GH_CONFIG_DIR",
        "AZURE_CONFIG_DIR",
        "TMPDIR",
        "LANG",
        "LC_ALL",
    )
    return {
        key: value
        for key in allowed
        if (value := os.environ.get(key)) is not None
    }
