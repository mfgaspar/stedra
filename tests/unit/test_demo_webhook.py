from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import httpx
import pytest
import yaml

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
            },
            {
                "key": "PLN-2",
                "summary": "Fix duplicate invoice",
                "kind": "bug",
                "description": "Avoid creating a second invoice for a retried payment.",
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


def test_write_config_does_not_persist_a_webhook_port(tmp_path: Path) -> None:
    write_config(tmp_path)
    config = yaml.safe_load((tmp_path / "config.yml").read_text())

    assert "backlog_hooks" not in config["server"]
    assert "port" not in config["server"]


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

    match = re.search(r"compose demo server on http://127\.0\.0\.1:(\d+)", result.stdout)
    assert match, result.stdout
    assert int(match.group(1)) != 8765
    assert "Repos registered, no work items" in result.stdout
    assert "CancelledError" not in result.stderr
