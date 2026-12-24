"""The work item API: create, list, act, audit and who may, over a fake Dex.

``automated`` (and the bug workflow) are shadowed in the test repo by small shell ones, so
runs finish in well under a second.
"""

from __future__ import annotations

import textwrap
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from stedra.access import audit
from stedra.access import settings as access_settings
from stedra.access.models import RepoSettings
from stedra.access.oidc import TokenVerifier
from stedra.api.app import create_app
from stedra.core import store
from stedra.core.home import Home
from stedra.core.models import Feature
from stedra.engines.fake import FakeEngine, Script
from stedra.engines.registry import EngineRegistry
from stedra.repos import git, registry
from stedra.runner.state import RunFiles
from stedra.workitems import assessment
from tests.unit.oidc_helpers import FakeIssuer
from tests.unit.test_api_access import CONFIG, as_, db_of, grant, ok, started_by, uid

QUICK = """
workflow: {id: automated, name: Automated}
inputs:
  spec: {type: string, required: true}
steps:
  - {id: one, run: "echo one"}
  - {id: two, run: "echo two"}
"""
GATED = """
workflow: {id: automated, name: Automated}
inputs:
  spec: {type: string, required: true}
steps:
  - {id: one, run: "echo one"}
  - {id: review, type: gate, message: "Ship it?", options: [approve, reject]}
  - {id: last, run: "echo last"}
"""
SLOW = """
workflow: {id: automated, name: Automated}
inputs:
  spec: {type: string, required: true}
steps:
  - {id: one, run: "sleep 30"}
  - {id: two, run: "echo two"}
"""
BASE = "/repos/app/work-items"
NEW = {"type": "feature", "title": "Todo app", "spec": "build a todo app"}


@pytest.fixture
def issuer() -> FakeIssuer:
    return FakeIssuer()


@pytest.fixture
def admin(issuer: FakeIssuer) -> dict[str, str]:
    return as_(issuer, "root", groups=("stedra-admins",))


@pytest.fixture
def make_client(home: Home, stedra_home: Path, issuer: FakeIssuer) -> Callable[[], TestClient]:
    (stedra_home / "config.yml").write_text(CONFIG)
    verifier = TokenVerifier(issuer.issuer, ["stedra-desktop"], jwks=issuer.jwks)

    def build() -> TestClient:
        engines = EngineRegistry({"fake": FakeEngine({})})
        return TestClient(create_app(home, engines=engines, verifier=verifier))

    return build


@pytest.fixture
def client(make_client: Callable[[], TestClient]) -> Iterator[TestClient]:
    with make_client() as c:
        yield c


@pytest.fixture
def install(git_repo: Path) -> Callable[[str], None]:
    def write(body: str) -> None:
        folder = git_repo / ".stedra" / "workflows" / "automated"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "workflow.yml").write_text(textwrap.dedent(body))

    write(QUICK)
    return write


@pytest.fixture
def repo(
    client: TestClient, git_repo: Path, admin: dict[str, str], install: Callable[[str], None]
) -> str:
    response = client.post("/repos", json={"path": str(git_repo), "name": "app"}, headers=admin)
    assert response.status_code == 201, response.text
    return "app"


def status_of(client: TestClient, headers: dict[str, str], key: str, *want: str) -> dict[str, Any]:
    deadline = time.monotonic() + 20
    while True:
        item: dict[str, Any] = ok(client.get(f"{BASE}/{key}", headers=headers))
        if item["status"] in want:
            return item
        assert time.monotonic() < deadline, {k: item[k] for k in ("status", "reason", "run_ids")}
        time.sleep(0.05)


def test_create_and_list(client: TestClient, repo: str, admin: dict[str, str]) -> None:
    first = ok(client.post(BASE, json=NEW, headers=admin), 201)
    second = ok(
        client.post(BASE, json={**NEW, "type": "bug", "title": "Crash", "priority": "P0"},
                    headers=admin),
        201,
    )  # fmt: skip
    assert (first["key"], first["status"], first["label"]) == ("CB-1", "pending", "feat/")
    assert (second["key"], second["priority"], second["workflow"]) == ("CB-2", "P0", "bugfix")
    listed = ok(client.get(BASE, headers=admin))
    assert [i["key"] for i in listed] == ["CB-2", "CB-1"]
    assert ok(client.get(BASE, params={"type": "bug"}, headers=admin))[0]["key"] == "CB-2"
    blank = client.post(BASE, json={**NEW, "spec": "  "}, headers=admin)
    assert blank.status_code == 422
    created = audit.query(db_of(client), repo_ids=None, action="work_item_create")
    assert sorted(r.work_item_id or "" for r in created) == ["CB-1", "CB-2"]


def test_create_and_start(client: TestClient, repo: str, admin: dict[str, str]) -> None:
    made = ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    assert "start_error" not in made or made["start_error"] is None
    done = status_of(client, admin, "CB-1", "completed")
    assert done["run_id"] == made["run_id"] and done["run_id"]
    actions = [r.action for r in audit.query(db_of(client), repo_ids=None, work_item_id="CB-1")]
    assert actions == ["work_item_start", "work_item_create"]


