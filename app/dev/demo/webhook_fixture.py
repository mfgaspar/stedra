"""A deterministic local REST endpoint for the development demo's webhook provider."""

from __future__ import annotations

import json
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import httpx

from compose.workitems.integrations.config import IntegrationError, IntegrationKind

DEMO_WEBHOOK_HOST = "127.0.0.1"
DEMO_PLANNING_API_URL = "https://planning.example.test/api/issues"

RequestJson = Callable[..., tuple[Any, httpx.Headers]]

_ISSUES = {
    "issues": [
        {
            "key": "PLN-1",
            "summary": "Add CSV export",
            "kind": "feature",
            "description": "Allow finance to export invoices as CSV.",
            "html_url": "https://planning.example.test/issues/PLN-1",
        },
        {
            "key": "PLN-2",
            "summary": "Fix duplicate invoice",
            "kind": "bug",
            "description": "Avoid creating a second invoice for a retried payment.",
            "html_url": "https://planning.example.test/issues/PLN-2",
        },
    ]
}


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path != "/api/issues":
            self.send_error(404)
            return
        body = json.dumps(_ISSUES).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        self.send_error(405)

    def log_message(self, format: str, *args: object) -> None:
        return


class _FixtureServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def create_fixture_server(host: str = DEMO_WEBHOOK_HOST, port: int = 0) -> ThreadingHTTPServer:
    """Create the local fixture server, binding its address immediately."""
    return _FixtureServer((host, port), _Handler)


def demo_fixture_request_json(
    original: RequestJson,
    fixture_url: str,
    fixture_base_url: str,
) -> RequestJson:
    """Route only the demo's fixed HTTPS fixture URL to its local HTTP fixture."""

    def request_json(
        method: str,
        url: str,
        *,
        kind: IntegrationKind,
        headers: dict[str, str],
        json_body: Any = None,
    ) -> tuple[Any, httpx.Headers]:
        if url != fixture_url:
            return original(method, url, kind=kind, headers=headers, json_body=json_body)
        if method != "GET" or kind != "webhook" or json_body is not None:
            raise IntegrationError("The demo Planning API fixture supports GET only")
        try:
            with httpx.Client(
                timeout=10,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = client.get(
                    f"{fixture_base_url.rstrip('/')}/api/issues",
                    headers=headers,
                )
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError):
            raise IntegrationError("The demo Planning API fixture request failed") from None
        return payload, response.headers

    return request_json
