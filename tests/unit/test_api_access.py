"""Sign-in, per-repo roles and the audit row of each change, over a fake Dex."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from stedra.access import audit
from stedra.access.oidc import TokenVerifier
from stedra.api.app import create_app
from stedra.core import store
from stedra.core.db import Database, format_ts, utcnow
from stedra.core.home import Home
from stedra.core.models import Run
from stedra.engines.fake import FakeEngine
from stedra.engines.registry import EngineRegistry
from tests.unit.oidc_helpers import FakeIssuer
from tests.unit.test_api import DEMO, GATED

TOKEN = "s3cret-test"
CONFIG = f"""
defaults: {{engine: fake}}
server: {{token: {TOKEN}}}
auth:
  issuer: https://dex.test
  client_ids: [stedra-desktop]
  admin_groups: [stedra-admins]
credentials:
  integrations:
    app:
      secrets:
        - STEDRA_INTEGRATION_GH_TOKEN
        - STEDRA_INTEGRATION_MISSING
        - STEDRA_INTEGRATION_MISSING_TOKEN
        - STEDRA_INTEGRATION_TEST_BACKLOG_TOKEN
        - STEDRA_INTEGRATION_TEST_GITHUB_TOKEN
      cli: [github:example/app, github:acme/app]
"""


@pytest.fixture
def issuer() -> FakeIssuer:
    return FakeIssuer()


@pytest.fixture
def client(home: Home, stedra_home: Path, issuer: FakeIssuer) -> Iterator[TestClient]:
    (stedra_home / "config.yml").write_text(CONFIG)
    verifier = TokenVerifier(issuer.issuer, ["stedra-desktop"], jwks=issuer.jwks)
    app = create_app(home, engines=EngineRegistry({"fake": FakeEngine()}), verifier=verifier)
    with TestClient(app) as c:
        yield c


def as_(issuer: FakeIssuer, sub: str, *, groups: tuple[str, ...] = ()) -> dict[str, str]:
    """Headers for a person signed in as ``sub`` (name: ``sub`` capitalised)."""
    token = issuer.token(sub, email=f"{sub}@example.com", name=sub.capitalize(), groups=groups)
    return {"Authorization": f"Bearer {token}"}


def uid(sub: str) -> str:
    return f"https://dex.test|{sub}"


@pytest.fixture
def admin(issuer: FakeIssuer) -> dict[str, str]:
    return as_(issuer, "root", groups=("stedra-admins",))


@pytest.fixture
def repo(client: TestClient, git_repo: Path, admin: dict[str, str]) -> str:
    for name, body in (("demo", DEMO), ("gated", GATED)):
        folder = git_repo / ".stedra" / "workflows" / name
        folder.mkdir(parents=True)
        (folder / "workflow.yml").write_text(body)
    response = client.post("/repos", json={"path": str(git_repo), "name": "app"}, headers=admin)
    assert response.status_code == 201, response.text
    return "app"


def ok(response: Any, status: int = 200) -> Any:
    assert response.status_code == status, response.text
    return response.json()


def grant(
    client: TestClient, issuer: FakeIssuer, admin: dict[str, str], sub: str, role: str
) -> dict[str, str]:
    """Sign ``sub`` in, give them ``role`` on app; their headers."""
    headers = as_(issuer, sub)
    ok(client.get("/me", headers=headers))
    ok(put_member(client, uid(sub), role, admin))
    return headers


def put_member(client: TestClient, user: str, role: str, headers: dict[str, str]) -> Any:
    """``PUT /repos/app/members/{user}`` (a user id or an email) with ``{"role": role}``."""
    return client.put(f"/repos/app/members/{user}", json={"role": role}, headers=headers)


def wait(client: TestClient, run_id: str, *statuses: str, timeout: float = 20) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while True:
        detail: dict[str, Any] = ok(client.get(f"/runs/{run_id}", params={}, headers=SERVICE))
        if detail["status"] in statuses:
            return detail
        assert time.monotonic() < deadline, detail
        time.sleep(0.05)


def wait_turn(client: TestClient, run_id: str, turn: int) -> dict[str, Any]:
    deadline = time.monotonic() + 20
    while True:
        detail = wait(client, run_id, "paused", "failed", "completed")
        waiting = detail["waiting"] or {}
        if waiting.get("kind") == "message" and waiting.get("turn") == turn:
            return detail
        assert detail["status"] != "completed", detail
        assert time.monotonic() < deadline, detail
        time.sleep(0.05)


SERVICE = {"Authorization": f"Bearer {TOKEN}"}


def db_of(client: TestClient) -> Database:
    db: Database = client.app.state.server.db  # type: ignore[attr-defined]
    return db


def started_by(client: TestClient, run_id: str) -> str | None:
    run = store.get(db_of(client), Run, run_id)
    return run.started_by if run is not None else None


def events(client: TestClient, run_id: str) -> list[dict[str, Any]]:
    page = ok(client.get(f"/runs/{run_id}/events", headers=SERVICE))
    return list(page["events"])


def audit_entries(
    client: TestClient, headers: dict[str, str], **params: object
) -> list[dict[str, Any]]:
    body = ok(client.get("/audit", params=params, headers=headers))  # type: ignore[arg-type]
    return list(body["entries"])


# ----------------------------------------------------------------- sign-in


def test_no_token_is_401(client: TestClient) -> None:
    response = client.get("/repos")
    assert response.status_code == 401 and response.json() == {"detail": "sign in required"}


def test_expired_token_is_401_not_local(client: TestClient, issuer: FakeIssuer) -> None:
    expired = issuer.token("alice", exp_in=-3600)
    response = client.get("/me", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401
    assert response.json()["detail"].startswith("invalid token: ")


def test_server_info_needs_no_auth(client: TestClient) -> None:
    info = ok(client.get("/server"))
    assert info["name"] == "Stedra" and info["version"]
    assert info["auth"] == {
        "enabled": True,
        "issuer": "https://dex.test",
        "client_id": "stedra-desktop",
    }


def test_me_lists_roles(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    headers = grant(client, issuer, admin, "alice", "tech_lead")
    me = ok(client.get("/me", headers=headers))
    assert me == {
        "id": uid("alice"),
        "name": "Alice",
        "email": "alice@example.com",
        "admin": False,
        "kind": "person",
        "repos": {"app": "tech_lead"},
    }


def test_admin_group_gives_admin(client: TestClient, admin: dict[str, str]) -> None:
    me = ok(client.get("/me", headers=admin))
    assert me["admin"] is True and me["kind"] == "person" and me["repos"] == {}


def test_repo_settings_no_longer_exposes_backlog_provider_selection(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    settings = ok(client.get(f"/repos/{repo}/settings", headers=admin))
    assert "backlog_providers" not in settings

    retired = client.put(
        f"/repos/{repo}/settings",
        json={"backlog_providers": ["planning"]},
        headers=admin,
    )
    assert retired.status_code == 422


def test_workflow_validation_requires_admin(
    client: TestClient, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    yaml_text = "workflow: {id: copy, name: Copy}\nsteps:\n  - id: test\n    run: echo ok\n"
    ordinary = as_(issuer, "alice")
    assert (
        client.post("/workflows/validate", json={"yaml": yaml_text}, headers=ordinary).status_code
        == 403
    )
    assert (
        client.post("/workflows/validate", json={"yaml": yaml_text}, headers=admin).status_code
        == 200
    )


def test_workflow_publishing_requires_admin(
    client: TestClient, issuer: FakeIssuer, admin: dict[str, str], stedra_home: Path
) -> None:
    yaml_text = (
        "workflow: {id: automated-copy, name: Automated copy}\n"
        "steps:\n  - id: test\n    run: echo ok\n"
    )
    ordinary = as_(issuer, "alice")
    body = {"yaml": yaml_text, "based_on": "automated"}
    assert client.post("/workflows", json=body, headers=ordinary).status_code == 403
    created = ok(client.post("/workflows", json=body, headers=admin), 201)
    assert (
        client.put(
            "/workflows/automated-copy",
            json={
                "yaml": yaml_text,
                "revision": created["revision"],
            },
            headers=ordinary,
        ).status_code
        == 403
    )
    rows = audit.query(db_of(client), repo_ids=None, action="publish_workflow")
    assert len(rows) == 1
    assert rows[0].actor_id == uid("root")
    assert rows[0].detail == {"workflow_id": "automated-copy", "source": "builtin_copy"}
    assert (stedra_home / "workflows" / "automated-copy" / "workflow.yml").exists()
    assert (
        client.delete(
            "/workflows/automated-copy",
            params={"revision": created["revision"]},
            headers=ordinary,
        ).status_code
        == 403
    )
    ok(
        client.delete(
            "/workflows/automated-copy",
            params={"revision": created["revision"]},
            headers=admin,
        )
    )
    deleted = audit.query(db_of(client), repo_ids=None, action="delete_workflow")
    assert len(deleted) == 1
    assert deleted[0].detail == {"workflow_id": "automated-copy"}
    assert not (stedra_home / "workflows" / "automated-copy").exists()


def test_shared_token_acts_as_service(client: TestClient, git_repo: Path) -> None:
    me = ok(client.get("/me", headers=SERVICE))
    assert (me["id"], me["name"], me["admin"], me["kind"]) == (
        "service",
        "service",
        True,
        "service",
    )
    ok(client.post("/repos", json={"path": str(git_repo)}, headers=SERVICE), 201)
    rows = audit.query(db_of(client), repo_ids=None, action="add_repo")
    assert [(r.actor_id, r.actor_name) for r in rows] == [("service", "service")]


def test_sign_in_audited_once_a_day(client: TestClient, issuer: FakeIssuer) -> None:
    headers = as_(issuer, "alice")
    ok(client.get("/me", headers=headers))
    ok(client.get("/me", headers=headers))
    db = db_of(client)
    assert len(audit.query(db, repo_ids=None, action="sign_in")) == 1
    yesterday = format_ts(utcnow() - timedelta(days=1))
    db.execute("UPDATE users SET last_seen = ? WHERE id = ?", (yesterday, uid("alice")))
    ok(client.get("/me", headers=headers))
    signed = audit.query(db, repo_ids=None, action="sign_in")
    assert [r.actor_id for r in signed] == [uid("alice"), uid("alice")]


# ------------------------------------------------------------------- roles


def gated_run(client: TestClient, headers: dict[str, str]) -> str:
    body = {"workflow": "gated", "inputs": {"spec": "x"}}
    run_id = str(ok(client.post("/repos/app/runs", json=body, headers=headers), 202)["run_id"])
    wait(client, run_id, "paused")
    return run_id


def test_member_cannot_decide_gate(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    headers = grant(client, issuer, admin, "bob", "member")
    run_id = gated_run(client, headers)
    refused = client.post(
        f"/runs/{run_id}/gates/review", json={"choice": "approve"}, headers=headers
    )
    assert refused.status_code == 403
    assert refused.json() == {"detail": "Approving needs the Tech lead role on app"}
    denied = [r for r in audit.query(db_of(client), repo_ids=None) if r.result == "denied"]
    assert len(denied) == 1
    assert (denied[0].actor_id, denied[0].action) == (uid("bob"), "denied:approve")
    # nor through resume with a choice
    resumed = client.post(f"/runs/{run_id}/resume", json={"choice": "approve"}, headers=headers)
    assert resumed.status_code == 403


def test_tech_lead_can_decide_gate(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    headers = grant(client, issuer, admin, "carol", "tech_lead")
    run_id = gated_run(client, headers)
    ok(
        client.post(f"/runs/{run_id}/gates/review", json={"choice": "approve"}, headers=headers),
        202,
    )
    wait(client, run_id, "completed")
    decided = audit.query(db_of(client), repo_ids=None, action="decide_gate")
    assert [(r.actor_name, r.run_id) for r in decided] == [("Carol", run_id)]


@pytest.mark.parametrize("route", ["gates", "resume"])
def test_gate_decision_waits_for_the_paused_task(
    client: TestClient,
    repo: str,
    issuer: FakeIssuer,
    admin: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    route: str,
) -> None:
    """Deciding a gate (at /gates or /resume) first settles the task that paused the run,
    so a second task never starts while the first is still returning."""
    headers = grant(client, issuer, admin, "carol", "tech_lead")
    run_id = gated_run(client, headers)
    server = client.app.state.server  # type: ignore[attr-defined]
    calls: list[str] = []
    settle, launch = server.settle, server.launch

    async def settling(rid: str) -> None:
        calls.append(f"settle {rid}")
        await settle(rid)

    async def launching(runner: Any, rid: str) -> None:
        calls.append(f"launch {rid}")
        await launch(runner, rid)

    monkeypatch.setattr(server, "settle", settling)
    monkeypatch.setattr(server, "launch", launching)
    path = f"/runs/{run_id}/gates/review" if route == "gates" else f"/runs/{run_id}/resume"
    ok(client.post(path, json={"choice": "approve"}, headers=headers), 202)
    assert calls == [f"settle {run_id}", f"launch {run_id}"]
    wait(client, run_id, "completed")


@pytest.mark.parametrize("name", ["test_command", "allowed_tools"])
def test_member_cannot_set_repo_owned_inputs(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str], name: str
) -> None:
    """The repo's test command and allowed tools are a Superuser's: a Member can't pass
    them as run inputs on any route."""
    headers = grant(client, issuer, admin, "bob", "member")
    paused = gated_run(client, headers)
    inputs = {"spec": "x", name: "rm -rf /"}
    tries = [
        client.post(
            "/repos/app/runs", json={"workflow": "demo", "inputs": inputs}, headers=headers
        ),
        client.post("/repos/app/builds", json={"spec": "x", "inputs": inputs}, headers=headers),
        client.post(f"/runs/{paused}/resume", json={"inputs": {name: "*"}}, headers=headers),
    ]
    for refused in tries:
        assert refused.status_code == 403, refused.text
        assert refused.json() == {
            "detail": "Changing repo settings needs the Superuser role on app"
        }
    denied = audit.query(db_of(client), repo_ids=None, action="denied:repo_settings")
    assert [(r.actor_id, r.result) for r in denied] == [(uid("bob"), "denied")] * 3
    db = db_of(client)
    assert len(audit.query(db, repo_ids=None, action="start_run")) == 1  # the gated run only
    assert audit.query(db, repo_ids=None, action="start_build") == []
    assert audit.query(db, repo_ids=None, action="resume_run") == []
    boss = grant(client, issuer, admin, "sue", "superuser")
    body = {"workflow": "demo", "inputs": inputs}
    assert client.post("/repos/app/runs", json=body, headers=boss).status_code != 403


def test_answering_a_gate_in_advance_needs_the_role_that_decides_it(
    client: TestClient, repo: str, git_repo: Path, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    folder = git_repo / ".stedra" / "workflows"
    for name, body in (
        (
            "inner",
            "workflow: {id: inner, name: Inner}\ninputs: {verdict: {type: string, default: ''}}\n"
            "steps:\n  - {id: ok, type: gate, message: Decide, options: [approve, reject],"
            " verdict_input: verdict}\n",
        ),
        (
            "outer",
            "workflow: {id: outer, name: Outer}\ninputs:\n  decided: {type: string, default: ''}\n"
            "  other: {type: string, default: ''}\nsteps:\n  - {id: call, type: workflow,"
            " workflow: inner, input: {verdict: '{{ inputs.decided }}'}}\n",
        ),
    ):
        (folder / name).mkdir()
        (folder / name / "workflow.yml").write_text(body)
    member = grant(client, issuer, admin, "mia", "member")
    lead = grant(client, issuer, admin, "leo", "tech_lead")

    def start(headers: dict[str, str], workflow: str, **inputs: str) -> Any:
        body = {"workflow": workflow, "inputs": inputs}
        return client.post("/repos/app/runs", json=body, headers=headers)

    refused = start(member, "inner", verdict="approve")
    assert refused.status_code == 403, refused.text
    assert start(member, "outer", decided="approve").status_code == 403
    waiting = ok(start(member, "outer", decided="", other="x"), 202)["run_id"]
    wait(client, waiting, "paused")
    resumed = client.post(
        f"/runs/{waiting}/resume", json={"inputs": {"decided": "approve"}}, headers=member
    )
    assert resumed.status_code == 403
    done = ok(start(lead, "outer", decided="approve"), 202)["run_id"]
    wait(client, done, "completed")


def test_view_needs_no_role(client: TestClient, repo: str, issuer: FakeIssuer) -> None:
    stranger = as_(issuer, "eve")
    assert [r["name"] for r in ok(client.get("/repos", headers=stranger))] == ["app"]
    refused = client.post("/repos/app/runs", json={"workflow": "demo"}, headers=stranger)
    assert refused.status_code == 403
    assert refused.json() == {"detail": "Changing work needs the Member role on app"}


def test_role_removed_is_refused_next_request(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    headers = grant(client, issuer, admin, "bob", "member")
    run_id = gated_run(client, headers)
    ok(client.delete(f"/repos/app/members/{uid('bob')}", headers=admin))
    assert client.post(f"/runs/{run_id}/abort", headers=headers).status_code == 403


def test_only_admin_registers_repos(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str], git_repo: Path
) -> None:
    boss = grant(client, issuer, admin, "sue", "superuser")
    refused = client.delete("/repos/app", headers=boss)
    assert refused.status_code == 403
    assert refused.json() == {"detail": "This needs the Admin role"}


def test_start_run_writes_audit_row(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    headers = grant(client, issuer, admin, "bob", "member")
    body = {"workflow": "demo", "inputs": {"spec": "todo"}}
    started = ok(client.post("/repos/app/runs", json=body, headers=headers), 202)
    assert started_by(client, started["run_id"]) == "Bob"
    rows = audit.query(db_of(client), repo_ids=None, action="start_run")
    assert len(rows) == 1
    row = rows[0]
    assert (row.actor_id, row.actor_name, row.run_id, row.result) == (
        uid("bob"), "Bob", started["run_id"], "ok"
    )  # fmt: skip
    assert row.repo_id is not None and row.detail == {"workflow": "demo"}
    wait(client, started["run_id"], "completed")


def test_fallback_audit_is_visible_to_run_viewers_and_respects_filters(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    alice = grant(client, issuer, admin, "alice", "member")
    started = ok(
        client.post(
            "/repos/app/runs",
            json={"workflow": "demo", "inputs": {"spec": "todo"}},
            headers=alice,
        ),
        202,
    )
    run_id = started["run_id"]
    wait(client, run_id, "completed")
    assert ok(client.get(f"/runs/{run_id}", headers=alice))["id"] == run_id

    app_id = db_of(client).execute("SELECT id FROM repos WHERE name = 'app'").fetchone()["id"]
    fallback_rows = [
        audit.record(
            db_of(client),
            actor_id="stedra",
            actor_name="Stedra",
            action="execution_fallback",
            repo_id=app_id,
            work_item_id=work_item_id,
            run_id=run_id,
            detail={
                "kind": "model",
                "engine": "copilot",
                "requested": "unsupported",
                "effective": "auto",
                "reason": "unavailable",
            },
        )
        for work_item_id in ("CB-7", "CB-8", "CB-7")
    ]
    unrelated_system = audit.record(
        db_of(client),
        actor_id="stedra",
        actor_name="Stedra",
        action="system_maintenance",
        repo_id=app_id,
        run_id=run_id,
    )
    unlinked_fallback = audit.record(
        db_of(client),
        actor_id="stedra",
        actor_name="Stedra",
        action="execution_fallback",
        repo_id=app_id,
    )
    another_person = audit.record(
        db_of(client),
        actor_id=uid("bob"),
        actor_name="Bob",
        action="ordinary_change",
        repo_id=app_id,
    )
    own_entry = audit.record(
        db_of(client),
        actor_id=uid("alice"),
        actor_name="Alice",
        action="own_change",
        repo_id=app_id,
    )

    shown = audit_entries(client, alice)
    shown_ids = {row["id"] for row in shown}
    fallback_ids = {row.id for row in fallback_rows}
    assert fallback_ids <= shown_ids
    assert unrelated_system.id not in shown_ids
    assert unlinked_fallback.id not in shown_ids
    assert another_person.id not in shown_ids
    assert own_entry.id in shown_ids
    assert next(row for row in shown if row["id"] == own_entry.id)["actor_id"] == uid("alice")

    assert {row["id"] for row in audit_entries(client, alice, repo="app")} >= fallback_ids
    assert {row["id"] for row in audit_entries(client, alice, user="stedra")} == fallback_ids
    assert {
        row["id"] for row in audit_entries(client, alice, repo="app", user="stedra")
    } == fallback_ids
    assert not {row["id"] for row in audit_entries(client, alice, user=uid("alice"))} & fallback_ids
    assert audit_entries(client, alice, user=uid("bob")) == []
    assert {
        row["id"] for row in audit_entries(client, alice, action="execution_fallback")
    } == fallback_ids
    assert audit_entries(client, alice, action="ordinary_change") == []
    assert {row["id"] for row in audit_entries(client, alice, work_item="cb-7")} == {
        fallback_rows[0].id,
        fallback_rows[2].id,
    }
    assert audit_entries(client, alice, work_item="CB-99") == []
    assert audit_entries(client, alice, since=(utcnow() + timedelta(days=1)).isoformat()) == []
    assert audit_entries(client, alice, until="2000-01-01T00:00:00Z") == []

    first = ok(
        client.get(
            "/audit",
            params={"action": "execution_fallback", "limit": 2},
            headers=alice,
        )
    )
    second = ok(
        client.get(
            "/audit",
            params={
                "action": "execution_fallback",
                "limit": 2,
                "before": first["next"],
            },
            headers=alice,
        )
    )
    paged = [row["id"] for row in first["entries"] + second["entries"]]
    assert set(paged) == fallback_ids and len(paged) == len(set(paged))
    assert first["next"] == first["entries"][-1]["id"] and second["next"] is None


# ----------------------------------------------------------------- members


def test_only_admin_names_superuser(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    boss = grant(client, issuer, admin, "sue", "superuser")
    new = "new@example.com"
    refused = put_member(client, new, "superuser", boss)
    assert refused.status_code == 403
    assert refused.json() == {"detail": "This needs the Admin role"}
    ok(put_member(client, new, "tech_lead", boss))
    ok(put_member(client, new, "superuser", admin))
    lead = grant(client, issuer, admin, "carol", "tech_lead")
    refused = put_member(client, new, "member", lead)
    assert refused.json() == {"detail": "Managing members needs the Superuser role on app"}
    bad = client.put(f"/repos/app/members/{uid('carol')}", json={"role": "boss"}, headers=admin)
    assert bad.status_code == 422
    extra = {"role": "member", "user_id": uid("carol")}  # the old body-addressed shape
    assert client.put(f"/repos/app/members/{new}", json=extra, headers=admin).status_code == 422
    assert client.put("/repos/app/members", json=extra, headers=admin).status_code == 405
    set_rows = audit.query(db_of(client), repo_ids=None, action="member_set")
    assert len(set_rows) == 4  # sue, the email (twice), carol
    assert set_rows[0].detail == {"user_id": uid("carol"), "email": None, "role": "tech_lead"}


def test_member_put_addresses_user_id_or_email(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    """``{user}`` is a signed-in user's id or an email; another id is 404, not audited."""
    ok(client.get("/me", headers=as_(issuer, "bob")))
    by_id = ok(put_member(client, uid("bob"), "member", admin))
    assert (by_id["user_id"], by_id["role"]) == (uid("bob"), "member")
    by_email = ok(put_member(client, "Bob@Example.com", "tech_lead", admin))  # verified owner
    assert (by_email["user_id"], by_email["role"]) == (uid("bob"), "tech_lead")
    pending = ok(put_member(client, "eve@example.com", "member", admin))
    assert (pending["user_id"], pending["email"]) == (None, "eve@example.com")
    missing = put_member(client, uid("nobody"), "member", admin)
    assert missing.status_code == 404, missing.text
    assert len(audit.query(db_of(client), repo_ids=None, action="member_set")) == 3


