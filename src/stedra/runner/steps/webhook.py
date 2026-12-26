"""Outgoing JSON webhooks for workflow steps."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

import httpx

from stedra.core.config import secure_outbound_url
from stedra.core.models import StepExec
from stedra.runner.context import Scope
from stedra.runner.steps.base import Outcome
from stedra.workflows.schema import WebhookStep

if TYPE_CHECKING:
    from stedra.runner.runner import RunContext

REQUEST_TIMEOUT_SECONDS = 10


async def execute(rc: RunContext, step: WebhookStep, row: StepExec, scope: Scope) -> Outcome:
    rc.record_action(
        row.id, None, kind="tool_call", tool_name="webhook", input_summary="POST webhook"
    )

    def failed(reason: str, status_code: int | None = None) -> Outcome:
        rc.record_action(
            row.id,
            None,
            kind="tool_result",
            tool_name="webhook",
            result_summary=reason,
            is_error=True,
        )
        return Outcome.failed(
            reason, **({"status_code": status_code} if status_code is not None else {})
        )

    try:
        url = secure_outbound_url(rc.render_text(step.url, scope))
    except ValueError:
        return failed(
            "webhook URL must use HTTPS (or loopback HTTP) without credentials or fragments"
        )

    def render(value: Any) -> Any:
        if isinstance(value, str):
            return rc.render(value, scope)
        if isinstance(value, list):
            return [render(item) for item in value]
        if isinstance(value, dict):
            return {key: render(item) for key, item in value.items()}
        return value

    try:
        body = json.dumps(render(step.payload), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        return failed("webhook payload must contain valid JSON values")

    headers = {"Content-Type": "application/json"}
    if step.token_env:
        hosts = rc.runner.config.credentials.webhook_tokens.get(step.token_env, [])
        host = (urlsplit(url).hostname or "").lower()
        if host not in {allowed.lower() for allowed in hosts}:
            return failed(
                f"{step.token_env} may not be sent to {host}: an operator must list it with that"
                " host under credentials.webhook_tokens in the Stedra config"
            )
        token = os.environ.get(step.token_env)
        if not token:
            return failed(f"webhook requires environment variable {step.token_env}")
        headers["Authorization"] = f"Bearer {token}"

    try:
        async with (
            httpx.AsyncClient(
                follow_redirects=False, timeout=step.timeout or REQUEST_TIMEOUT_SECONDS
            ) as client,
            client.stream("POST", url, content=body, headers=headers) as response,
        ):
            status_code = response.status_code
    except httpx.HTTPError as exc:
        return failed(f"webhook request failed ({type(exc).__name__})")

    if not 200 <= status_code < 300:
        return failed(f"webhook returned HTTP {status_code}", status_code)
    rc.record_action(
        row.id,
        None,
        kind="tool_result",
        tool_name="webhook",
        result_summary=f"HTTP {status_code}",
    )
    return Outcome.ok(status_code=status_code)
