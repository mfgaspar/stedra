# ruff: noqa: F811  (the imported fixtures are used as test arguments)
"""Sample data (backlogs, placeholder scores) only when the server is asked for it."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from compose.core.config import SAMPLE_DATA_ENV, load_config
from compose.core.home import Home
from tests.unit.test_api_access import ok
from tests.unit.test_api_work_items import (  # noqa: F401  (fixtures)
    BASE,
    NEW,
    admin,
    client,
    install,
    issuer,
    make_client,
    repo,
    status_of,
)


def test_off_by_default(client: TestClient, repo: str, admin: dict[str, str]) -> None:
    assert ok(client.get("/server"))["sample_data"] is False
    shown = ok(client.get("/repos/app/backlog", params={"provider": "jira"}, headers=admin))
    assert shown == {
        "provider": "jira", "connected": False, "board": "APP-ENG", "sample": False, "items": [],
    }  # fmt: skip
    body = {"provider": "jira", "source_keys": ["ENG-101"]}
    refused = client.post(f"{BASE}/import", json=body, headers=admin)
    assert refused.status_code == 409
    assert refused.json() == {"detail": "No backlog integration is connected"}
    assert ok(client.get(BASE, headers=admin)) == []
    ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    done = status_of(client, admin, "CB-1", "completed")
    assert "scores" not in done
    assert "scores" not in ok(client.get(BASE, headers=admin))[0]


def test_on_from_the_environment(
    make_client: Callable[[], TestClient],
    monkeypatch: pytest.MonkeyPatch,
    git_repo: Path,
    admin: dict[str, str],
    install: Callable[[str], None],
) -> None:
    monkeypatch.setenv(SAMPLE_DATA_ENV, "1")
    with make_client() as on:
        assert ok(on.get("/server"))["sample_data"] is True
        ok(on.post("/repos", json={"path": str(git_repo), "name": "app"}, headers=admin), 201)
        shown = ok(on.get("/repos/app/backlog", params={"provider": "jira"}, headers=admin))
        assert shown["sample"] is True and shown["connected"] is False and shown["items"]
        source = {item["source_key"]: item for item in shown["items"]}
        assert source["ENG-102"]["type"] == "feature"
        assert "Acceptance criteria:" in source["ENG-102"]["spec"]
        assert "pagination does not limit them" in source["ENG-102"]["spec"]
        assert source["ENG-105"]["type"] == "bug"
        assert source["ENG-105"]["spec"] == (
            "A failed payment webhook that is retried sends the receipt email twice."
        )

        body = {"provider": "jira", "source_keys": ["ENG-102", "ENG-105"]}
        imported = ok(on.post(f"{BASE}/import", json=body, headers=admin), 201)
        assert [(item["source_key"], item["spec"]) for item in imported] == [
            (key, source[key]["spec"]) for key in body["source_keys"]
        ]


def test_create_app_flag_overrides_the_config(
    home: Home, compose_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from compose.api.app import create_app

    monkeypatch.delenv(SAMPLE_DATA_ENV, raising=False)
    (compose_home / "config.yml").write_text("server: {sample_data: false}\n")
    with TestClient(create_app(home, sample_data=True)) as c:
        assert ok(c.get("/server"))["sample_data"] is True
    with TestClient(create_app(home)) as c:
        assert ok(c.get("/server"))["sample_data"] is False


@pytest.mark.parametrize(
    ("config", "env", "want"),
    [
        ("", None, False),
        ("server: {sample_data: true}\n", None, True),
        ("", "1", True),
        ("", "yes", True),
        ("server: {sample_data: true}\n", "0", False),
    ],
)
def test_config_and_environment(
    home: Home,
    compose_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    config: str,
    env: str | None,
    want: bool,
) -> None:
    (compose_home / "config.yml").write_text(config)
    if env is None:
        monkeypatch.delenv(SAMPLE_DATA_ENV, raising=False)
    else:
        monkeypatch.setenv(SAMPLE_DATA_ENV, env)
    assert load_config(home).server.sample_data is want