def test_only_admin_changes_a_superusers_role(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    boss = grant(client, issuer, admin, "sue", "superuser")
    refused = put_member(client, uid("sue"), "tech_lead", boss)
    assert refused.status_code == 403
    assert refused.json() == {"detail": "This needs the Admin role"}
    grant(client, issuer, admin, "sam", "superuser")
    peer = put_member(client, uid("sam"), "member", boss)
    assert peer.status_code == 403
    roles = {m["user_id"]: m["role"] for m in ok(client.get("/repos/app/members", headers=boss))}
    assert roles == {uid("sue"): "superuser", uid("sam"): "superuser"}
    # by email too
    assert put_member(client, "SAM@example.com", "member", boss).status_code == 403


def test_admin_demotes_the_last_superuser(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    grant(client, issuer, admin, "sue", "superuser")
    ok(put_member(client, uid("sue"), "member", admin))
    roles = [(m["user_id"], m["role"]) for m in ok(client.get("/repos/app/members", headers=admin))]
    assert roles == [(uid("sue"), "member")]


def test_last_superuser_kept(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    boss = grant(client, issuer, admin, "sue", "superuser")
    kept = client.delete(f"/repos/app/members/{uid('sue')}", headers=boss)
    assert kept.status_code == 409
    assert kept.json() == {"detail": "app would be left without a Superuser"}
    ok(client.delete(f"/repos/app/members/{uid('sue')}", headers=admin))
    assert ok(client.get("/repos/app/members", headers=admin)) == []
    removed = audit.query(db_of(client), repo_ids=None, action="member_remove")
    assert [r.actor_name for r in removed] == ["Root"]


def test_pending_email_member_binds_on_sign_in(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    ok(put_member(client, "Dana@Example.com", "member", admin))
    pending = ok(client.get("/repos/app/members", headers=admin))
    assert [(m["email"], m["pending"]) for m in pending] == [("dana@example.com", True)]
    me = ok(client.get("/me", headers=as_(issuer, "dana")))
    assert me["repos"] == {"app": "member"}
    bound = ok(client.get("/repos/app/members", headers=admin))
    assert [(m["user_id"], m["pending"]) for m in bound] == [(uid("dana"), False)]


def test_unverified_email_sign_in_leaves_member_pending(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    ok(put_member(client, "dana@example.com", "superuser", admin))
    for verified in (False, None):  # said false, or not said
        token = issuer.token("mallory", email="dana@example.com", email_verified=verified)
        me = ok(client.get("/me", headers={"Authorization": f"Bearer {token}"}))
        assert me["repos"] == {}
    pending = ok(client.get("/repos/app/members", headers=admin))
    assert [(m["email"], m["pending"]) for m in pending] == [("dana@example.com", True)]


def test_removing_no_member_is_404_and_not_audited(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    for who in (uid("nobody"), "nobody@example.com"):
        missing = client.delete(f"/repos/app/members/{who}", headers=admin)
        assert missing.status_code == 404, missing.text
    assert audit.query(db_of(client), repo_ids=None, action="member_remove") == []
    ok(put_member(client, "dana@example.com", "member", admin))
    ok(client.delete("/repos/app/members/dana@example.com", headers=admin))
    assert len(audit.query(db_of(client), repo_ids=None, action="member_remove")) == 1


def test_users_needs_a_superuser(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    member = grant(client, issuer, admin, "bob", "member")
    refused = client.get("/users", headers=member)
    assert refused.json() == {"detail": "Managing members needs the Superuser role"}
    boss = grant(client, issuer, admin, "sue", "superuser")
    users = ok(client.get("/users", headers=boss))
    assert [u["id"] for u in users] == [uid("bob"), uid("root"), uid("sue")]
    assert set(users[0]) == {"id", "name", "email", "last_seen"}


# ---------------------------------------------------------------- no auth


def test_no_auth_configured_unchanged(home: Home, stedra_home: Path) -> None:
    (stedra_home / "config.yml").write_text("defaults: {engine: fake}\n")
    app = create_app(home, engines=EngineRegistry({"fake": FakeEngine()}))
    with TestClient(app) as c:
        assert ok(c.get("/repos")) == []
        me = ok(c.get("/me"))
        assert (me["id"], me["name"], me["admin"], me["kind"]) == ("local", "local", True, "local")
        assert ok(c.get("/server"))["auth"] == {"enabled": False, "issuer": None, "client_id": None}


def test_cors_only_when_configured(home: Home, stedra_home: Path) -> None:
    preflight = {"Origin": "https://stedra.test", "Access-Control-Request-Method": "GET"}
    (stedra_home / "config.yml").write_text("defaults: {engine: fake}\n")
    with TestClient(create_app(home, engines=EngineRegistry({}))) as c:
        assert "access-control-allow-origin" not in c.options("/repos", headers=preflight).headers
    (stedra_home / "config.yml").write_text("server: {cors_origins: ['https://stedra.test']}\n")
    with TestClient(create_app(home, engines=EngineRegistry({}))) as c:
        allowed = c.options("/repos", headers=preflight)
        assert allowed.headers["access-control-allow-origin"] == "https://stedra.test"
        page = c.get("/health", headers={"Origin": "https://stedra.test"})
        exposed = page.headers["access-control-expose-headers"].lower().split(", ")
        assert set(exposed) == {"x-next-before", "content-disposition"}