def test_change_assessment_uses_current_refs(
    client: TestClient, repo: str, admin: dict[str, str], git_repo: Path,
    run_git: Callable[..., str],
) -> None:
    ok(client.post(BASE, json=NEW, headers=admin), 201)
    endpoint = f"{BASE}/CB-1/change-assessment"
    pending = ok(client.get(endpoint, headers=admin))
    assert pending["version"] == 1 and pending["merge"]["status"] == "unknown"
    assert pending["merge"]["reason"]
    assert pending["blast_radius"]["status"] == "unknown"
    assert pending["production_disruption"]["status"] == "unknown"
    assert client.get(f"{BASE}/CB-404/change-assessment", headers=admin).status_code == 404

    ok(client.post(f"{BASE}/CB-1/start", headers=admin))
    item = status_of(client, admin, "CB-1", "completed")
    feature = store.get(db_of(client), Feature, item["feature_id"])
    assert feature is not None and feature.worktree_path is not None
    worktree = Path(feature.worktree_path)
    (worktree / "feature.txt").write_text("feature\n")
    run_git(worktree, "add", "feature.txt")
    run_git(worktree, "commit", "-qm", "feature")
    feature_head = run_git(worktree, "rev-parse", "HEAD")
    first = ok(client.get(endpoint, headers=admin))
    assert first["merge"]["status"] == "fast_forward"
    assert first["merge"]["feature_sha"] == feature_head
    assert first["merge"]["uncommitted_changes"] is False

    (git_repo / "default.txt").write_text("default\n")
    run_git(git_repo, "add", "default.txt")
    run_git(git_repo, "commit", "-qm", "default moved")
    current = ok(client.get(endpoint, headers=admin))
    assert current["merge"]["status"] == "diverged"
    assert current["merge"]["target_sha"] == run_git(git_repo, "rev-parse", "main")
    assert current["merge"]["feature_sha"] == feature_head
    assert current["merge"]["trial"] == "clean"
    assert "change_assessment" not in ok(client.get(BASE, headers=admin))[0]


