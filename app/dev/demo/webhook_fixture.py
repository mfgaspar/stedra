"""A deterministic local REST endpoint for the development demo's webhook provider."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEMO_WEBHOOK_HOST = "127.0.0.1"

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
