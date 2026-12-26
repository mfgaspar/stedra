from __future__ import annotations

import re
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import httpx
import pytest
import yaml

from app.dev.demo.base import BILLING
from app.dev.demo.repos import write_config
from app.dev.demo.webhook_fixture import create_fixture_server


@contextmanager
def running_fixture(port: int = 0) -> Iterator[ThreadingHTTPServer]:
    server = create_fixture_server(port=port)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_demo_webhook_fixture_serves_static_issues() -> None:
    with running_fixture() as server:
        response = httpx.get(f"http://127.0.0.1:{server.server_port}/api/issues")

    assert response.status_code == 200
    assert response.json() == {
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


def test_demo_webhook_fixture_rejects_unknown_paths_and_methods() -> None:
    with running_fixture() as server:
        url = f"http://127.0.0.1:{server.server_port}"
        unknown_path = httpx.get(f"{url}/unknown")
        unsupported_method = httpx.post(f"{url}/api/issues")

    assert unknown_path.status_code == 404
    assert unsupported_method.status_code == 405


def test_demo_webhook_fixture_rejects_an_occupied_port() -> None:
    server = create_fixture_server(port=0)
    try:
        with pytest.raises(OSError):
            create_fixture_server(port=server.server_port)
    finally:
        server.server_close()


def test_demo_fixture_transport_does_not_allow_local_urls_in_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "app" / "dev"))
    from demo.webhook_fixture import (
        DEMO_PLANNING_API_URL,
        demo_fixture_request_json,
    )

    from stedra.access.models import RepoIntegration
    from stedra.workitems.integrations import IntegrationAccess, IntegrationError, fetch_backlog
    from stedra.workitems.integrations import http as integration_http

    original_request_json = integration_http.request_json
    with running_fixture() as server:
        fixture_base_url = f"http://127.0.0.1:{server.server_port}"
        monkeypatch.setattr(
            integration_http,
            "request_json",
            demo_fixture_request_json(
                original_request_json,
                DEMO_PLANNING_API_URL,
                fixture_base_url,
            ),
        )
        integration = RepoIntegration(
            repo_id="demo-project",
            kind="webhook",
            name="Planning API",
            config={
                "url": DEMO_PLANNING_API_URL,
                "items_path": "issues",
                "fields": {
                    "source_key": "key",
                    "title": "summary",
                    "type": "kind",
                    "spec": "description",
                    "source_url": "html_url",
                },
            },
        )

        access = IntegrationAccess("billing-engine-v2", restricted=False)
        result = fetch_backlog(integration, "billing-engine-v2", access)
        assert [item["source_key"] for item in result["items"]] == ["PLN-1", "PLN-2"]
        with pytest.raises(IntegrationError, match="must use HTTPS"):
            integration_http.request_json(
                "GET",
                f"{fixture_base_url}/api/issues",
                kind="webhook",
                headers={},
            )


def test_write_config_does_not_persist_a_webhook_port(tmp_path: Path) -> None:
    write_config(tmp_path)
    config = yaml.safe_load((tmp_path / "config.yml").read_text())

    assert "backlog_hooks" not in config["server"]
    assert "port" not in config["server"]


def test_seeder_creates_the_planning_api_as_a_project_integration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "app" / "dev"))
    from demo.seed import Seeder

    calls: list[tuple[str, str, dict[str, object]]] = []

    def call(self: Seeder, method: str, path: str, **kwargs: object) -> object:
        calls.append((method, path, kwargs))
        return [] if method == "GET" and path.endswith("/integrations") else None

    monkeypatch.setattr(Seeder, "call", call)
    Seeder("http://127.0.0.1").setup({BILLING: tmp_path / BILLING})

    integration = next(
        kwargs["json"]
        for method, path, kwargs in calls
        if method == "POST" and path == f"/repos/{BILLING}/integrations"
    )
    assert integration == {
        "kind": "webhook",
        "name": "Planning API",
        "config": {
            "url": "https://planning.example.test/api/issues",
            "items_path": "issues",
            "fields": {
                "source_key": "key",
                "title": "summary",
                "type": "kind",
                "spec": "description",
                "source_url": "html_url",
            },
        },
    }


def test_seed_only_does_not_bind_the_normal_api_port(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [
            sys.executable, "-u", "app/dev/demo_server.py",
            "--home", str(tmp_path), "--seed-only", "--no-seed",
        ],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )

    match = re.search(r"Stedra demo server on http://127\.0\.0\.1:(\d+)", result.stdout)
    assert match, result.stdout
    assert int(match.group(1)) != 8765
    assert "Repos registered, no work items" in result.stdout
    assert "Planning API fixture" not in result.stdout
    assert "CancelledError" not in result.stderr

    from stedra.access import integrations
    from stedra.core.db import open_database
    from stedra.core.home import ensure_home
    from stedra.repos import registry
    from stedra.workitems.integrations import IntegrationAccess

    db = open_database(ensure_home(tmp_path))
    try:
        project = registry.get_repo(db, BILLING)
        connections = integrations.list_for_repo(db, project.id)
        assert len(connections) == 1
        assert connections[0].name == "Planning API"
        assert connections[0].kind == "webhook"
        assert connections[0].config["url"] == "https://planning.example.test/api/issues"
        access = IntegrationAccess(BILLING, restricted=False)
        assert integrations.is_complete(connections[0], access)
    finally:
        db.close()


def test_demo_server_reads_its_project_owned_planning_connection(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen(
        [
            sys.executable,
            "-u",
            "app/dev/demo_server.py",
            "--port",
            str(port),
            "--home",
            str(tmp_path),
            "--no-seed",
        ],
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 15
        connections = None
        while time.monotonic() < deadline:
            if process.poll() is not None:
                stdout, stderr = process.communicate()
                pytest.fail(f"demo server exited early:\n{stdout}\n{stderr}")
            try:
                response = httpx.get(f"{base}/repos/{BILLING}/integrations", timeout=0.2)
                if response.status_code == 200:
                    connections = response.json()
                    if connections:
                        break
            except httpx.HTTPError:
                pass
            time.sleep(0.05)
        assert connections and len(connections) == 1
        assert connections[0]["name"] == "Planning API"
        backlog = httpx.get(
            f"{base}/repos/{BILLING}/backlog",
            params={"provider": connections[0]["id"]},
            timeout=5,
        )
        assert backlog.status_code == 200, backlog.text
        assert [item["source_key"] for item in backlog.json()["items"]] == ["PLN-1", "PLN-2"]
    finally:
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
        try:
            stdout, stderr = process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate()
    assert "Planning API fixture on" in stdout
    assert "CancelledError" not in stderr