def test_change_assessment_surfaces_git_errors(
    client: TestClient, repo: str, admin: dict[str, str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    ok(client.post(BASE, json=NEW, headers=admin), 201)

    def broken(*_args: object) -> assessment.MergeAssessment:
        raise git.GitError(["merge-tree"], 128, "trial failed")

    monkeypatch.setattr(assessment, "assess_merge", broken)
    response = client.get(f"{BASE}/CB-1/change-assessment", headers=admin)
    assert response.status_code == 503
    assert "trial failed" in response.json()["detail"]


def test_create_with_refused_start_keeps_item(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    bug = {**NEW, "type": "bug", "start": True}  # no test command set on the repo
    made = ok(client.post(BASE, json=bug, headers=admin), 201)
    assert made["start_error"] == "Set the repo's test command before starting a bug"
    assert made["status"] == "pending"
    shown = ok(client.get(f"{BASE}/CB-1", headers=admin))
    assert shown["start_error"] is None and shown["run_ids"] == []
    assert [e["action"] for e in shown["audit"]] == ["work_item_create"]


def test_mark_blocked_item_completed_persists_and_audits(
    client: TestClient,
    repo: str,
    issuer: FakeIssuer,
    admin: dict[str, str],
    install: Callable[[str], None],
) -> None:
    install("""
        workflow: {id: automated, name: Automated, verification_check: converged-check}
        inputs: {spec: {type: string, required: true}}
        steps:
          - {id: implement-remaining, prompt: verify}
          - id: converged-check
            run: printf '%s\\n' open_tasks '1:- [ ] T027 Verify Safari'
    """)
    engine = client.app.state.server.engines.get("fake")
    assert isinstance(engine, FakeEngine)
    engine.scripts = lambda *args: Script(
        [],
        final_text=(
            'STEDRA_VERIFICATION: [{"task_id":"T027","disposition":"blocked",'
            '"reason":"Safari automation is disabled","next_action":"Enable Safari automation"}]'
        ),
    )
    created = ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    blocked = status_of(client, admin, created["key"], "blocked")

    for body in ({}, {"reason": "  "}):
        response = client.post(f"{BASE}/{created['key']}/complete", json=body, headers=admin)
        assert response.status_code == 422

    viewer = as_(issuer, "eve")
    assert client.post(
        f"{BASE}/{created['key']}/complete",
        json={"reason": "close it"},
        headers=viewer,
    ).status_code == 403
    pending = ok(client.post(BASE, json=NEW, headers=admin), 201)
    assert client.post(
        f"{BASE}/{pending['key']}/complete",
        json={"reason": "close it"},
        headers=admin,
    ).status_code == 409

    completed = ok(client.post(
        f"{BASE}/{created['key']}/complete",
        json={"reason": "  prerequisite is intentionally deferred  "},
        headers=admin,
    ))
    assert completed["status"] == "completed"
    assert completed["run_ids"] == blocked["run_ids"]
    assert completed["verification"] == blocked["verification"]
    assert ok(client.get(f"{BASE}/{created['key']}", headers=admin))["status"] == "completed"
    counts = ok(client.get("/repos/app/dashboard", headers=admin))["counts"]
    assert counts["blocked"]["total"] == 0
    assert counts["completed"]["total"] == 1
    entry = audit.query(db_of(client), repo_ids=None, action="work_item_mark_completed")[0]
    assert entry.actor_id == uid("root")
    assert entry.run_id == blocked["run_id"]
    assert entry.detail == {"reason": "prerequisite is intentionally deferred"}


def test_search_by_key_and_title(client: TestClient, repo: str, admin: dict[str, str]) -> None:
    ok(client.post(BASE, json=NEW, headers=admin), 201)
    ok(client.post(BASE, json={**NEW, "title": "Login page"}, headers=admin), 201)

    def keys(q: str) -> list[str]:
        return [i["key"] for i in ok(client.get(BASE, params={"q": q}, headers=admin))]

    assert keys("cb-2") == ["CB-2"]
    assert keys("LOGIN") == ["CB-2"]
    assert keys("todo") == ["CB-1"]
    assert keys("zzz") == []


def test_filter_by_status(client: TestClient, repo: str, admin: dict[str, str]) -> None:
    ok(client.post(BASE, json=NEW, headers=admin), 201)
    ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    status_of(client, admin, "CB-2", "completed")

    def keys(status: str) -> list[str]:
        return [i["key"] for i in ok(client.get(BASE, params={"status": status}, headers=admin))]

    assert keys("pending") == ["CB-1"]
    assert keys("completed") == ["CB-2"]
    assert keys("buggy") == []
    assert client.get(BASE, params={"status": "bogus"}, headers=admin).status_code == 422


def test_queue_and_remove_preserves_item_and_blocks_auto_start(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    pending = ok(client.post(BASE, json={**NEW, "queued": False}, headers=admin), 201)
    queued = ok(client.post(BASE, json={**NEW, "queued": True}, headers=admin), 201)
    assert (pending["status"], queued["status"]) == ("pending", "queued")
    queued_items = ok(client.get(BASE, params={"status": "queued"}, headers=admin))
    assert [i["key"] for i in queued_items] == ["CB-2"]
    removed = ok(client.post(f"{BASE}/CB-2/remove-from-queue", headers=admin))
    assert removed["status"] == "pending" and removed["queued"] is False
    assert removed["start_mode"] == "manual" and removed["run_ids"] == []
    assert client.post(f"{BASE}/CB-2/remove-from-queue", headers=admin).status_code == 409
    assert ok(client.get(f"{BASE}/CB-2", headers=admin))["title"] == NEW["title"]
    actions = audit.query(db_of(client), repo_ids=None, action="work_item_remove_from_queue")
    assert actions[0].work_item_id == "CB-2"


def test_remove_from_queue_refuses_started_and_archived(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    ok(client.post(BASE, json={**NEW, "queued": True}, headers=admin), 201)
    ok(client.post(f"{BASE}/CB-1/archive", headers=admin))
    assert client.post(f"{BASE}/CB-1/remove-from-queue", headers=admin).status_code == 409
    ok(client.post(BASE, json={**NEW, "queued": True, "start": True}, headers=admin), 201)
    assert client.post(f"{BASE}/CB-2/remove-from-queue", headers=admin).status_code == 409


def test_archive_pending_preserves_status_and_blocks_work_until_unarchived(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    ok(client.post(BASE, json=NEW, headers=admin), 201)
    archived = ok(client.post(f"{BASE}/CB-1/archive", headers=admin))
    assert archived["archived"] is True and archived["status"] == "pending"
    assert ok(client.get(f"{BASE}/CB-1", headers=admin))["archived"] is True
    assert client.post(f"{BASE}/CB-1/archive", headers=admin).status_code == 409
    assert client.post(f"{BASE}/CB-1/start", headers=admin).status_code == 409
    assert client.patch(f"{BASE}/CB-1", json={"title": "Changed"}, headers=admin).status_code == 409
    assert client.delete(f"{BASE}/CB-1", headers=admin).status_code == 409
    restored = ok(client.post(f"{BASE}/CB-1/unarchive", headers=admin))
    assert restored["archived"] is False and restored["status"] == "pending"
    assert client.post(f"{BASE}/CB-1/unarchive", headers=admin).status_code == 409
    actions = audit.query(db_of(client), repo_ids=None, work_item_id="CB-1")
    assert [r.action for r in actions][:2] == [
        "work_item_unarchive",
        "work_item_archive",
    ]


def test_only_pending_or_stopped_can_be_archived(
    client: TestClient, repo: str, admin: dict[str, str], install: Callable[[str], None]
) -> None:
    ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    status_of(client, admin, "CB-1", "completed")
    assert client.post(f"{BASE}/CB-1/archive", headers=admin).status_code == 409
    install(SLOW)
    ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    ok(client.post(f"{BASE}/CB-2/abort", json={"reason": "not needed"}, headers=admin))
    status_of(client, admin, "CB-2", "stopped")
    stopped = ok(client.post(f"{BASE}/CB-2/archive", headers=admin))
    assert stopped["status"] == "stopped" and stopped["archived"] is True
    assert ok(client.post(f"{BASE}/CB-2/unarchive", headers=admin))["status"] == "stopped"


def test_archived_paused_item_must_be_unarchived_before_resuming(
    client: TestClient, repo: str, admin: dict[str, str], install: Callable[[str], None]
) -> None:
    install(SLOW.replace("sleep 30", "sleep 0.6"))
    ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    ok(client.post(f"{BASE}/CB-1/pause", headers=admin))
    status_of(client, admin, "CB-1", "stopped")
    archived = ok(client.post(f"{BASE}/CB-1/archive", headers=admin))
    assert archived["run_status"] == "paused"
    assert client.post(f"{BASE}/CB-1/resume", headers=admin).status_code == 409
    ok(client.post(f"{BASE}/CB-1/unarchive", headers=admin))
    ok(client.post(f"{BASE}/CB-1/resume", headers=admin))
    status_of(client, admin, "CB-1", "completed")


def test_archived_count_is_separate_from_pending(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    ok(client.post(BASE, json=NEW, headers=admin), 201)
    ok(client.post(f"{BASE}/CB-1/archive", headers=admin))
    counts = ok(client.get("/repos/app/dashboard", headers=admin))["counts"]
    assert counts["archived"]["total"] == 1 and counts["pending"]["total"] == 0
    ok(client.post(f"{BASE}/CB-1/unarchive", headers=admin))
    counts = ok(client.get("/repos/app/dashboard", headers=admin))["counts"]
    assert counts["archived"]["total"] == 0 and counts["pending"]["total"] == 1


def test_member_can_start(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    bob = grant(client, issuer, admin, "bob", "member")
    ok(client.post(BASE, json=NEW, headers=bob), 201)
    ok(client.post(f"{BASE}/CB-1/start", headers=bob))
    item = status_of(client, bob, "CB-1", "completed")
    assert item["created_by"] == "Bob"
    assert started_by(client, item["run_id"]) == "Bob"
    again = client.post(f"{BASE}/CB-1/start", headers=bob)
    assert again.status_code == 409


def test_viewer_without_role_cannot_start(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    ok(client.post(BASE, json=NEW, headers=admin), 201)
    eve = as_(issuer, "eve")
    assert len(ok(client.get(BASE, headers=eve))) == 1  # viewing needs no role
    refused = client.post(f"{BASE}/CB-1/start", headers=eve)
    assert refused.status_code == 403
    assert refused.json() == {"detail": "Changing work needs the Member role on app"}
    assert client.post(BASE, json=NEW, headers=eve).status_code == 403
    denied = [r for r in audit.query(db_of(client), repo_ids=None) if r.result == "denied"]
    assert len(denied) == 2


def test_edit_and_delete(client: TestClient, repo: str, admin: dict[str, str]) -> None:
    ok(client.post(BASE, json=NEW, headers=admin), 201)
    edited = ok(
        client.patch(f"{BASE}/CB-1", json={"title": "Better", "priority": "P1"}, headers=admin)
    )
    assert (edited["title"], edited["priority"], edited["spec"]) == (
        "Better", "P1", NEW["spec"]
    )  # fmt: skip
    assert client.patch(f"{BASE}/CB-1", json={"title": " "}, headers=admin).status_code == 422
    assert client.get(f"{BASE}/CB-9", headers=admin).status_code == 404
    ok(client.post(f"{BASE}/CB-1/start", headers=admin))
    status_of(client, admin, "CB-1", "completed")
    assert client.patch(f"{BASE}/CB-1", json={"title": "x"}, headers=admin).status_code == 409
    assert client.delete(f"{BASE}/CB-1", headers=admin).status_code == 409
    ok(client.post(BASE, json=NEW, headers=admin), 201)
    assert ok(client.delete(f"{BASE}/CB-2", headers=admin)) == {"deleted": "CB-2"}
    assert client.get(f"{BASE}/CB-2", headers=admin).status_code == 404


def test_pause_resume_flow(
    client: TestClient, repo: str, admin: dict[str, str], install: Callable[[str], None]
) -> None:
    install(SLOW.replace("sleep 30", "sleep 0.6"))
    ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    paused = ok(client.post(f"{BASE}/CB-1/pause", headers=admin))
    assert paused["key"] == "CB-1"
    stopped = status_of(client, admin, "CB-1", "stopped")
    assert stopped["reason"] == "paused by Root"
    ok(client.post(f"{BASE}/CB-1/resume", headers=admin))
    status_of(client, admin, "CB-1", "completed")
    actions = [r.action for r in audit.query(db_of(client), repo_ids=None, work_item_id="CB-1")]
    assert actions[:3] == ["work_item_resume", "work_item_pause", "work_item_start"]


def test_abort_needs_reason(
    client: TestClient, repo: str, admin: dict[str, str], install: Callable[[str], None]
) -> None:
    install(SLOW)
    ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    for body in ({"reason": "  "}, {}):
        assert client.post(f"{BASE}/CB-1/abort", json=body, headers=admin).status_code == 422
    ok(client.post(f"{BASE}/CB-1/abort", json={"reason": "wrong spec"}, headers=admin))
    item = status_of(client, admin, "CB-1", "stopped")
    assert item["reason"] == "wrong spec" and item["aborted_by"] == "Root"
    entry = audit.query(db_of(client), repo_ids=None, action="work_item_abort")[0]
    assert entry.detail == {"reason": "wrong spec"} and entry.run_id == item["run_id"]


def test_item_gate_needs_tech_lead(
    client: TestClient,
    repo: str,
    issuer: FakeIssuer,
    admin: dict[str, str],
    install: Callable[[str], None],
) -> None:
    install(GATED)
    bob = grant(client, issuer, admin, "bob", "member")
    carol = grant(client, issuer, admin, "carol", "tech_lead")
    ok(client.post(BASE, json={**NEW, "start": True}, headers=bob), 201)
    item = status_of(client, bob, "CB-1", "needs_attention")
    assert item["waiting_for"] == {"kind": "gate", "step_id": "review", "role": "tech_lead"}
    body = {"choice": "approve", "note": "looks fine"}
    refused = client.post(f"{BASE}/CB-1/gate", json=body, headers=bob)
    assert refused.status_code == 403
    assert refused.json() == {"detail": "Approving needs the Tech lead role on app"}
    assert (
        client.post(f"{BASE}/CB-1/gate", json={"choice": "maybe"}, headers=carol).status_code == 422
    )
    ok(client.post(f"{BASE}/CB-1/gate", json=body, headers=carol))
    status_of(client, carol, "CB-1", "completed")
    entry = audit.query(db_of(client), repo_ids=None, action="work_item_gate")[0]
    assert (entry.actor_id, entry.work_item_id, entry.run_id) == (
        uid("carol"), "CB-1", item["run_id"]
    )  # fmt: skip
    assert entry.detail == {"step_id": "review", "choice": "approve", "note": "looks fine"}
    nothing = client.post(f"{BASE}/CB-1/gate", json=body, headers=carol)
    assert nothing.status_code == 409


def test_skills_gate_requires_selected_eligible_skills(
    client: TestClient, repo: str, admin: dict[str, str], install: Callable[[str], None]
) -> None:
    install("""
        workflow: {id: automated, name: Automated}
        inputs:
          spec: {type: string, required: true}
          approved_skills: {type: string, default: ""}
        steps:
          - id: skills-list
            run: "echo '  - a/b@one: First skill'; echo '  - c/d@two: Second skill'"
          - {id: skills-gate, type: gate, message: "Choose skills", options: [install, reject]}
          - {id: last, run: "echo finished"}
    """)
    made = ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    item = status_of(client, admin, made["key"], "needs_attention")
    run_id = item["run_id"]
    waiting = ok(client.get(f"/runs/{run_id}", headers=admin))["waiting"]
    assert waiting["skills"] == [
        {"package": "a/b@one", "description": "First skill"},
        {"package": "c/d@two", "description": "Second skill"},
    ]
    endpoint = f"{BASE}/{made['key']}/gate"
    for selected in (None, [], ["a/b@one", "a/b@one"], ["unknown/repo@bad"]):
        response = client.post(
            endpoint, json={"choice": "install", "selected_skills": selected}, headers=admin
        )
        assert response.status_code == 422, response.text
    assert client.post(
        f"/runs/{run_id}/gates/skills-gate", json={"choice": "install"}, headers=admin
    ).status_code == 422
    assert client.post(
        f"/runs/{run_id}/resume", json={"choice": "install"}, headers=admin
    ).status_code == 422
    assert client.post(
        endpoint, json={"choice": "reject", "selected_skills": ["a/b@one"]}, headers=admin
    ).status_code == 422
    ok(client.post(
        endpoint, json={"choice": "install", "selected_skills": ["c/d@two"]}, headers=admin
    ))
    status_of(client, admin, made["key"], "completed")
    run_detail = ok(client.get(f"/runs/{run_id}", headers=admin))
    assert run_detail["inputs"]["approved_skills"] == "c/d@two"
    entry = audit.query(db_of(client), repo_ids=None, action="work_item_gate")[0]
    assert entry.detail["selected_skills"] == ["c/d@two"]


def test_item_detail_has_audit(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    bob = grant(client, issuer, admin, "bob", "member")
    ok(client.post(BASE, json=NEW, headers=bob), 201)
    ok(client.patch(f"{BASE}/CB-1", json={"spec": "other"}, headers=bob))
    ok(client.post(f"{BASE}/CB-1/start", headers=bob))
    shown = ok(client.get(f"{BASE}/CB-1", headers=bob))
    assert [(e["action"], e["actor_name"]) for e in shown["audit"]] == [
        ("work_item_start", "Bob"),
        ("work_item_edit", "Bob"),
        ("work_item_create", "Bob"),
    ]
    assert shown["audit"][0]["run_id"] == shown["run_id"]


def test_run_detail_returns_its_own_review_scores_and_legacy_runs_return_none(
    client: TestClient,
    repo: str,
    admin: dict[str, str],
    home: Home,
) -> None:
    reviewed = ok(client.post(BASE, json={**NEW, "title": "Reviewed"}, headers=admin), 201)
    ok(client.post(f"{BASE}/{reviewed['key']}/start", headers=admin))
    reviewed = status_of(client, admin, reviewed["key"], "completed")
    run_id = reviewed["run_id"]
    RunFiles(home.run_dir(run_id)).write_review_scores(
        {"code_quality": 86, "overall_risk": 22}
    )
    assert ok(client.get(f"/runs/{run_id}", headers=admin))["review_scores"] == {
        "code_quality": 86,
        "overall_risk": 22,
    }

    legacy = ok(client.post(BASE, json={**NEW, "title": "Legacy"}, headers=admin), 201)
    ok(client.post(f"{BASE}/{legacy['key']}/start", headers=admin))
    legacy = status_of(client, admin, legacy["key"], "completed")
    assert ok(client.get(f"/runs/{legacy['run_id']}", headers=admin))["review_scores"] is None


def test_restart_then_retry_resumes(
    make_client: Callable[[], TestClient],
    git_repo: Path,
    tmp_path: Path,
    admin: dict[str, str],
    install: Callable[[str], None],
) -> None:
    go = tmp_path / "go"  # once it exists the slow step returns at once
    install(SLOW.replace("sleep 30", f"[ -f {go} ] || sleep 30"))
    with make_client() as first:
        ok(first.post("/repos", json={"path": str(git_repo), "name": "app"}, headers=admin), 201)
        ok(first.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
        status_of(first, admin, "CB-1", "started")
    go.touch()
    with make_client() as second:
        item = ok(second.get(f"{BASE}/CB-1", headers=admin))
        assert item["status"] == "needs_attention"
        assert item["reason"] == "interrupted by a server restart"
        ok(second.post(f"{BASE}/CB-1/retry", headers=admin))
        done = status_of(second, admin, "CB-1", "completed")
        assert done["run_ids"] == item["run_ids"]  # the same run, resumed


def test_item_changes_run_on_the_event_loop() -> None:
    """Routes that change an item are async: they never run in a worker thread beside the
    scheduler and the runs (a thread's write from a stale read could undo a start)."""
    import inspect

    from fastapi.routing import APIRoute

    from stedra.api import routes_work_items

    changing = [
        r for r in routes_work_items.router.routes
        if isinstance(r, APIRoute) and r.methods - {"GET"}
    ]  # fmt: skip
    assert len(changing) == 13
    assert [r.name for r in changing if not inspect.iscoroutinefunction(r.endpoint)] == []


TOOLS_GATED = """
workflow: {id: automated, name: Automated}
inputs:
  spec: {type: string, required: true}
  allowed_tools: {type: string, default: ""}
steps:
  - {id: one, run: "echo one"}
  - {id: review, type: gate, message: "Ship it?", options: [approve, reject]}
  - {id: last, run: "echo last"}
"""


def test_resume_keeps_repo_owned_inputs_of_an_item_run(
    client: TestClient, repo: str, admin: dict[str, str], install: Callable[[str], None]
) -> None:
    """A work item's run takes its allowed tools from the repo's settings, even when a
    resume passes others."""
    install(TOOLS_GATED)
    body = {"allowed_tools": "Bash(npm test)"}
    ok(client.put("/repos/app/settings", json=body, headers=admin))
    ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    waiting = status_of(client, admin, "CB-1", "needs_attention")
    run_id = waiting["run_id"]
    resume = {"inputs": {"allowed_tools": "*"}, "choice": "approve"}
    ok(client.post(f"/runs/{run_id}/resume", json=resume, headers=admin), 202)
    status_of(client, admin, "CB-1", "completed")
    run = ok(client.get(f"/runs/{run_id}", headers=admin))
    assert run["inputs"]["allowed_tools"] == "Bash(npm test)"


def test_run_routes_on_an_item_run_land_in_its_audit(
    client: TestClient, repo: str, admin: dict[str, str], install: Callable[[str], None]
) -> None:
    """Gate decisions, resumes and aborts through /runs/{id} show in the item's audit, and
    an abort there needs a reason, kept on the item."""
    install(GATED)
    ok(client.post(BASE, json={**NEW, "start": True}, headers=admin), 201)
    run_id = status_of(client, admin, "CB-1", "needs_attention")["run_id"]
    body = {"choice": "approve"}
    ok(client.post(f"/runs/{run_id}/gates/review", json=body, headers=admin), 202)
    status_of(client, admin, "CB-1", "completed")
    ok(client.post(f"{BASE}", json={**NEW, "start": True}, headers=admin), 201)
    second = status_of(client, admin, "CB-2", "needs_attention")["run_id"]
    ok(client.post(f"/runs/{second}/resume", json={}, headers=admin), 202)
    status_of(client, admin, "CB-2", "needs_attention")  # back at the gate
    for refused in (None, {}, {"reason": "  "}):
        kwargs: dict[str, Any] = {} if refused is None else {"json": refused}
        answer = client.post(f"/runs/{second}/abort", headers=admin, **kwargs)
        assert answer.status_code == 422, answer.text
    ok(client.post(f"/runs/{second}/abort", json={"reason": "wrong spec"}, headers=admin))
    item = status_of(client, admin, "CB-2", "stopped")
    assert (item["reason"], item["abort_reason"], item["aborted_by"]) == (
        "wrong spec", "wrong spec", "Root"
    )  # fmt: skip
    first = audit.query(db_of(client), repo_ids=None, work_item_id="CB-1")
    assert [r.action for r in first] == ["decide_gate", "work_item_start", "work_item_create"]
    rows = audit.query(db_of(client), repo_ids=None, work_item_id="CB-2")
    assert [r.action for r in rows] == [
        "abort_run", "resume_run", "work_item_start", "work_item_create"
    ]  # fmt: skip
    assert rows[0].detail == {"reason": "wrong spec"} and rows[0].run_id == second


def test_abort_of_a_plain_run_needs_no_reason(
    client: TestClient, repo: str, admin: dict[str, str], install: Callable[[str], None]
) -> None:
    install(SLOW)
    body = {"workflow": "automated", "inputs": {"spec": "x"}}
    run_id = ok(client.post("/repos/app/runs", json=body, headers=admin), 202)["run_id"]
    ok(client.post(f"/runs/{run_id}/abort", headers=admin))
    (row,) = audit.query(db_of(client), repo_ids=None, action="abort_run")
    assert (row.work_item_id, row.detail) == (None, {})


def test_workflow_list_flags_work_item_workflows(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    listed = ok(client.get("/repos/app/workflows", headers=admin))
    flagged = {w["id"] for w in listed if w["work_item"]}
    assert flagged == {"automated", "bugfix", "quick", "full-cycle"}  # the repo's automated
    by_id = {w["id"]: w for w in listed}
    repo_automated = next(w for w in listed if w["id"] == "automated" and w["source"] == "repo")
    assert repo_automated["scope"] == "both"  # legacy repo YAML without a declaration
    assert by_id["quick"]["scope"] == "feature"
    assert by_id["bugfix"]["scope"] == "bug"
    shadowed = [w for w in ok(client.get("/repos/app/workflows", headers=admin)) if w["shadowed"]]
    assert shadowed and not any(w["work_item"] for w in shadowed)


def test_workflow_definition_has_stages(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    assert (
        ok(client.get("/repos/app/workflows/automated", headers=admin))["definition"]["stages"]
        is None
    )  # the repo's own automated declares none
    bugfix = ok(client.get("/repos/app/workflows/bugfix", headers=admin))["definition"]
    assert bugfix["workflow"]["scope"] == "bug"
    assert bugfix["workflow"]["execution_scope"] == "feature"
    assert [s["name"] for s in bugfix["stages"]] == [
        "assess",
        "fix & test",
        "verify",
        "code review",
        "Pull Request",
    ]
    assert bugfix["stages"][0] == {"name": "assess", "steps": ["assess", "review-assessment"]}


def test_create_and_edit_with_a_workflow(
    client: TestClient, repo: str, admin: dict[str, str], git_repo: Path
) -> None:
    folder = git_repo / ".stedra" / "workflows" / "custom"
    folder.mkdir(parents=True)
    (folder / "workflow.yml").write_text(QUICK.replace("id: automated", "id: custom"))
    made = ok(
        client.post(BASE, json={**NEW, "workflow": "custom", "start": True}, headers=admin), 201
    )
    assert made["workflow"] == "custom"
    done = status_of(client, admin, made["key"], "completed")
    assert ok(client.get(f"/runs/{done['run_id']}", headers=admin))["workflow_id"] == "custom"
    created = audit.query(db_of(client), repo_ids=None, action="work_item_create")
    assert created[0].detail["workflow"] == "custom"

    for refused in ("nope", "fidelity", "automated-retry"):
        response = client.post(BASE, json={**NEW, "workflow": refused}, headers=admin)
        assert response.status_code == 422, (refused, response.text)
    assert client.post(BASE, json={**NEW, "workflow": "bugfix"}, headers=admin).status_code == 422
    assert (
        client.post(
            BASE, json={**NEW, "type": "bug", "workflow": "quick"}, headers=admin
        ).status_code
        == 422
    )
    pending = ok(client.post(BASE, json=NEW, headers=admin), 201)
    assert pending["workflow"] == "automated"
    key = pending["key"]
    assert (
        client.patch(f"{BASE}/{key}", json={"workflow": "brainstorming"}, headers=admin).status_code
        == 422
    )
    edited = ok(client.patch(f"{BASE}/{key}", json={"workflow": "quick"}, headers=admin))
    assert edited["workflow"] == "quick"


def test_work_item_inputs_only_take_with_checklist(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    for old in ("with_constitution", "skip_clarify"):
        body = {**NEW, "inputs": {old: True}}
        assert client.post(BASE, json=body, headers=admin).status_code == 422
    made = ok(
        client.post(BASE, json={**NEW, "inputs": {"with_checklist": True}}, headers=admin), 201
    )
    assert made["inputs"] == {"with_checklist": True}


def test_server_workflows_need_no_project(
    client: TestClient, repo: str, admin: dict[str, str], git_repo: Path
) -> None:
    listed = {w["id"]: w for w in ok(client.get("/workflows", headers=admin))}
    assert listed["automated"]["source"] == "builtin"  # not the repo's own shadowing one
    assert {w["source"] for w in listed.values()} <= {"builtin", "user"}
    assert listed["bugfix"]["work_item"]
    bugfix = ok(client.get("/workflows/bugfix", headers=admin))
    assert bugfix["source"] == "builtin" and bugfix["definition"]["stages"]
    assert client.get("/workflows/nope", headers=admin).status_code == 404


def test_project_workflow_per_type_is_the_new_items_default(
    client: TestClient, repo: str, admin: dict[str, str], git_repo: Path
) -> None:
    shown = ok(client.get("/repos/app/settings", headers=admin))
    assert (shown["feature_workflow"], shown["bug_workflow"]) == ("automated", "bugfix")
    bad = client.put("/repos/app/settings", json={"feature_workflow": "fidelity"}, headers=admin)
    assert bad.status_code == 422 and "feature_workflow" in bad.json()["detail"]
    assert (
        client.put(
            "/repos/app/settings", json={"feature_workflow": "bugfix"}, headers=admin
        ).status_code
        == 422
    )
    assert (
        client.put("/repos/app/settings", json={"bug_workflow": "quick"}, headers=admin).status_code
        == 422
    )
    ok(client.put("/repos/app/settings", json={"feature_workflow": "quick"}, headers=admin))
    made = ok(client.post(BASE, json=NEW, headers=admin), 201)
    assert made["workflow"] == "quick"
    # a type change moves an item on its type's project default to the new type's
    edited = ok(client.patch(f"{BASE}/{made['key']}", json={"type": "bug"}, headers=admin))
    assert edited["workflow"] == "bugfix"
    back = ok(client.patch(f"{BASE}/{made['key']}", json={"type": "feature"}, headers=admin))
    assert back["workflow"] == "quick"
    # an item that chose its own keeps it
    own = ok(client.post(BASE, json={**NEW, "workflow": "full-cycle"}, headers=admin), 201)
    kept = ok(client.patch(f"{BASE}/{own['key']}", json={"title": "Renamed"}, headers=admin))
    assert kept["workflow"] == "full-cycle"
    assert (
        client.patch(f"{BASE}/{own['key']}", json={"type": "bug"}, headers=admin).status_code == 422
    )

    repo_record = registry.get_repo(db_of(client), "app")
    access_settings.save_repo_settings(
        db_of(client), RepoSettings(repo_id=repo_record.id, feature_workflow="bugfix")
    )
    shown = ok(client.get("/repos/app/settings", headers=admin))
    assert shown["feature_workflow"] == "automated"
    assert (
        access_settings.repo_settings(db_of(client), repo_record.id).feature_workflow == "automated"
    )


WRITES = """
workflow: {id: automated, name: Automated}
inputs:
  spec: {type: string, required: true}
steps:
  - id: one
    run: |
      printf 'hello\\nworld\\n' > notes.md
      echo more >> README.md
      printf 'x\\0y' > blob.bin
"""


def test_item_files_lists_its_changes_and_shows_their_content(
    client: TestClient, repo: str, admin: dict[str, str], install: Callable[[str], None]
) -> None:
    install(WRITES)
    made = ok(client.post(BASE, json=NEW, headers=admin), 201)
    before = ok(client.get(f"{BASE}/{made['key']}/files", headers=admin))
    assert before["files"] == [] and before["source"] is None  # never ran
    ok(client.post(f"{BASE}/{made['key']}/start", headers=admin))
    status_of(client, admin, made["key"], "completed")
    listed = ok(client.get(f"{BASE}/{made['key']}/files", headers=admin))
    by_path = {f["path"]: f for f in listed["files"]}
    assert {"notes.md", "README.md", "blob.bin"} <= set(by_path)
    assert by_path["notes.md"]["status"] == "A" and by_path["notes.md"]["added"] == 2
    assert by_path["README.md"]["status"] == "M" and by_path["README.md"]["added"] == 1
    assert by_path["blob.bin"]["added"] is None  # binary
    assert listed["branch"] and listed["source"] in ("worktree", "branch")

    url = f"{BASE}/{made['key']}/files/content"
    shown = ok(client.get(url, params={"path": "notes.md"}, headers=admin))
    assert shown["text"] == "hello\nworld\n" and not shown["binary"]
    binary = ok(client.get(url, params={"path": "blob.bin"}, headers=admin))
    assert binary["binary"] and binary["text"] is None
    assert client.get(url, params={"path": "../etc/passwd"}, headers=admin).status_code == 422
    assert client.get(url, params={"path": ".git/config"}, headers=admin).status_code == 422
    assert client.get(url, params={"path": "nope.md"}, headers=admin).status_code == 404
