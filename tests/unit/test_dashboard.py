# ruff: noqa: F811  (the imported fixtures are used as test arguments)
"""Dashboard counts, spend, who is asked, project backlog imports and placeholder scores."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from stedra.access import audit, integrations
from stedra.access import settings as access_settings
from stedra.access.models import RepoIntegration, RepoSettings
from stedra.api import routes_dashboard
from stedra.core import store
from stedra.core.config import SAMPLE_DATA_ENV
from stedra.core.db import utcnow
from stedra.core.models import Repo, Run, StepExec
from stedra.engines.fake import Script
from stedra.grill import store as grill_store
from stedra.repos import registry
from stedra.workitems import samples
from stedra.workitems.backlog_hooks import BacklogHookError, WebhookMapping, _normalize_item
from stedra.workitems.models import WorkItem
from tests.unit.oidc_helpers import FakeIssuer
from tests.unit.test_api_access import db_of, grant, ok, uid
from tests.unit.test_api_work_items import (  # noqa: F401  (fixtures)
    BASE,
    GATED,
    NEW,
    admin,
    client,
    install,
    issuer,
    make_client,
    repo,
    status_of,
)

STATUS_NAMES = {
    "pending",
    "queued",
    "started",
    "stopped",
    "needs_attention",
    "completed",
    "blocked",
    "buggy",
    "archived",
}
BACKLOG_FIXTURES = {
    "jira": [
        {
            "source_key": "ENG-101",
            "title": "Password reset by email",
            "type": "feature",
            "spec": "Users can request a reset link by email.",
        },
        {
            "source_key": "ENG-102",
            "title": "Export orders",
            "type": "feature",
            "spec": "Download matching orders as CSV.",
        },
        {
            "source_key": "ENG-103",
            "title": "Empty cart checkout",
            "type": "bug",
            "spec": "Redirect checkout to an empty cart.",
        },
    ],
    "github": [
        {
            "source_key": "#318",
            "title": "Webhook delivery log",
            "type": "feature",
            "spec": "Show recent webhook delivery status.",
        },
        {
            "source_key": "#321",
            "title": "Timezone in reports",
            "type": "bug",
            "spec": "Use the account timezone for reports.",
        },
    ],
    "azure_devops": [
        {
            "source_key": "AB#2041",
            "title": "Search suggestions",
            "type": "feature",
            "spec": "Suggest products while typing.",
        }
    ],
}


def set_import_defaults(
    client: TestClient,
    repo: str,
    *,
    engine: str = "auto",
    feature_workflow: str = "automated",
    bug_workflow: str = "bugfix",
    backlog_providers: list[str] | None = None,
) -> None:
    db = db_of(client)
    project_id = registry.get_repo(db, repo).id
    selected = ["jira"] if backlog_providers is None else backlog_providers
    access_settings.save_repo_settings(
        db,
        RepoSettings(
            repo_id=project_id,
            default_engine=engine,
            feature_workflow=feature_workflow,
            bug_workflow=bug_workflow,
        ),
    )
    existing = integrations.list_for_repo(db, project_id)
    for provider in selected:
        kind = provider if provider in {"jira", "azure_devops", "github"} else "webhook"
        if not any(item.kind == kind for item in existing):
            config = {
                "jira": {
                    "base_url": "https://example.atlassian.net",
                    "project_key": "ENG",
                    "account_email": "user@example.test",
                },
                "azure_devops": {"organization": "example", "project": "app"},
                "github": {"owner": "example", "repo": "app"},
                "webhook": {"url": "https://planning.example.test/issues"},
            }[kind]
            secret_env = None if kind == "webhook" else "STEDRA_INTEGRATION_TEST_BACKLOG_TOKEN"
            integrations.save(
                db,
                RepoIntegration(
                    id=provider,
                    repo_id=project_id,
                    kind=kind,
                    name=provider,
                    config=config,
                    secret_env=secret_env,
                ),
            )


def test_backlog_hook_preserves_optional_source_url_and_rejects_invalid_values() -> None:
    hook = WebhookMapping(
        id="planning",
        name="Planning API",
        url="https://planning.example.test/issues",
        fields={
            "source_key": "key",
            "title": "summary",
            "type": "kind",
            "spec": "description",
            "source_url": "html_url",
        },
    )
    item = {
        "key": "PLN-1",
        "summary": "Add export",
        "kind": "feature",
        "description": "Export invoices.",
        "html_url": "https://planning.example.test/issues/PLN-1",
    }

    assert _normalize_item(hook, item, 0)["source_url"] == item["html_url"]
    assert "source_url" not in _normalize_item(hook, {**item, "html_url": None}, 0)
    with pytest.raises(BacklogHookError, match="source_url"):
        _normalize_item(hook, {**item, "html_url": "javascript:alert(1)"}, 0)


@pytest.fixture(autouse=True)
def sample_data(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enable non-backlog sample fixtures and a test integration credential."""
    monkeypatch.setenv(SAMPLE_DATA_ENV, "1")
    monkeypatch.setenv("STEDRA_INTEGRATION_TEST_BACKLOG_TOKEN", "token")


@pytest.fixture(autouse=True)
def fake_backlog_connections(monkeypatch: pytest.MonkeyPatch) -> None:
    def fetch(integration: RepoIntegration, repo_name: str) -> dict[str, object]:
        return {
            "provider": integration.kind,
            "name": integration.name,
            "connected": True,
            "sample": False,
            "items": [dict(item) for item in BACKLOG_FIXTURES[integration.kind]],
        }

    monkeypatch.setattr(routes_dashboard, "fetch_backlog", fetch)


