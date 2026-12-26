# ruff: noqa: F811

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from stedra.access import audit
from stedra.access import integrations as repo_integrations
from stedra.access.models import RepoIntegration
from stedra.api import routes_integrations
from stedra.core import store
from stedra.core.models import Repo
from stedra.workitems.integrations import IntegrationAccess
from stedra.workitems.integrations.config import IntegrationError
from tests.unit.oidc_helpers import FakeIssuer
from tests.unit.test_api_access import db_of, grant, ok
from tests.unit.test_api_work_items import (  # noqa: F401  (fixtures)
    admin,
    client,
    install,
    issuer,
    make_client,
    repo,
)

GITHUB_CONFIG = {"owner": "acme", "repo": "app"}
OPEN = IntegrationAccess(project="app", restricted=False)


def test_integration_crud_is_superuser_only_and_never_returns_secret_values(
    client: TestClient,
    repo: str,
    issuer: FakeIssuer,
    admin: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    member = grant(client, issuer, admin, "integration-member", "member")
    monkeypatch.setenv("STEDRA_INTEGRATION_GH_TOKEN", "very-secret-token")
    body = {
        "kind": "github",
        "name": "Planning",
        "config": GITHUB_CONFIG,
        "secret_env": "STEDRA_INTEGRATION_GH_TOKEN",
    }

    assert client.get(f"/repos/{repo}/integrations", headers=member).status_code == 403
    assert client.post(
        f"/repos/{repo}/integrations", json=body, headers=member
    ).status_code == 403

    created = ok(client.post(f"/repos/{repo}/integrations", json=body, headers=admin), 201)
    integration_id = created["id"]
    assert created == {"id": integration_id}
    assert client.post(
        f"/repos/{repo}/integrations/{integration_id}/test", headers=member
    ).status_code == 403
    shown = ok(client.get(f"/repos/{repo}/integrations", headers=admin))
    assert shown == [
        {
            "id": integration_id,
            "kind": "github",
            "name": "Planning",
            "config": GITHUB_CONFIG,
            "secret_env": "STEDRA_INTEGRATION_GH_TOKEN",
            "complete": True,
        }
    ]
    assert "very-secret-token" not in repr(created)
    assert "very-secret-token" not in repr(shown)

    changed = {
        "kind": "github",
        "name": "Planning v2",
        "config": {"owner": "acme", "repo": "next"},
        "secret_env": "STEDRA_INTEGRATION_GH_TOKEN",
    }
    assert client.put(
        f"/repos/{repo}/integrations/{integration_id}", json=changed, headers=member
    ).status_code == 403
    assert client.delete(
        f"/repos/{repo}/integrations/{integration_id}", headers=member
    ).status_code == 403
    ok(client.put(f"/repos/{repo}/integrations/{integration_id}", json=changed, headers=admin))
    updated = ok(client.get(f"/repos/{repo}/integrations", headers=admin))
    assert updated[0]["name"] == "Planning v2"
    assert updated[0]["config"] == changed["config"]
    assert client.delete(
        f"/repos/{repo}/integrations/{integration_id}", headers=admin
    ).status_code == 204
    assert ok(client.get(f"/repos/{repo}/integrations", headers=admin)) == []


def test_integration_configuration_and_secret_reference_are_validated(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    invalid_config = client.post(
        f"/repos/{repo}/integrations",
        json={
            "kind": "github",
            "name": "Planning",
            "config": {"owner": "../acme", "repo": "app"},
        },
        headers=admin,
    )
    invalid_secret_ref = client.post(
        f"/repos/{repo}/integrations",
        json={
            "kind": "github",
            "name": "Planning",
            "config": GITHUB_CONFIG,
            "secret_env": "GH-TOKEN",
        },
        headers=admin,
    )
    secret_value = client.post(
        f"/repos/{repo}/integrations",
        json={
            "kind": "github",
            "name": "Planning",
            "config": {"owner": "acme", "repo": "app", "token": "payload-secret"},
        },
        headers=admin,
    )

    assert invalid_config.status_code == 422
    assert invalid_secret_ref.status_code == 422
    assert secret_value.status_code == 422
    assert "payload-secret" not in secret_value.text


@pytest.mark.parametrize(
    ("kind", "config"),
    [
        (
            "jira",
            {
                "base_url": "https://acme.atlassian.net",
                "project_key": "APP",
                "account_email": "bot@example.com",
            },
        ),
        ("azure_devops", {"organization": "acme", "project": "app"}),
        ("github", GITHUB_CONFIG),
        ("webhook", {"url": "https://planning.example.com/items"}),
    ],
)
def test_secret_env_prefix_is_enforced_on_create_and_update(
    client: TestClient,
    repo: str,
    admin: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    config: dict[str, str],
) -> None:
    unrelated_secret = "server-secret-that-must-not-be-returned"
    monkeypatch.setenv("STEDRA_API_TOKEN", unrelated_secret)
    safe_body = {
        "kind": kind,
        "name": "Planning",
        "config": config,
        "secret_env": "STEDRA_INTEGRATION_MISSING",
    }
    created = ok(
        client.post(f"/repos/{repo}/integrations", json=safe_body, headers=admin),
        201,
    )
    unsafe_body = {**safe_body, "secret_env": "STEDRA_API_TOKEN"}
    legacy_body = {**safe_body, "secret_env": "STEDRA_INTEGRATION_MISSING"}

    rejected_create = client.post(f"/repos/{repo}/integrations", json=unsafe_body, headers=admin)
    rejected_update = client.put(
        f"/repos/{repo}/integrations/{created['id']}",
        json=unsafe_body,
        headers=admin,
    )
    rejected_legacy_create = client.post(
        f"/repos/{repo}/integrations",
        json=legacy_body,
        headers=admin,
    )
    rejected_legacy_update = client.put(
        f"/repos/{repo}/integrations/{created['id']}",
        json=legacy_body,
        headers=admin,
    )

    for response in (
        rejected_create,
        rejected_update,
        rejected_legacy_create,
        rejected_legacy_update,
    ):
        assert response.status_code == 422
        assert "STEDRA_INTEGRATION_" in response.text
        assert "STEDRA_API_TOKEN" not in response.text
        assert unrelated_secret not in response.text


def test_foreign_project_integration_ids_are_not_accessible(
    client: TestClient,
    repo: str,
    admin: dict[str, str],
) -> None:
    db = db_of(client)
    own_project = store.select(db, Repo, "name = ?", (repo,))[0]
    foreign_project = Repo(id="foreign-project", name="foreign", path="/not/a/checkout")
    store.insert(db, foreign_project)
    foreign = RepoIntegration(
        repo_id=foreign_project.id,
        kind="github",
        name="Foreign",
        config=GITHUB_CONFIG,
    )
    repo_integrations.save(db, foreign)

    target = f"/repos/{repo}/integrations/{foreign.id}"
    assert client.put(
        target,
        json={"kind": "github", "name": "Changed", "config": GITHUB_CONFIG},
        headers=admin,
    ).status_code == 404
    assert client.delete(target, headers=admin).status_code == 404
    assert client.post(f"{target}/test", headers=admin).status_code == 404
    assert repo_integrations.get_for_repo(db, own_project.id, foreign.id) is None
    assert repo_integrations.get_for_repo(db, foreign_project.id, foreign.id) is not None


def test_missing_secret_env_omits_backlog_option_but_remains_manageable(
    client: TestClient,
    repo: str,
    admin: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(repo_integrations, "provider_cli_available", lambda _kind: False)
    monkeypatch.delenv("STEDRA_INTEGRATION_GH_TOKEN", raising=False)
    created = ok(
        client.post(
            f"/repos/{repo}/integrations",
            json={
                "kind": "github",
                "name": "Planning",
                "config": GITHUB_CONFIG,
                "secret_env": "STEDRA_INTEGRATION_GH_TOKEN",
            },
            headers=admin,
        ),
        201,
    )

    managed = ok(client.get(f"/repos/{repo}/integrations", headers=admin))
    assert managed[0]["id"] == created["id"]
    assert managed[0]["complete"] is False
    assert managed[0]["secret_env"] == "STEDRA_INTEGRATION_GH_TOKEN"
    assert ok(client.get(f"/repos/{repo}/backlog/providers", headers=admin)) == []


def test_participant_source_list_contains_all_complete_connections_only(
    client: TestClient,
    repo: str,
    issuer: FakeIssuer,
    admin: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(repo_integrations, "provider_cli_available", lambda _kind: False)
    member = grant(client, issuer, admin, "source-list-member", "member")
    monkeypatch.setenv("STEDRA_INTEGRATION_GH_TOKEN", "top-secret")
    monkeypatch.delenv("STEDRA_INTEGRATION_MISSING_TOKEN", raising=False)
    github = ok(
        client.post(
            f"/repos/{repo}/integrations",
            json={
                "kind": "github",
                "name": "GitHub",
                "config": GITHUB_CONFIG,
                "secret_env": "STEDRA_INTEGRATION_GH_TOKEN",
            },
            headers=admin,
        ),
        201,
    )
    webhook = ok(
        client.post(
            f"/repos/{repo}/integrations",
            json={
                "kind": "webhook",
                "name": "Planning",
                "config": {"url": "https://planning.example.com/items"},
            },
            headers=admin,
        ),
        201,
    )
    incomplete = ok(
        client.post(
            f"/repos/{repo}/integrations",
            json={
                "kind": "github",
                "name": "Missing token",
                "config": GITHUB_CONFIG,
                "secret_env": "STEDRA_INTEGRATION_MISSING_TOKEN",
            },
            headers=admin,
        ),
        201,
    )

    sources = ok(client.get(f"/repos/{repo}/backlog/providers", headers=member))
    assert sources == [
        {"id": github["id"], "kind": "github", "name": "GitHub", "complete": True},
        {"id": webhook["id"], "kind": "webhook", "name": "Planning", "complete": True},
    ]
    assert incomplete["id"] not in {source["id"] for source in sources}
    assert "top-secret" not in repr(sources)
    assert all(set(source) == {"id", "kind", "name", "complete"} for source in sources)


def test_cli_only_provider_is_complete_when_its_cli_is_installed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    integration = RepoIntegration(
        repo_id="repo-1",
        kind="github",
        name="Planning",
        config=GITHUB_CONFIG,
    )
    monkeypatch.setattr(
        repo_integrations, "provider_cli_available", lambda kind: kind == "github"
    )

    assert repo_integrations.is_complete(integration, OPEN)

    monkeypatch.setattr(repo_integrations, "provider_cli_available", lambda _kind: False)
    assert not repo_integrations.is_complete(integration, OPEN)


def test_connection_test_returns_secret_free_success_or_failure(
    client: TestClient,
    repo: str,
    admin: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STEDRA_INTEGRATION_GH_TOKEN", "connection-secret")
    created = ok(
        client.post(
            f"/repos/{repo}/integrations",
            json={
                "kind": "github",
                "name": "Planning",
                "config": GITHUB_CONFIG,
                "secret_env": "STEDRA_INTEGRATION_GH_TOKEN",
            },
            headers=admin,
        ),
        201,
    )
    monkeypatch.setattr(routes_integrations, "test_connection", lambda *_args: None)
    tested = ok(
        client.post(
            f"/repos/{repo}/integrations/{created['id']}/test", headers=admin
        )
    )
    assert tested == {"ok": True}
    assert "connection-secret" not in repr(tested)

    def fail_connection(*_args: object) -> None:
        raise IntegrationError("Provider returned connection-secret while testing")

    monkeypatch.setattr(routes_integrations, "test_connection", fail_connection)
    failed = ok(
        client.post(
            f"/repos/{repo}/integrations/{created['id']}/test", headers=admin
        )
    )
    assert failed["ok"] is False
    assert "connection-secret" not in repr(failed)

    entries = audit.query(
        db_of(client),
        repo_ids={store.select(db_of(client), Repo, "name = ?", (repo,))[0].id},
    )
    assert all("connection-secret" not in repr(entry.model_dump()) for entry in entries)
    integration_audits = [
        entry for entry in entries if entry.action.startswith("repo_integration_")
    ]
    assert integration_audits
    assert all(
        set(entry.detail) <= {"integration_id", "kind"} for entry in integration_audits
    )
