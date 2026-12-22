"""The HTTP API, over fake-engine runs executing in the server."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import Result

from stedra.api import events as run_events
from stedra.api.app import create_app
from stedra.cli import runs as cli_runs
from stedra.core import store
from stedra.core.home import Home
from stedra.core.models import Repo, Run, RunStatus
from stedra.engines.base import Usage
from stedra.engines.fake import Act, FakeEngine, Script, edit
from stedra.engines.registry import EngineRegistry

DEMO = """
workflow: {id: demo, name: Demo, version: 1.0.0}
inputs:
  spec: {type: string, required: true}
steps:
  - id: build
    prompt: "build {{ inputs.spec }}"
  - id: check
    type: shell
    run: printf 'ok\\n' >> app.py
"""

GATED = """
workflow: {id: gated, name: Gated, version: 1.0.0}
inputs:
  spec: {type: string, required: true}
steps:
  - id: draft
    type: shell
    run: printf 'a\\n' > draft.txt
  - id: review
    type: gate
    message: "Ship it?"
    options: [approve, reject]
  - id: finish
    type: shell
    run: echo done >> draft.txt
"""


@pytest.fixture
def fake(stedra_home: Path) -> FakeEngine:
    (stedra_home / "config.yml").write_text("defaults: {engine: fake}\n")
    return FakeEngine(
        {
            "build todo": Script(
                [
                    Act(say="Writing it."),
                    *edit("app.py", "print('hi')\n"),
                    Act(usage=Usage(input_tokens=100, output_tokens=40, cost_usd=0.3, turns=1)),
                ]
            ),
            "build slow": Script([Act(say="thinking"), Act(sleep=30), Act(say="never")]),
        }
    )


@pytest.fixture
def client(home: Home, fake: FakeEngine) -> Iterator[TestClient]:
    app = create_app(home, engines=EngineRegistry({"fake": fake}))
    with TestClient(app) as c:
        yield c


@pytest.fixture
def repo(client: TestClient, git_repo: Path) -> str:
    for name, body in (("demo", DEMO), ("gated", GATED)):
        folder = git_repo / ".stedra" / "workflows" / name
        folder.mkdir(parents=True)
        (folder / "workflow.yml").write_text(body)
    response = client.post("/repos", json={"path": str(git_repo), "name": "app"})
    assert response.status_code == 201, response.text
    return "app"


def ok(response: Any, status: int = 200) -> Any:
    assert response.status_code == status, response.text
    return response.json()


def wait(client: TestClient, run_id: str, *statuses: str, timeout: float = 20) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while True:
        detail: dict[str, Any] = ok(client.get(f"/runs/{run_id}"))
        if detail["status"] in statuses:
            return detail
        assert time.monotonic() < deadline, detail
        time.sleep(0.05)


def start(client: TestClient, repo: str, workflow: str, **body: Any) -> str:
    data = ok(client.post(f"/repos/{repo}/runs", json={"workflow": workflow, **body}), 202)
    return str(data["run_id"])


def test_health_and_openapi(client: TestClient) -> None:
    health = ok(client.get("/health"))
    assert health["status"] == "ok" and health["active_runs"] == []
    paths = ok(client.get("/openapi.json"))["paths"]
    for path in (
        "/repos",
        "/repos/{repo}/runs",
        "/runs/{run_id}/events",
        "/runs/{run_id}/gates/{step_id}",
        "/costs",
    ):
        assert path in paths


def test_repos(client: TestClient, git_repo: Path, bare_remote: str) -> None:
    added = ok(client.post("/repos", json={"path": str(git_repo)}), 201)
    assert added["name"] == "repo" and added["default_branch"] == "main"
    assert client.post("/repos", json={"path": str(git_repo)}).status_code == 400
    assert client.post("/repos", json={}).status_code == 422
    both = {"path": str(git_repo), "url": bare_remote}
    assert client.post("/repos", json=both).status_code == 422
    assert client.post("/repos", json={"url": "not a url"}).status_code == 422

    cloned = ok(client.post("/repos", json={"url": bare_remote, "name": "remote"}), 201)
    assert Path(cloned["path"]).is_dir()
    assert [r["name"] for r in ok(client.get("/repos"))] == ["remote", "repo"]
    assert ok(client.get("/repos/remote"))["id"] == cloned["id"]
    assert client.get("/repos/nope").status_code == 404

    assert ok(client.delete("/repos/remote?delete_clone=true")) == {"removed": "remote"}
    assert not Path(cloned["path"]).exists()
    assert client.delete("/repos/remote").status_code == 404


def test_workflows(client: TestClient, repo: str) -> None:
    listed = {w["id"]: w for w in ok(client.get(f"/repos/{repo}/workflows"))}
    assert listed["demo"]["source"] == "repo" and listed["demo"]["name"] == "Demo"
    info = ok(client.get(f"/repos/{repo}/workflows/gated"))
    assert [s["id"] for s in info["definition"]["steps"]] == ["draft", "review", "finish"]
    assert {h["name"] for h in info["effective_hooks"]} >= {"stedra.track.begin"}
    assert client.get(f"/repos/{repo}/workflows/nope").status_code == 404


def test_server_workflow_validation(client: TestClient, stedra_home: Path) -> None:
    source = stedra_home / "workflows" / "sample"
    source.mkdir(parents=True)
    text = (
        "# keep this comment\nworkflow: {id: sample, name: Sample}\n"
        "steps:\n  - id: build\n    run: echo ok\n"
    )
    (source / "workflow.yml").write_text(text)
    detail = ok(client.get("/workflows/sample"))
    assert detail["yaml"] == text
    assert len(detail["revision"]) == 64
    assert detail["revision"] == ok(client.get("/workflows/sample"))["revision"]

    preview = ok(client.post("/workflows/validate", json={"yaml": text}))
    assert preview["definition"]["steps"][0]["id"] == "build"
    assert preview["effective_hooks"]
    for bad, expected in [
        ("workflow: [\n", "invalid YAML"),
        ("", "YAML mapping"),
        ("steps: []\n", "workflow"),
        ("workflow: {id: sample, name: Sample}\nsteps: []\n", "steps"),
    ]:
        response = client.post("/workflows/validate", json={"yaml": bad})
        assert response.status_code == 422
        assert expected in response.json()["detail"]


def test_publish_server_workflows(
    client: TestClient, stedra_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    copied = (
        "# edited copy\nworkflow: {id: automated-copy, name: Automated copy}\n"
        "steps:\n  - id: build\n    run: echo ok\n"
    )
    created = ok(client.post("/workflows", json={"yaml": copied, "based_on": "automated"}), 201)
    assert created["yaml"] == copied
    assert created["source"] == "user"
    assert "automated-copy" in [w["id"] for w in ok(client.get("/workflows"))]
    assert ok(client.get("/workflows/automated-copy"))["yaml"] == copied

    target = stedra_home / "workflows" / "automated-copy" / "workflow.yml"
    before = target.read_bytes()
    for invalid in (
        {"yaml": copied, "based_on": "automated"},
        {"yaml": copied.replace("Automated copy", "Automated"), "based_on": "automated"},
        {"yaml": copied.replace("automated-copy", "../escape"), "based_on": "automated"},
    ):
        response = client.post("/workflows", json=invalid)
        assert response.status_code in (409, 422)
        assert target.read_bytes() == before
    assert (
        client.put("/workflows/automated", json={"yaml": copied, "revision": "x"}).status_code
        == 422
    )

    new_text = copied.replace("echo ok", "echo updated") + "# preserved\n"
    updated = ok(
        client.put(
            "/workflows/automated-copy", json={"yaml": new_text, "revision": created["revision"]}
        )
    )
    assert updated["yaml"] == new_text
    assert updated["revision"] != created["revision"]
    assert target.read_text() == new_text
    stale = client.put(
        "/workflows/automated-copy", json={"yaml": copied, "revision": created["revision"]}
    )
    assert stale.status_code == 409
    assert "changed" in stale.json()["detail"].lower()
    assert target.read_text() == new_text
    assert (
        client.put(
            "/workflows/automated-copy",
            json={
                "yaml": new_text.replace("automated-copy", "another"),
                "revision": updated["revision"],
            },
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/workflows/automated-copy",
            json={
                "yaml": "not: valid\n",
                "revision": updated["revision"],
            },
        ).status_code
        == 422
    )
    assert target.read_text() == new_text

    yaml_dir = stedra_home / "workflows" / "yaml-only"
    yaml_dir.mkdir()
    yaml_file = yaml_dir / "workflow.yaml"
    yaml_file.write_text(
        "workflow: {id: yaml-only, name: YAML only}\nsteps:\n  - id: test\n    run: echo hi\n"
    )
    original = ok(client.get("/workflows/yaml-only"))
    ok(
        client.put(
            "/workflows/yaml-only",
            json={
                "yaml": "# retained\n" + original["yaml"],
                "revision": original["revision"],
            },
        )
    )
    assert yaml_file.read_text().startswith("# retained\n")
    assert not (yaml_dir / "workflow.yml").exists()

    def refused_replace(*_args: object) -> None:
        raise PermissionError("disk is read-only")

    with monkeypatch.context() as patch:
        patch.setattr("stedra.workflows.publish.os.replace", refused_replace)
        failed = client.put(
            "/workflows/yaml-only",
            json={
                "yaml": (
                    "workflow: {id: yaml-only, name: Changed}\n"
                    "steps:\n  - id: test\n    run: echo hi\n"
                ),
                "revision": ok(client.get("/workflows/yaml-only"))["revision"],
            },
        )
        failed_create = client.post(
            "/workflows",
            json={
                "yaml": copied.replace("automated-copy", "other-copy").replace(
                    "Automated copy", "Other copy"
                ),
                "based_on": "automated",
            },
        )
    assert failed.status_code == 500
    assert "disk is read-only" in failed.json()["detail"]
    assert yaml_file.read_text().startswith("# retained\n")
    assert failed_create.status_code == 500
    assert not (stedra_home / "workflows" / "other-copy").exists()

    outside = stedra_home / "outside.yml"
    outside.write_text("external")
    linked_dir = stedra_home / "workflows" / "linked"
    linked_dir.mkdir()
    (linked_dir / "workflow.yml").symlink_to(outside)
    refused = client.put(
        "/workflows/linked",
        json={
            "yaml": (
                "workflow: {id: linked, name: Linked}\n"
                "steps:\n  - id: test\n    run: echo ok\n"
            ),
            "revision": "unknown",
        },
    )
    assert refused.status_code == 500
    assert outside.read_text() == "external"


def test_delete_server_workflow_guards_defaults_and_builtin(
    client: TestClient, stedra_home: Path, repo: str
) -> None:
    directory = stedra_home / "workflows" / "removable"
    directory.mkdir(parents=True)
    (directory / "workflow.yml").write_text(
        "workflow: {id: removable, name: Removable}\n"
        "inputs:\n  spec: {type: string, required: true}\n"
        "steps:\n  - id: build\n    run: echo ok\n"
    )
    revision = ok(client.get("/workflows/removable"))["revision"]
    assert client.delete("/workflows/automated", params={"revision": "x"}).status_code == 422
    assert (
        client.delete("/workflows/../removable", params={"revision": revision}).status_code
        != 200
    )
    assert client.delete("/workflows/removable", params={"revision": "stale"}).status_code == 409
    assert directory.exists()

    client.app.state.server.config.defaults.workflow = "removable"
    assert client.delete("/workflows/removable", params={"revision": revision}).status_code == 409
    client.app.state.server.config.defaults.workflow = "automated"

    ok(client.put(f"/repos/{repo}/settings", json={"feature_workflow": "removable"}))
    blocked = client.delete("/workflows/removable", params={"revision": revision})
    assert blocked.status_code == 409
    assert "app" in blocked.json()["detail"]
    assert directory.exists()
    ok(client.put(f"/repos/{repo}/settings", json={"feature_workflow": "automated"}))
    ok(client.put(f"/repos/{repo}/settings", json={"bug_workflow": "removable"}))
    assert client.delete("/workflows/removable", params={"revision": revision}).status_code == 409
    ok(client.put(f"/repos/{repo}/settings", json={"bug_workflow": "bugfix"}))

    assert ok(client.delete("/workflows/removable", params={"revision": revision})) == {
        "removed": "removable"
    }
    assert not directory.exists()
    assert "removable" not in [w["id"] for w in ok(client.get("/workflows"))]
    assert client.delete("/workflows/removable", params={"revision": revision}).status_code == 404

    outside = stedra_home / "outside.yml"
    outside.write_text(
        "workflow: {id: linked, name: Linked}\nsteps:\n  - id: test\n    run: echo ok\n"
    )
    linked = stedra_home / "workflows" / "linked"
    linked.mkdir()
    (linked / "workflow.yml").symlink_to(outside)
    refused = client.delete(
        "/workflows/linked", params={"revision": ok(client.get("/workflows/linked"))["revision"]}
    )
    assert refused.status_code == 500
    assert outside.exists() and linked.exists()


def test_run_lifecycle_and_reports(client: TestClient, repo: str, git_repo: Path) -> None:
    run_id = start(client, repo, "demo", inputs={"spec": "todo"})
    detail = wait(client, run_id, "completed")
    assert detail["feature"] == "001-todo"
    assert [s["step_id"] for s in detail["steps"]] == ["build", "check"]
    assert detail["totals"]["cost_usd"] == pytest.approx(0.3)
    assert detail["totals"]["changes"] == {
        "files": 2,
        "added": 2,
        "removed": 0,
    }  # app.py counts once per step

    build = detail["steps"][0]
    record = ok(client.get(f"/runs/{run_id}/steps/{build['exec_id']}"))
    assert record["cost_usd"] == pytest.approx(0.3)
    assert [c["path"] for c in record["changes"]] == ["app.py"]
    assert {h["name"] for h in record["hooks"]} == {"stedra.track.begin", "stedra.track.end"}
    assert client.get(f"/runs/{run_id}/steps/step_nope").status_code == 404

    trace = ok(client.get(f"/runs/{run_id}/trace?step=build"))
    assert [a["kind"] for a in trace["steps"][0]["actions"]] == [
        "message",
        "tool_call",
        "tool_result",
    ]
    changes = ok(client.get(f"/runs/{run_id}/changes"))
    assert [s["step_id"] for s in changes["steps"]] == ["build", "check"]

    costs = ok(client.get(f"/costs?run={run_id}&group_by=step"))
    assert {g["key"]: g["cost_usd"] for g in costs["groups"]} == {
        "build": pytest.approx(0.3),
        "check": 0.0,
    }
    by_feature = ok(client.get(f"/costs?repo={repo}&group_by=feature"))
    assert by_feature["groups"][0]["label"] == "001-todo"
    assert ok(client.get("/costs?from=2999-01-01"))["groups"] == []
    assert client.get("/costs?group_by=week").status_code == 422
    assert client.get("/costs?feature=001-todo").status_code == 422
    assert client.get(f"/costs?repo={repo}&feature=999-x").status_code == 404

    listed = ok(client.get(f"/runs?repo={repo}&status=completed"))
    assert [r["id"] for r in listed] == [run_id]
    assert ok(client.get("/runs?status=paused")) == []
    assert ok(client.get(f"/runs?repo={repo}&feature=001-todo"))[0]["id"] == run_id
    assert client.get("/runs?status=bogus").status_code == 422
    assert client.get("/runs/run_nope").status_code == 404

    features = ok(client.get(f"/repos/{repo}/features"))
    assert features == [
        {"name": "001-todo", "has_branch": True, "has_specs_folder": False, "runs": 1}
    ]
    feature = ok(client.get(f"/repos/{repo}/features/001-todo"))
    assert feature["worktree"] and Path(feature["worktree"], "app.py").exists()
    assert [r["id"] for r in feature["runs"]] == [run_id]
    assert feature["totals"]["cost_usd"] == pytest.approx(0.3)
    assert client.get(f"/repos/{repo}/features/002-nope").status_code == 404
    assert client.get(f"/repos/{repo}/features/bad").status_code == 400


def test_run_step_pricing(client: TestClient, repo: str, db: Any) -> None:
    run_id = start(client, repo, "demo", inputs={"spec": "pricing"})
    wait(client, run_id, "completed")

    db.execute(
        "UPDATE step_execs SET model = ? WHERE run_id = ? AND step_id = ?",
        ("claude-sonnet-5-5", run_id, "build"),
    )
    detail = ok(client.get(f"/runs/{run_id}"))
    build = next(step for step in detail["steps"] if step["step_id"] == "build")
    assert build["pricing"] == {
        "input_per_million_usd": 2.00,
        "output_per_million_usd": 10.00,
        "cache_read_per_million_usd": 0.10,
        "cache_write_per_million_usd": 2.50,
    }

    db.execute(
        "UPDATE step_execs SET model = ? WHERE run_id = ? AND step_id = ?",
        ("unknown-model", run_id, "build"),
    )
    detail = ok(client.get(f"/runs/{run_id}"))
    build = next(step for step in detail["steps"] if step["step_id"] == "build")
    assert build["pricing"] is None


def test_start_errors(client: TestClient, repo: str) -> None:
    missing = client.post(f"/repos/{repo}/runs", json={"workflow": "demo"})
    assert missing.status_code == 422 and "Missing required input" in missing.json()["detail"]
    assert client.post(f"/repos/{repo}/runs", json={"workflow": "nope"}).status_code == 404
    assert client.post("/repos/nope/runs", json={"workflow": "demo"}).status_code == 404
    bad_feature = {"workflow": "demo", "inputs": {"spec": "x"}, "feature": "bad"}
    assert client.post(f"/repos/{repo}/runs", json=bad_feature).status_code == 409


def test_gates(client: TestClient, repo: str) -> None:
    run_id = start(client, repo, "gated", inputs={"spec": "gate"})
    paused = wait(client, run_id, "paused")
    assert paused["waiting"]["step_id"] == "review"
    assert paused["waiting"]["options"] == ["approve", "reject"]

    gate = f"/runs/{run_id}/gates"
    assert client.post(f"{gate}/draft", json={"choice": "approve"}).status_code == 409
    assert client.post(f"{gate}/review", json={"choice": "maybe"}).status_code == 422
    ok(client.post(f"{gate}/review", json={"choice": "approve"}), 202)
    done = wait(client, run_id, "completed")
    assert [s["status"] for s in done["steps"]] == ["completed"] * 3
    assert client.post(f"{gate}/review", json={"choice": "approve"}).status_code == 409
    resumed = client.post(f"/runs/{run_id}/resume", json={})
    assert resumed.status_code == 409 and "only paused or failed" in resumed.json()["detail"]

    second = start(client, repo, "gated", inputs={"spec": "again"})
    wait(client, second, "paused")
    ok(client.post(f"/runs/{second}/resume", json={"choice": "approve"}), 202)
    wait(client, second, "completed")


def test_busy_feature_and_abort(client: TestClient, repo: str) -> None:
    run_id = start(client, repo, "demo", inputs={"spec": "slow"})
    running = wait(client, run_id, "running")
    assert ok(client.get("/health"))["active_runs"] == [run_id]
    busy = client.post(
        f"/repos/{repo}/runs",
        json={"workflow": "demo", "inputs": {"spec": "x"}, "feature": running["feature"]},
    )
    assert busy.status_code == 409 and "already has an active run" in busy.json()["detail"]

    assert ok(client.post(f"/runs/{run_id}/abort"))["status"] == "running"  # requested
    aborted = wait(client, run_id, "aborted")
    assert aborted["steps"][0]["status"] in ("failed", "aborted")
    assert client.post(f"/runs/{run_id}/abort").status_code == 409


def test_events_pages_and_stream(client: TestClient, repo: str) -> None:
    run_id = start(client, repo, "gated", inputs={"spec": "events"})
    wait(client, run_id, "paused")
    page = ok(client.get(f"/runs/{run_id}/events"))
    kinds = [e["type"] for e in page["events"]]
    assert kinds[0] == "run_created" and kinds[-1] == "run_paused"
    assert [e["seq"] for e in page["events"]] == list(range(1, len(kinds) + 1))
    assert page["next"] == len(kinds)
    later = ok(client.get(f"/runs/{run_id}/events?after=2&limit=2"))
    assert [e["seq"] for e in later["events"]] == [3, 4]

    streamed = sse(client, f"/runs/{run_id}/events?stream=true")
    assert [e["event"] for e in streamed][-2:] == ["run_paused", "end"]
    assert json.loads(streamed[-1]["data"])["status"] == "paused"
    resumed = sse(client, f"/runs/{run_id}/events?stream=true", {"Last-Event-ID": "3"})
    assert resumed[0]["id"] == "4"

    # live: decide the gate, then follow the run to the end
    ok(client.post(f"/runs/{run_id}/gates/review", json={"choice": "approve"}), 202)
    live = sse(client, f"/runs/{run_id}/events?stream=true&after={page['next']}")
    kinds = [e["event"] for e in live]
    assert "gate_decided" in kinds and kinds[-2:] == ["run_finished", "end"]
    assert client.get("/runs/run_nope/events").status_code == 404


def sse(
    client: TestClient, url: str, headers: dict[str, str] | None = None
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    with client.stream("GET", url, headers=headers or {}) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        current: dict[str, str] = {}
        for line in response.iter_lines():
            if not line:
                if current:
                    out.append(current)
                current = {}
            elif not line.startswith(":"):
                key, _, value = line.partition(": ")
                current[key] = value
    return out


async def test_stream_waits_for_new_events(tmp_path: Path, db: Any) -> None:
    log = tmp_path / "log.jsonl"
    store.insert(db, Repo(id="r", name="r", path="/x"))
    store.insert(
        db,
        Run(
            id="run_1",
            repo_id="r",
            workflow_id="w",
            workflow_version="1.0.0",
            status=RunStatus.RUNNING,
        ),
    )
    log.write_text('{"type": "a"}\n{"type": "b"')  # the second line is still being written
    gen = run_events.stream(db, "run_1", log, poll=0.01)
    first = await gen.__anext__()
    assert first.startswith("id: 1\nevent: a\n")
    with log.open("a") as fh:
        fh.write("}\n")
    assert (await gen.__anext__()).startswith("id: 2\nevent: b\n")
    db.execute("UPDATE runs SET status = 'completed' WHERE id = 'run_1'")
    assert (await gen.__anext__()).startswith("event: end")


async def test_stream_stops_when_the_client_disconnects(tmp_path: Path, db: Any) -> None:
    log = tmp_path / "log.jsonl"
    store.insert(db, Repo(id="r", name="r", path="/x"))
    store.insert(
        db,
        Run(
            id="run_1",
            repo_id="r",
            workflow_id="w",
            workflow_version="1.0.0",
            status=RunStatus.RUNNING,
        ),
    )
    log.write_text('{"type": "a"}\n')
    gone = False

    async def disconnected() -> bool:
        return gone

    gen = run_events.stream(db, "run_1", log, poll=0.01, disconnected=disconnected)
    assert (await gen.__anext__()).startswith("id: 1\nevent: a\n")
    gone = True
    with log.open("a") as fh:
        fh.write('{"type": "b"}\n')
    with pytest.raises(StopAsyncIteration):
        await gen.__anext__()


def test_bearer_token(home: Home, fake: FakeEngine, stedra_home: Path) -> None:
    (stedra_home / "config.yml").write_text(
        "defaults: {engine: fake}\nserver: {token: s3cret-test}\n"
    )
    with TestClient(create_app(home, engines=EngineRegistry({"fake": fake}))) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/repos").status_code == 401
        wrong = {"Authorization": "Bearer nope"}
        assert client.get("/repos", headers=wrong).status_code == 401
        right = {"Authorization": "Bearer s3cret-test"}
        assert client.get("/repos", headers=right).status_code == 200


def test_cli_and_api_share_runs(
    client: TestClient,
    repo: str,
    cli: Callable[..., Result],
    fake: FakeEngine,
    git_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli_runs, "engine_registry", lambda: EngineRegistry({"fake": fake}))
    monkeypatch.chdir(git_repo)
    paused = cli("run", "gated", "-i", "spec=from cli", "--json")
    assert paused.exit_code == cli_runs.EXIT_PAUSED, paused.output
    run_id = json.loads(paused.output)["id"]

    seen = ok(client.get(f"/runs/{run_id}"))
    assert seen["status"] == "paused" and seen["waiting"]["step_id"] == "review"
    ok(client.post(f"/runs/{run_id}/gates/review", json={"choice": "approve"}), 202)
    wait(client, run_id, "completed")
    assert json.loads(cli("status", run_id, "--json").output)["status"] == "completed"


def test_shutdown_leaves_runs_resumable(
    home: Home, fake: FakeEngine, git_repo: Path, db: Any
) -> None:
    app = create_app(home, engines=EngineRegistry({"fake": fake}))
    with TestClient(app) as client:
        folder = git_repo / ".stedra" / "workflows" / "demo"
        folder.mkdir(parents=True)
        (folder / "workflow.yml").write_text(DEMO)
        ok(client.post("/repos", json={"path": str(git_repo)}), 201)
        run_id = start(client, "repo", "demo", inputs={"spec": "slow"})
        wait(client, run_id, "running")
    row = db.execute("SELECT status, error FROM runs WHERE id = ?", (run_id,)).fetchone()
    assert row[0] == "failed" and "stopped unexpectedly" in row[1]

    fake.scripts = {"build slow": Script([Act(say="quick this time")])}
    with TestClient(create_app(home, engines=EngineRegistry({"fake": fake}))) as client:
        ok(client.post(f"/runs/{run_id}/resume", json={}), 202)
        steps = wait(client, run_id, "completed")["steps"]
        builds = [(s["attempt"], s["status"]) for s in steps if s["step_id"] == "build"]
        assert builds == [(1, "failed"), (2, "completed")]


def test_serve_command(
    cli: Callable[..., Result], monkeypatch: pytest.MonkeyPatch, stedra_home: Path
) -> None:
    import uvicorn

    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: calls.append({"app": app, **kw}))
    assert cli("serve").exit_code == 0
    assert (calls[0]["host"], calls[0]["port"]) == ("127.0.0.1", 8765)
    assert calls[0]["log_level"] == "info"

    help_result = cli("serve", "--help")
    assert help_result.exit_code == 0
    for level in ("critical", "error", "warning", "info", "debug", "trace"):
        assert level in help_result.output

    open_bind = cli("serve", "--host", "0.0.0.0", "--port", "9000")
    assert open_bind.exit_code == 0 and "without a token" in open_bind.output
    assert (calls[1]["host"], calls[1]["port"]) == ("0.0.0.0", 9000)

    debug = cli("serve", "--log-level", "debug")
    assert debug.exit_code == 0
    assert calls[2]["log_level"] == "debug"