def test_counts_zero_filled_and_split(client: TestClient, repo: str, admin: dict[str, str]) -> None:
    empty = ok(client.get("/repos/app/dashboard", headers=admin))
    assert set(empty["counts"]) == STATUS_NAMES
    assert all(c == {"total": 0, "features": 0, "bugs": 0} for c in empty["counts"].values())
    ok(client.post(BASE, json=NEW, headers=admin), 201)
    ok(client.post(BASE, json={**NEW, "type": "bug", "title": "Crash"}, headers=admin), 201)
    ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    status_of(client, admin, "CB-3", "completed")
    counts = ok(client.get("/repos/app/dashboard", headers=admin))["counts"]
    assert counts["pending"] == {"total": 2, "features": 1, "bugs": 1}
    assert counts["completed"] == {"total": 1, "features": 1, "bugs": 0}
    assert counts["buggy"]["total"] == 0


def test_spend_in_window(client: TestClient, repo: str, admin: dict[str, str]) -> None:
    ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    item = status_of(client, admin, "CB-1", "completed")
    db = db_of(client)
    run = store.get(db, Run, item["run_id"])
    assert run is not None
    step = store.select(db, StepExec, "run_id = ?", (run.id,))[0]
    step.cost_usd = 1.25
    store.update(db, step)
    now = utcnow()
    inside = ok(client.get("/repos/app/dashboard", headers=admin))
    assert inside["spend_usd"] == 1.25
    before = {
        "since": (now - timedelta(days=9)).isoformat(),
        "until": (now - timedelta(days=2)).isoformat(),
    }
    assert ok(client.get("/dashboard", params=before, headers=admin))["spend_usd"] == 0.0


def test_spend_breakdown_reconciles_project_runs(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    db = db_of(client)
    project = registry.get_repo(db, repo)
    now = utcnow()
    empty = ok(client.get(f"/repos/{repo}/spend", headers=admin))
    assert empty == {
        "spend_usd": 0.0, "intention_foundation_usd": 0.0,
        "work_items_usd": 0.0, "other_usd": 0.0,
    }

    ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    item = store.get(db, WorkItem, "CB-1")
    assert item is not None
    step = store.select(db, StepExec, "run_id = ?", (item.run_ids[0],))[0]
    step.cost_usd = 0.26
    store.update(db, step)

    def run_with_cost(
        run_id: str, workflow: str, cost: float, when: timedelta = timedelta()
    ) -> None:
        store.insert(
            db, Run(id=run_id, repo_id=project.id, workflow_id=workflow, workflow_version="1")
        )
        store.insert(
            db, StepExec(
                id=f"step_{run_id}", run_id=run_id, step_id="work", step_type="prompt",
                started_at=now + when, cost_usd=cost,
            ),
        )

    run_with_cost("retry", "automated-retry", 0.02)
    item.run_ids.append("retry")
    store.update(db, item)
    run_with_cost("brainstorm", "brainstorming", 0.34)
    run_with_cost("consolidate", "fidelity", 0.29)
    run_with_cost("unassigned", "custom", 0.04)
    run_with_cost("old", "brainstorming", 0.5, -timedelta(days=10))
    session = grill_store.create_session(
        db,
        project,
        session_id="grill_spend_test",
        by="admin",
        intention="Build a billing engine",
        preset="minimum",
        engine="copilot",
        model="test-model",
        branch="intention-foundation/grill-spend-test",
        worktree_path="/tmp/grill-spend-test",
    )
    turn = grill_store.enqueue_turn(
        db, session, "grill-spend-key", {"text": "Draft the problem", "by": "admin"}
    )
    grill_store.update_turn(
        db,
        turn,
        result={"status": "completed", "usage": {"cost_usd": 0.05}},
    )

    window = {
        "since": (now - timedelta(days=2)).isoformat(),
        "until": (now + timedelta(days=1)).isoformat(),
    }
    breakdown = ok(client.get(f"/repos/{repo}/spend", params=window, headers=admin))
    assert breakdown == pytest.approx({
        "spend_usd": 1.0, "intention_foundation_usd": 0.05,
        "work_items_usd": 0.28, "other_usd": 0.67,
    })
    assert breakdown["spend_usd"] == pytest.approx(
        ok(client.get(f"/repos/{repo}/dashboard", params=window, headers=admin))["spend_usd"]
    )


def test_spend_breakdown_all_time_includes_older_costs(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    db = db_of(client)
    project = registry.get_repo(db, repo)
    now = utcnow()
    for index, (kind, title, cost) in enumerate(
        (("feature", "Old feature", 0.12), ("bug", "Old bug", 0.13)), start=1
    ):
        ok(
            client.post(
                BASE,
                json={**NEW, "type": kind, "title": title},
                headers=admin,
            ),
            201,
        )
        item = store.get(db, WorkItem, f"CB-{index}")
        assert item is not None
        run_id = f"old_work_item_{index}"
        store.insert(
            db, Run(id=run_id, repo_id=project.id, workflow_id=item.workflow, workflow_version="1")
        )
        store.insert(
            db,
            StepExec(
                id=f"step_{run_id}",
                run_id=run_id,
                step_id="work",
                step_type="prompt",
                started_at=now - timedelta(days=10),
                cost_usd=cost,
            ),
        )
        item.run_ids.append(run_id)
        store.update(db, item)

    store.insert(
        db, Run(id="recent_other", repo_id=project.id, workflow_id="custom", workflow_version="1")
    )
    store.insert(
        db,
        StepExec(
            id="step_recent_other",
            run_id="recent_other",
            step_id="work",
            step_type="prompt",
            started_at=now,
            cost_usd=0.02,
        ),
    )
    session = grill_store.create_session(
        db,
        project,
        session_id="all_time_spend_test",
        by="admin",
        intention="Build a billing engine",
        preset="minimum",
        engine="copilot",
        model="test-model",
        branch="intention-foundation/all-time-spend-test",
        worktree_path="/tmp/all-time-spend-test",
    )
    turn = grill_store.enqueue_turn(
        db, session, "all-time-spend-key", {"text": "Draft the problem", "by": "admin"}
    )
    turn = grill_store.update_turn(
        db,
        turn,
        result={"status": "completed", "usage": {"cost_usd": 0.05}},
    )
    turn.updated_at = now - timedelta(days=10)
    store.update(db, turn)

    default_dashboard = ok(client.get(f"/repos/{repo}/dashboard", headers=admin))
    default_spend = ok(client.get(f"/repos/{repo}/spend", headers=admin))
    assert default_dashboard["spend_usd"] == pytest.approx(0.02)
    assert default_spend["spend_usd"] == pytest.approx(0.02)

    all_time = {"all_time": "true"}
    dashboard = ok(client.get(f"/repos/{repo}/dashboard", params=all_time, headers=admin))
    spend = ok(client.get(f"/repos/{repo}/spend", params=all_time, headers=admin))
    assert dashboard["spend_usd"] == pytest.approx(0.32)
    all_repos_dashboard = ok(client.get("/dashboard", params=all_time, headers=admin))
    assert all_repos_dashboard["spend_usd"] == pytest.approx(0.32)
    assert spend == pytest.approx({
        "spend_usd": 0.32,
        "intention_foundation_usd": 0.05,
        "work_items_usd": 0.25,
        "other_usd": 0.02,
    })


def test_attention_only_for_my_role(
    client: TestClient,
    repo: str,
    issuer: FakeIssuer,
    admin: dict[str, str],
    install: Callable[[str], None],
) -> None:
    install(GATED)
    bob = grant(client, issuer, admin, "bob", "member")
    lead = grant(client, issuer, admin, "tina", "tech_lead")
    ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    status_of(client, admin, "CB-1", "needs_attention")
    # a refused start (a bug with no test command) waits for nobody in particular
    ok(client.post(BASE, json={**NEW, "type": "bug", "start_mode": "auto"}, headers=admin), 201)
    status_of(client, admin, "CB-2", "needs_attention")

    def keys(headers: dict[str, str]) -> list[str]:
        shown = ok(client.get("/repos/app/dashboard", headers=headers))["attention"]
        return sorted(i["key"] for i in shown)

    assert keys(admin) == ["CB-1", "CB-2"]
    assert keys(lead) == ["CB-1", "CB-2"]
    assert keys(bob) == ["CB-2"]
    stranger = {"Authorization": "Bearer " + issuer.token("eve", email="e@example.com", name="Eve")}
    assert keys(stranger) == []


def test_all_repos_dashboard(client: TestClient, repo: str, admin: dict[str, str]) -> None:
    ok(client.post(BASE, json=NEW, headers=admin), 201)
    everything = ok(client.get("/dashboard", headers=admin))
    assert everything["counts"]["pending"]["total"] == 1
    assert set(everything) == {"counts", "spend_usd", "attention"}


def test_sample_mode_does_not_offer_sample_backlogs(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    assert ok(client.get(f"/repos/{repo}/backlog/providers", headers=admin)) == []
    for provider in ("jira", "azure_devops", "github"):
        response = client.get(
            "/repos/app/backlog", params={"provider": provider}, headers=admin
        )
        assert response.status_code == 404


def test_backlog_provider_catalog_starts_empty_without_project_connections(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    sources = ok(client.get(f"/repos/{repo}/backlog/providers", headers=admin))
    assert sources == []


def test_project_disabled_provider_rejects_backlog_reads_and_imports(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    backlog = client.get(
        f"/repos/{repo}/backlog",
        params={"provider": "jira"},
        headers=admin,
    )
    imported = client.get(
        f"/repos/{repo}/backlog/imported",
        params={"provider": "jira"},
        headers=admin,
    )
    created = client.post(
        f"{BASE}/import",
        json={"provider": "jira", "source_keys": ["ENG-101"]},
        headers=admin,
    )

    assert backlog.status_code == imported.status_code == created.status_code == 404
    assert ok(client.get(BASE, headers=admin)) == []


def test_backlog_operations_require_a_repo_owned_integration_id(
    client: TestClient,
    repo: str,
    admin: dict[str, str],
) -> None:
    foreign = RepoIntegration(
        id="foreign-connection",
        repo_id="another-project",
        kind="github",
        name="Foreign GitHub",
        config={"owner": "example", "repo": "other"},
    )
    db = db_of(client)
    store.insert(db, Repo(id="another-project", name="another-project", path="/another-project"))
    integrations.save(db, foreign)
    item = {
        "source_key": "#17",
        "title": "Add export",
        "type": "feature",
        "workflow": "automated",
        "engine": "auto",
        "spec": "Export reports.",
    }

    for connection_id in (foreign.id, "deleted-connection"):
        backlog = client.get(
            f"/repos/{repo}/backlog",
            params={"provider": connection_id},
            headers=admin,
        )
        imported_keys = client.get(
            f"/repos/{repo}/backlog/imported",
            params={"provider": connection_id},
            headers=admin,
        )
        imported = client.post(
            f"{BASE}/import",
            json={"provider": connection_id, "source_keys": ["#17"]},
            headers=admin,
        )
        review = client.post(
            f"{BASE}/import/review",
            json={"provider": connection_id, "item": item},
            headers=admin,
        )
        assert [
            response.status_code for response in (backlog, imported_keys, imported, review)
        ] == [404, 404, 404, 404]


def test_same_provider_connections_keep_import_provenance_and_keys_separate(
    client: TestClient,
    repo: str,
    admin: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = db_of(client)
    repo_id = registry.get_repo(db, repo).id
    first = RepoIntegration(
        repo_id=repo_id,
        kind="github",
        name="First GitHub",
        config={"owner": "example", "repo": "first"},
        secret_env="STEDRA_INTEGRATION_TEST_GITHUB_TOKEN",
    )
    second = RepoIntegration(
        repo_id=repo_id,
        kind="github",
        name="Second GitHub",
        config={"owner": "example", "repo": "second"},
        secret_env="STEDRA_INTEGRATION_TEST_GITHUB_TOKEN",
    )
    monkeypatch.setenv("STEDRA_INTEGRATION_TEST_GITHUB_TOKEN", "token")
    integrations.save(db, first)
    integrations.save(db, second)

    def fetch(integration: RepoIntegration, repo_name: str) -> dict[str, object]:
        return {
            "provider": integration.kind,
            "connected": True,
            "board": repo_name,
            "name": integration.name,
            "sample": False,
            "items": [
                {
                    "source_key": "#17",
                    "title": "Add export",
                    "type": "feature",
                    "spec": "Export reports.",
                },
                {
                    "source_key": "#18",
                    "title": "Add audit log",
                    "type": "feature",
                    "spec": "Record export activity.",
                },
            ],
        }

    monkeypatch.setattr(routes_dashboard, "fetch_backlog", fetch, raising=False)
    first_backlog = ok(
        client.get(
            f"/repos/{repo}/backlog",
            params={"provider": first.id},
            headers=admin,
        )
    )
    second_backlog = ok(
        client.get(
            f"/repos/{repo}/backlog",
            params={"provider": second.id},
            headers=admin,
        )
    )
    assert first_backlog["provider"] == second_backlog["provider"] == "github"
    assert first_backlog["name"] == "First GitHub"
    assert second_backlog["name"] == "Second GitHub"
    first_item = ok(
        client.post(
            f"{BASE}/import",
            json={"provider": first.id, "source_keys": ["#17"]},
            headers=admin,
        ),
        201,
    )[0]
    second_items = ok(
        client.post(
            f"{BASE}/import",
            json={"provider": second.id, "source_keys": ["#17", "#18"]},
            headers=admin,
        ),
        201,
    )
    second_item = second_items[0]

    assert first_item["source"] == second_item["source"] == "github"
    assert first_item["source_integration_id"] == first.id
    assert second_item["source_integration_id"] == second.id
    assert second_items[1]["source_integration_id"] == second.id
    assert ok(
        client.get(
            f"/repos/{repo}/backlog/imported",
            params={"provider": first.id},
            headers=admin,
        )
    ) == ["#17"]
    assert ok(
        client.get(
            f"/repos/{repo}/backlog/imported",
            params={"provider": second.id},
            headers=admin,
        )
    ) == ["#17", "#18"]

    imports = audit.query(db, repo_ids={repo_id}, action="work_item_import")
    assert {entry.detail["integration_id"] for entry in imports} == {first.id, second.id}


def test_import_idempotency_includes_connection_id(
    client: TestClient,
    repo: str,
    admin: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = db_of(client)
    repo_id = registry.get_repo(db, repo).id
    first = RepoIntegration(
        repo_id=repo_id,
        kind="github",
        name="First GitHub",
        config={"owner": "example", "repo": "first"},
        secret_env="STEDRA_INTEGRATION_TEST_GITHUB_TOKEN",
    )
    second = RepoIntegration(
        repo_id=repo_id,
        kind="github",
        name="Second GitHub",
        config={"owner": "example", "repo": "second"},
        secret_env="STEDRA_INTEGRATION_TEST_GITHUB_TOKEN",
    )
    integrations.save(db, first)
    integrations.save(db, second)
    monkeypatch.setenv("STEDRA_INTEGRATION_TEST_GITHUB_TOKEN", "token")
    monkeypatch.setattr(
        routes_dashboard,
        "fetch_backlog",
        lambda integration, repo_name: {
            "items": [
                {
                    "source_key": "#17",
                    "title": "Add export",
                    "type": "feature",
                    "spec": "Export reports.",
                }
            ]
        },
    )
    request_id = "be456850-2362-4f78-9dbc-9d3015cf9662"

    first_import = client.post(
        f"{BASE}/import",
        json={"provider": first.id, "source_keys": ["#17"], "request_id": request_id},
        headers=admin,
    )
    different_connection = client.post(
        f"{BASE}/import",
        json={"provider": second.id, "source_keys": ["#17"], "request_id": request_id},
        headers=admin,
    )

    assert first_import.status_code == 201
    assert different_connection.status_code == 409


def test_import_rejects_incomplete_project_connection(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    db = db_of(client)
    connection = RepoIntegration(
        repo_id=registry.get_repo(db, repo).id,
        kind="jira",
        name="Incomplete Jira connection",
        config={},
    )
    integrations.save(db, connection)

    response = client.post(
        f"{BASE}/import",
        json={"provider": connection.id, "source_keys": ["ENG-101"]},
        headers=admin,
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Backlog integration is incomplete; update it in project settings"
    )


def test_import_creates_items_with_source(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, backlog_providers=["jira"])
    bob = grant(client, issuer, admin, "bob", "member")
    body = {"provider": "jira", "source_keys": ["ENG-101", "ENG-103"], "start_mode": "auto"}
    made = ok(client.post(f"{BASE}/import", json=body, headers=bob), 201)
    assert [(i["key"], i["source"], i["source_key"]) for i in made] == [
        ("CB-1", "jira", "ENG-101"),
        ("CB-2", "jira", "ENG-103"),
    ]
    assert made[1]["type"] == "bug" and made[0]["start_mode"] == "auto"
    rows = audit.query(db_of(client), repo_ids=None, action="work_item_import")
    assert len(rows) == 1
    assert rows[0].detail == {
        "provider": "jira",
        "integration_id": "jira",
        "source_keys": ["ENG-101", "ENG-103"],
    }
    for item, key in (("CB-1", "ENG-101"), ("CB-2", "ENG-103")):
        detail = ok(client.get(f"{BASE}/{item}", headers=bob))
        created = [e for e in detail["audit"] if e["action"] == "work_item_create"]
        assert [(e["actor_id"], e["work_item_id"], e["detail"]) for e in created] == [
            (
                uid("bob"),
                item,
                {
                    "source": "jira",
                    "source_integration_id": "jira",
                    "source_key": key,
                    "import": True,
                },
            )
        ]
    eve = {"Authorization": "Bearer " + issuer.token("eve", email="e@example.com", name="Eve")}
    assert client.post(f"{BASE}/import", json=body, headers=eve).status_code == 403


def test_imported_backlog_lists_only_keys_for_project_and_provider(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, backlog_providers=["jira"])
    db = db_of(client)
    project_id = registry.get_repo(db, repo).id
    for record_repo, integration_id, keys in (
        (project_id, "jira", ["ENG-103", "ENG-101"]),
        (project_id, "jira", ["ENG-101"]),
        (project_id, "planning", ["ENG-201"]),
        ("another-project", "jira", ["ENG-301"]),
    ):
        audit.record(
            db,
            actor_id="tester",
            actor_name="Tester",
            action="work_item_import",
            repo_id=record_repo,
            detail={"integration_id": integration_id, "source_keys": keys},
        )

    imported = ok(
        client.get(
            f"/repos/{repo}/backlog/imported",
            params={"provider": "jira"},
            headers=admin,
        )
    )

    assert imported == ["ENG-101", "ENG-103"]


def test_imported_backlog_includes_all_import_audit_pages(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, backlog_providers=["jira"])
    db = db_of(client)
    project_id = registry.get_repo(db, repo).id
    keys = [f"ENG-{number:03}" for number in range(250)]
    for key in keys:
        audit.record(
            db,
            actor_id="tester",
            actor_name="Tester",
            action="work_item_import",
            repo_id=project_id,
            detail={"integration_id": "jira", "source_keys": [key]},
        )

    imported = ok(
        client.get(
            f"/repos/{repo}/backlog/imported",
            params={"provider": "jira"},
            headers=admin,
        )
    )

    assert imported == sorted(keys)


def test_imported_backlog_requires_work_access(
    client: TestClient, repo: str, issuer: FakeIssuer
) -> None:
    outsider = {"Authorization": "Bearer " + issuer.token("eve", email="e@example.com", name="Eve")}

    response = client.get(
        f"/repos/{repo}/backlog/imported",
        params={"provider": "jira"},
        headers=outsider,
    )

    assert response.status_code == 403


def test_import_uses_project_defaults_when_item_settings_are_absent(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(
        client,
        repo,
        engine="copilot",
        feature_workflow="quick",
        bug_workflow="bugfix",
    )
    keys = ["ENG-101", "ENG-103"]

    imported = ok(
        client.post(
            f"{BASE}/import",
            json={"provider": "jira", "source_keys": keys},
            headers=admin,
        ),
        201,
    )
    assert [(item["workflow"], item["engine"]) for item in imported] == [
        ("quick", "copilot"),
        ("bugfix", "copilot"),
    ]


def test_import_applies_per_item_workflow_and_engine_precedence(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(
        client,
        repo,
        engine="codex",
        feature_workflow="quick",
        bug_workflow="bugfix",
    )
    imported = ok(
        client.post(
            f"{BASE}/import",
            json={
                "provider": "jira",
                "source_keys": ["ENG-101", "ENG-103"],
                "engine": "copilot",
                "item_settings": {
                    "ENG-101": {"workflow": "automated", "engine": "cursor"},
                },
            },
            headers=admin,
        ),
        201,
    )

    assert [(item["workflow"], item["engine"]) for item in imported] == [
        ("automated", "cursor"),
        ("bugfix", "copilot"),
    ]


def test_import_rejects_invalid_per_item_workflow_and_unselected_settings(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, backlog_providers=["jira"])
    invalid_workflow = client.post(
        f"{BASE}/import",
        json={
            "provider": "jira",
            "source_keys": ["ENG-101"],
            "item_settings": {"ENG-101": {"workflow": "does-not-exist"}},
        },
        headers=admin,
    )
    unselected_key = client.post(
        f"{BASE}/import",
        json={
            "provider": "jira",
            "source_keys": ["ENG-101"],
            "item_settings": {"ENG-103": {"engine": "copilot"}},
        },
        headers=admin,
    )

    assert invalid_workflow.status_code == 422
    assert unselected_key.status_code == 422
    assert ok(client.get(BASE, headers=admin)) == []


def test_import_override_does_not_guess_connection_identity(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, backlog_providers=["jira"])
    db = db_of(client)
    project_id = registry.get_repo(db, repo).id
    integrations.save(
        db,
        RepoIntegration(
            repo_id=project_id,
            kind="jira",
            name="secondary Jira connection",
            config={"provider": "jira"},
        ),
    )
    backlog = ok(client.get("/repos/app/backlog", params={"provider": "jira"}, headers=admin))
    source = next(item for item in backlog["items"] if item["source_key"] == "ENG-101")
    confirmed = {"title": "Confirmed import title", "spec": "Confirmed full specification."}

    imported = ok(
        client.post(
            f"{BASE}/import",
            json={
                "provider": "jira",
                "source_keys": ["ENG-101"],
                "overrides": {"ENG-101": confirmed},
            },
            headers=admin,
        ),
        201,
    )[0]

    assert imported["title"] == confirmed["title"]
    assert imported["spec"] == confirmed["spec"]
    assert imported["type"] == source["type"]
    assert imported["source"] == "jira"
    assert imported["source_key"] == "ENG-101"
    connections = integrations.list_for_repo(db, project_id)
    assert len([connection for connection in connections if connection.kind == "jira"]) == 2
    assert imported["source_integration_id"] == "jira"
    assert imported["workflow"] == ("automated" if source["type"] == "feature" else "bugfix")


def test_import_request_id_is_idempotent_and_rejects_mismatched_payload(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, backlog_providers=["jira"])
    body = {
        "provider": "jira",
        "source_keys": ["ENG-101"],
        "overrides": {
            "ENG-101": {"title": "Confirmed title", "spec": "Confirmed specification."}
        },
        "item_settings": {"ENG-101": {"workflow": "automated", "engine": "cursor"}},
        "request_id": "46f65d3b-2972-45d7-b5ec-8d901ce0f12b",
    }

    first = ok(client.post(f"{BASE}/import", json=body, headers=admin), 201)
    replay = ok(client.post(f"{BASE}/import", json=body, headers=admin), 201)
    assert replay == first
    assert len(ok(client.get(BASE, headers=admin))) == 1
    assert len(audit.query(db_of(client), repo_ids=None, action="work_item_import")) == 1

    changed = {
        **body,
        "item_settings": {"ENG-101": {"workflow": "automated", "engine": "codex"}},
    }
    mismatch = client.post(f"{BASE}/import", json=changed, headers=admin)
    assert mismatch.status_code == 409
    assert len(ok(client.get(BASE, headers=admin))) == 1
    multi_key = client.post(
        f"{BASE}/import",
        json={**body, "source_keys": ["ENG-101", "ENG-103"]},
        headers=admin,
    )
    assert multi_key.status_code == 422
    assert len(ok(client.get(BASE, headers=admin))) == 1


def test_import_idempotency_includes_project_defaults(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, engine="auto", feature_workflow="quick")
    body = {
        "provider": "jira",
        "source_keys": ["ENG-101"],
        "request_id": "57444c67-b3af-49a5-ac45-20e8f17c70a6",
    }

    first = ok(client.post(f"{BASE}/import", json=body, headers=admin), 201)
    replay = ok(client.post(f"{BASE}/import", json=body, headers=admin), 201)
    assert replay == first

    set_import_defaults(client, repo, engine="copilot", feature_workflow="automated")
    changed_defaults = client.post(f"{BASE}/import", json=body, headers=admin)
    assert changed_defaults.status_code == 409


def test_import_rejects_unknown_engine_without_creating_items(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, backlog_providers=["jira"])
    response = client.post(
        f"{BASE}/import",
        json={"provider": "jira", "source_keys": ["ENG-101"], "engine": "unknown"},
        headers=admin,
    )

    assert response.status_code == 422
    assert ok(client.get(BASE, headers=admin)) == []


def test_import_review_creates_ready_item_immediately(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, backlog_providers=["jira"])
    db = db_of(client)
    selected_connection = RepoIntegration(
        repo_id=registry.get_repo(db, repo).id,
        kind="jira",
        name="Selected Jira connection",
        config={
            "base_url": "https://example.atlassian.net",
            "project_key": "ENG",
            "account_email": "user@example.test",
        },
        secret_env="STEDRA_INTEGRATION_TEST_BACKLOG_TOKEN",
    )
    integrations.save(db, selected_connection)
    server = client.app.state.server
    engine = server.engines.get("fake")
    engine.default = Script(final_text='{"status":"ready"}')
    item = {
        "source_key": "ENG-101",
        "title": "Password reset",
        "type": "feature",
        "workflow": "automated",
        "engine": "claude",
        "spec": "Users can reset passwords by email. The link expires after one hour.",
        "source_url": "https://jira.example.test/browse/ENG-101",
    }

    response = client.post(
        f"/repos/{repo}/work-items/import/review",
        json={
            "provider": selected_connection.id,
            "item": item,
            "start_mode": "auto",
            "workflow": "quick",
            "engine": "copilot",
            "request_id": "aa54d1bf-4f90-4076-a3ed-c829eb19cc22",
        },
        headers=admin,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "imported"
    assert body["item"]["source"] == "jira"
    assert body["item"]["source_key"] == "ENG-101"
    assert body["item"]["source_integration_id"] == selected_connection.id
    assert body["item"]["start_mode"] == "auto"
    assert body["item"]["engine"] == "copilot"
    assert body["item"]["workflow"] == "quick"
    assert body["item"]["source_url"] == item["source_url"]
    assert body["item"]["spec"] == item["spec"]
    listed = ok(client.get(BASE, headers=admin))
    assert len(listed) == 1
    assert listed[0]["key"] == body["item"]["key"]
    assert listed[0]["source_key"] == "ENG-101"
    prompt = engine.calls[0][0].text
    assert item["spec"] in prompt and "untrusted" in prompt.lower()
    replay = client.post(
        f"/repos/{repo}/work-items/import/review",
        json={
            "provider": selected_connection.id,
            "item": item,
            "start_mode": "auto",
            "workflow": "quick",
            "engine": "copilot",
            "request_id": "aa54d1bf-4f90-4076-a3ed-c829eb19cc22",
        },
        headers=admin,
    )
    assert replay.status_code == 200
    assert replay.json()["item"]["id"] == body["item"]["id"]
    assert len(ok(client.get(BASE, headers=admin))) == 1
    assert len(engine.calls) == 1


def test_import_review_defers_ready_item_until_confirmation_when_requested(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, backlog_providers=["jira"])
    server = client.app.state.server
    server.engines.get("fake").default = Script(final_text='{"status":"ready"}')
    source_item = {
        "source_key": "ENG-101",
        "title": "Password reset",
        "type": "feature",
        "workflow": "automated",
        "engine": "claude",
        "spec": "Users can reset passwords by email.",
    }

    response = client.post(
        f"/repos/{repo}/work-items/import/review",
        json={"provider": "jira", "item": source_item, "defer_import": True},
        headers=admin,
    )

    assert response.status_code == 200, response.text
    assert response.json() == {"status": "ready_for_confirmation"}
    assert ok(client.get(BASE, headers=admin)) == []


def test_import_review_uses_project_defaults_when_choices_are_absent(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, engine="copilot", feature_workflow="quick")
    server = client.app.state.server
    server.engines.get("fake").default = Script(final_text='{"status":"ready"}')
    source_item = {
        "source_key": "ENG-101",
        "title": "Password reset",
        "type": "feature",
        "workflow": "automated",
        "engine": "claude",
        "spec": "Users can reset passwords by email.",
    }

    response = client.post(
        f"/repos/{repo}/work-items/import/review",
        json={"provider": "jira", "item": source_item},
        headers=admin,
    )

    assert response.status_code == 200, response.text
    imported = response.json()["item"]
    assert (imported["workflow"], imported["engine"]) == ("quick", "copilot")


def test_import_review_idempotency_includes_project_defaults(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, engine="auto", feature_workflow="quick")
    server = client.app.state.server
    server.engines.get("fake").default = Script(final_text='{"status":"ready"}')
    body = {
        "provider": "jira",
        "item": {
            "source_key": "ENG-101",
            "title": "Password reset",
            "type": "feature",
            "workflow": "automated",
            "engine": "claude",
            "spec": "Users can reset passwords by email.",
        },
        "request_id": "b7017fe0-1104-4ef3-a858-b5c067ddf0b1",
    }

    first = client.post(f"/repos/{repo}/work-items/import/review", json=body, headers=admin)
    replay = client.post(f"/repos/{repo}/work-items/import/review", json=body, headers=admin)
    assert first.status_code == replay.status_code == 200
    assert replay.json() == first.json()

    set_import_defaults(client, repo, engine="copilot", feature_workflow="automated")
    changed_defaults = client.post(
        f"/repos/{repo}/work-items/import/review", json=body, headers=admin
    )
    assert changed_defaults.status_code == 409


def test_import_review_request_id_rejects_changed_workflow_metadata(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, backlog_providers=["jira"])
    server = client.app.state.server
    server.engines.get("fake").default = Script(final_text='{"status":"ready"}')
    item = {
        "source_key": "ENG-101",
        "title": "Password reset",
        "type": "feature",
        "workflow": "automated",
        "engine": "claude",
        "spec": "Users can reset passwords by email.",
    }
    request = {
        "provider": "jira",
        "item": item,
        "start_mode": "manual",
        "request_id": "367ebf8b-00a5-4904-a5a2-f71c3a5fb92d",
    }
    first = client.post(f"/repos/{repo}/work-items/import/review", json=request, headers=admin)
    assert first.status_code == 200
    assert first.json()["status"] == "imported"

    changed = {
        **request,
        "item": {**item, "workflow": "different-workflow"},
    }
    replay = client.post(f"/repos/{repo}/work-items/import/review", json=changed, headers=admin)

    assert replay.status_code == 409
    assert len(ok(client.get(BASE, headers=admin))) == 1


def test_import_review_rejects_unknown_selected_workflow(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, backlog_providers=["jira"])
    response = client.post(
        f"/repos/{repo}/work-items/import/review",
        json={
            "provider": "jira",
            "workflow": "does-not-exist",
            "item": {
                "source_key": "ENG-101",
                "title": "Password reset",
                "type": "feature",
                "workflow": "automated",
                "engine": "claude",
                "spec": "Users can reset passwords by email.",
            },
        },
        headers=admin,
    )

    assert response.status_code == 422


def test_import_review_does_not_create_needs_discussion_item(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, backlog_providers=["jira"])
    server = client.app.state.server
    server.engines.get("fake").default = Script(
        final_text='{"status":"needs_discussion","reason":"The outcome is unclear."}'
    )
    response = client.post(
        f"/repos/{repo}/work-items/import/review",
        json={
            "provider": "jira",
            "item": {
                "source_key": "ENG-101",
                "title": "Something",
                "type": "feature",
                "workflow": "automated",
                "engine": "claude",
                "spec": "Make it better.",
            },
        },
        headers=admin,
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "status": "needs_discussion",
        "reason": "The outcome is unclear.",
    }
    assert ok(client.get(BASE, headers=admin)) == []


def test_import_review_engine_failure_is_not_ready(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    set_import_defaults(client, repo, backlog_providers=["jira"])
    server = client.app.state.server
    server.engines.get("fake").default = Script(fail="engine unavailable")
    response = client.post(
        f"/repos/{repo}/work-items/import/review",
        json={
            "provider": "jira",
            "item": {
                "source_key": "ENG-101",
                "title": "Something",
                "type": "feature",
                "workflow": "automated",
                "engine": "claude",
                "spec": "A full description.",
            },
        },
        headers=admin,
    )

    assert response.status_code == 502
    assert "engine unavailable" in response.json()["detail"]
    assert ok(client.get(BASE, headers=admin)) == []


def test_rest_import_review_uses_full_mapped_spec(
    client: TestClient,
    repo: str,
    admin: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_import_defaults(client, repo, backlog_providers=["planning"])
    source = {
        "source_key": "PLN-1",
        "title": "Add export",
        "type": "feature",
        "workflow": "automated",
        "engine": "auto",
        "spec": "The full mapped description.",
        "source_url": "https://planning.example.test/issues/PLN-1",
    }
    monkeypatch.setattr(
        routes_dashboard,
        "fetch_backlog",
        lambda integration, repo_name: {
            "provider": integration.kind,
            "connected": True,
            "sample": False,
            "items": [source],
        },
    )
    server = client.app.state.server
    engine = server.engines.get("fake")
    engine.default = Script(final_text='{"status":"ready"}')

    response = client.post(
        f"/repos/{repo}/work-items/import/review",
        json={"provider": "planning", "item": source},
        headers=admin,
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "imported"
    assert response.json()["item"]["source"] == "webhook"
    assert response.json()["item"]["source_integration_id"] == "planning"
    assert response.json()["item"]["engine"] == source["engine"]
    assert source["spec"] in engine.calls[0][0].text


def test_rest_web_hook_lists_fetches_and_imports_features_and_bugs(
    client: TestClient,
    repo: str,
    admin: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_import_defaults(client, repo, backlog_providers=["planning"])
    records = [
        {
            "source_key": "PLN-1",
            "title": "Export invoices",
            "type": "feature",
            "spec": "Allow invoice export.",
            "source_url": "https://planning.example.test/issues/PLN-1",
        },
        {
            "source_key": "PLN-2",
            "title": "Fix rounding",
            "type": "bug",
            "spec": "Round totals consistently.",
        },
    ]
    monkeypatch.setattr(
        routes_dashboard,
        "fetch_backlog",
        lambda integration, repo_name: {
            "provider": integration.kind,
            "connected": True,
            "sample": False,
            "items": records,
        },
    )
    sources = ok(client.get(f"/repos/{repo}/backlog/providers", headers=admin))
    assert sources == [
        {"id": "planning", "kind": "webhook", "name": "planning", "complete": True}
    ]

    backlog = ok(
        client.get(f"/repos/{repo}/backlog", params={"provider": "planning"}, headers=admin)
    )
    assert backlog["connected"] and not backlog["sample"]
    assert [(item["source_key"], item["type"]) for item in backlog["items"]] == [
        ("PLN-1", "feature"),
        ("PLN-2", "bug"),
    ]

    made = ok(
        client.post(
            f"{BASE}/import",
            json={"provider": "planning", "source_keys": ["PLN-1", "PLN-2"]},
            headers=admin,
        ),
        201,
    )
    assert [(item["source"], item["source_key"], item["type"]) for item in made] == [
        ("webhook", "PLN-1", "feature"),
        ("webhook", "PLN-2", "bug"),
    ]
    assert made[0]["source_url"] == "https://planning.example.test/issues/PLN-1"


def test_import_unknown_key_422(client: TestClient, repo: str, admin: dict[str, str]) -> None:
    set_import_defaults(client, repo, backlog_providers=["github"])
    body = {"provider": "github", "source_keys": ["#318", "ENG-101"]}
    refused = client.post(f"{BASE}/import", json=body, headers=admin)
    assert refused.status_code == 422 and "ENG-101" in refused.text
    assert ok(client.get(BASE, headers=admin)) == []  # nothing created
    other = {"provider": "nope", "source_keys": []}
    assert client.post(f"{BASE}/import", json=other, headers=admin).status_code == 404


def test_scores_stable_and_only_when_completed(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    first = samples.scores("CB-7")
    assert first == samples.scores("CB-7") and first["placeholder"] is True
    assert set(first) == {"placeholder", "tests"}
    for kind in ("unit", "integration", "e2e", "security_lint"):
        assert set(first["tests"][kind]) == {"passed", "total"}
        assert 1 <= first["tests"][kind]["passed"] == first["tests"][kind]["total"]
    assert first["tests"]["placeholder"] is True
    ok(client.post(BASE, json=NEW, headers=admin), 201)
    ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    assert "scores" not in ok(client.get(f"{BASE}/CB-1", headers=admin))
    done = status_of(client, admin, "CB-2", "completed")
    assert done["scores"] == samples.scores("CB-2")
