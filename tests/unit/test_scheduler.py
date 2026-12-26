"""The scheduler (auto work items started as capacity frees up) and the settings routes.

``automated`` and ``bugfix`` are shadowed in the test repo by small shell workflows, so runs
finish in well under a second. Ticks are called directly (or woken), never waited out.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from stedra.access import audit, settings
from stedra.access.oidc import TokenVerifier
from stedra.api.app import Server, create_app
from stedra.core import store
from stedra.core.config import Config, DefaultsConfig, ServerConfig
from stedra.core.home import Home
from stedra.core.models import Run, RunStatus
from stedra.engines.fake import FakeEngine
from stedra.engines.registry import EngineRegistry
from stedra.workitems import scheduler as scheduling
from stedra.workitems import service, status
from stedra.workitems.models import WorkItem
from stedra.workitems.scheduler import Scheduler
from tests.unit.oidc_helpers import FakeIssuer
from tests.unit.runner_helpers import Env
from tests.unit.test_api_access import CONFIG, as_, db_of, grant, ok
from tests.unit.test_work_items import BUGFIX, QUICK, _install

HOLD = """
workflow: {id: automated, name: Automated}
inputs:
  spec: {type: string, required: true}
steps:
  - {id: one, run: "while [ ! -f GO_FILE ]; do sleep 0.02; done"}
  - {id: two, run: "echo two"}
"""


def _hold(env: Env) -> None:
    """Runs hold step one until :func:`_go`."""
    _install(env, HOLD.replace("GO_FILE", str(env.tmp / "GO")))


@pytest.fixture
def server(env: Env) -> Server:
    config = Config(defaults=DefaultsConfig(engine="fake", model="default-model"))
    return Server(env.home, env.db, EngineRegistry({"fake": env.fake}), config)


def _item(env: Env, **fields: object) -> WorkItem:
    values: dict[str, object] = {
        "type": "feature",
        "title": "Todo app",
        "spec": "build todo",
        "start_mode": "auto",
    }
    values.update(fields)
    return service.create(env.db, env.repo, by="Ana", **values)  # type: ignore[arg-type]


def _fresh(env: Env, item_id: str) -> WorkItem:
    found = service.get(env.db, item_id)
    assert found is not None
    return found


def _status(env: Env, item_id: str) -> str:
    return status.derive(env.db, env.home, _fresh(env, item_id)).status


async def _drain(server: Server) -> None:
    """Wait for every run executing here to return."""
    while server.tasks:
        await asyncio.wait_for(asyncio.gather(*server.tasks.values()), timeout=20)


def _go(env: Env) -> None:
    (env.tmp / "GO").write_text("")


# ---------------------------------------------------------------- the tick


async def test_tick_starts_auto_items_up_to_capacity(env: Env, server: Server) -> None:
    _hold(env)
    settings.set_capacity(env.db, 2)
    items = [_item(env, title=f"Item {n}") for n in range(3)]
    sched = Scheduler(server)

    started = await sched.tick()
    assert started == [items[0].id, items[1].id]
    assert scheduling.slots_in_use(env.db) == 2
    assert [_status(env, i.id) for i in items] == ["started", "started", "queued"]
    assert await sched.tick() == []  # full

    entries = audit.query(env.db, repo_ids=None, action="work_item_start", limit=10)
    assert {(e.actor_id, e.actor_name, e.work_item_id) for e in entries} == {
        ("scheduler", "scheduler", items[0].id),
        ("scheduler", "scheduler", items[1].id),
    }
    assert all(e.detail == {"auto": True} and e.run_id for e in entries)
    run = store.get(env.db, Run, _fresh(env, items[0].id).run_ids[0])
    assert run is not None and run.started_by == "scheduler"

    _go(env)
    await _drain(server)
    assert scheduling.slots_in_use(env.db) == 0
    assert await sched.tick() == [items[2].id]
    await _drain(server)
    assert [_status(env, i.id) for i in items] == ["completed"] * 3


async def test_manual_items_not_started(env: Env, server: Server) -> None:
    _install(env, QUICK)
    manual = _item(env, start_mode="manual")
    assert await Scheduler(server).tick() == []
    assert _fresh(env, manual.id).run_ids == []
    assert _status(env, manual.id) == "pending"


async def test_unqueued_auto_item_never_starts(env: Env, server: Server) -> None:
    _install(env, QUICK)
    item = _item(env, queued=False)
    assert scheduling.candidates(env.db) == []
    assert await Scheduler(server).tick() == []
    assert _status(env, item.id) == "pending"


async def test_archived_auto_pending_waits_until_unarchived(env: Env, server: Server) -> None:
    _install(env, QUICK)
    item = _item(env)
    service.archive(env.db, env.home, item)
    sched = Scheduler(server)
    assert scheduling.candidates(env.db) == []
    assert await sched.tick() == []
    assert _fresh(env, item.id).run_ids == []
    service.unarchive(env.db, _fresh(env, item.id))
    assert await sched.tick() == [item.id]
    await _drain(server)


async def test_a_long_queue_is_read_in_batches(
    env: Env, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install(env, QUICK)
    monkeypatch.setattr(scheduling, "BATCH", 2)
    items = [_item(env) for _ in range(4)]
    assert [i.id for i in scheduling.candidates(env.db)] == [i.id for i in items[:2]]


async def test_priority_then_age_order(env: Env, server: Server) -> None:
    _install(env, QUICK)
    oldest_p2 = _item(env, title="old P2")
    p1 = _item(env, title="P1", priority="P1")
    first_p0 = _item(env, title="first P0", priority="P0")
    second_p0 = _item(env, title="second P0", priority="P0")
    newest_p2 = _item(env, title="new P2")
    settings.set_capacity(env.db, 4)

    started = await Scheduler(server).tick()
    assert started == [first_p0.id, second_p0.id, p1.id, oldest_p2.id]
    assert _fresh(env, newest_p2.id).run_ids == []
    await _drain(server)


async def test_paused_runs_free_a_slot(env: Env, server: Server) -> None:
    _hold(env)
    settings.set_capacity(env.db, 1)
    first = _item(env, title="First")
    second = _item(env, title="Second")
    sched = Scheduler(server)

    assert await sched.tick() == [first.id]
    assert await sched.tick() == []
    service.pause(server, _fresh(env, first.id), "Bea")
    _go(env)
    await _drain(server)
    run = store.get(env.db, Run, _fresh(env, first.id).run_ids[0])
    assert run is not None and run.status is RunStatus.PAUSED
    assert scheduling.slots_in_use(env.db) == 0

    assert await sched.tick() == [second.id]  # never the paused one again
    await _drain(server)
    assert len(_fresh(env, first.id).run_ids) == 1
    assert _status(env, first.id) == "stopped"


async def test_concurrent_ticks_respect_capacity(env: Env, server: Server) -> None:
    _hold(env)
    settings.set_capacity(env.db, 2)
    for n in range(4):
        _item(env, title=f"Item {n}")
    sched = Scheduler(server)

    first, second = await asyncio.gather(sched.tick(), sched.tick())
    assert len(first) + len(second) == 2
    assert scheduling.slots_in_use(env.db) == 2
    _go(env)
    await _drain(server)


async def test_refused_start_marks_needs_attention_and_skips(env: Env, server: Server) -> None:
    _install(env, BUGFIX, "bugfix")
    _install(env, QUICK)
    settings.set_capacity(env.db, 1)
    bug = _item(env, type="bug", title="Crash", spec="it crashes", priority="P0")
    feature = _item(env, title="Feature")
    sched = Scheduler(server)

    assert await sched.tick() == [feature.id]
    refused = _fresh(env, bug.id)
    assert refused.run_ids == []
    assert refused.start_error == service.NO_TEST_COMMAND
    found = status.derive(env.db, env.home, refused)
    assert (found.status, found.reason) == ("needs_attention", service.NO_TEST_COMMAND)
    await _drain(server)
    assert await sched.tick() == []  # not tried again until a person acts

    service.edit(env.db, refused, title="Crash on save")  # editing clears the refusal
    assert _status(env, bug.id) == "queued"


async def test_wake_ticks_and_a_run_ending_wakes_it(env: Env, server: Server) -> None:
    _install(env, QUICK)
    settings.set_capacity(env.db, 1)
    first = _item(env, title="First")
    second = _item(env, title="Second")
    server.scheduler.start()
    try:
        server.scheduler.wake()
        deadline = time.monotonic() + 20
        while _status(env, second.id) != "completed":  # the first's end wakes it again
            assert time.monotonic() < deadline, _status(env, second.id)
            await asyncio.sleep(0.02)
        assert _status(env, first.id) == "completed"
    finally:
        await server.scheduler.stop()
    await _drain(server)


# ------------------------------------------------------------------ routes


def test_unlaunched_item_runs_fail_at_startup(env: Env, server: Server) -> None:
    """A work item run recorded but never launched (the server stopped in between) would
    hold a slot for good: startup fails it, and its item needs attention."""
    _install(env, QUICK)
    item = _item(env)
    runner = server.runner()
    run = runner.create_run(env.repo, "automated", {"spec": "x"}, started_by="Ana")
    item.run_ids = [run.id]
    store.update(env.db, item)
    other = runner.create_run(env.repo, "automated", {"spec": "y"})  # not a work item's
    assert scheduling.slots_in_use(env.db) == 1

    assert scheduling.fail_unlaunched_runs(env.db, env.home) == [run.id]
    assert scheduling.slots_in_use(env.db) == 0
    failed = store.get(env.db, Run, run.id)
    assert failed is not None and failed.status is RunStatus.FAILED
    assert env.files(failed).read_state().status == "failed"
    got = status.derive(env.db, env.home, _fresh(env, item.id))
    assert (got.status, got.reason) == ("needs_attention", status.RESTARTED)
    untouched = store.get(env.db, Run, other.id)
    assert untouched is not None and untouched.status is RunStatus.CREATED


def test_server_start_fails_unlaunched_item_runs(home: Home, stedra_home: Path, env: Env) -> None:
    _install(env, QUICK)
    item = _item(env)
    run = env.runner().create_run(env.repo, "automated", {"spec": "x"})
    item.run_ids = [run.id]
    store.update(env.db, item)
    (stedra_home / "config.yml").write_text("defaults: {engine: fake}\n")
    with TestClient(create_app(home, engines=EngineRegistry({"fake": FakeEngine({})}))):
        pass
    failed = store.get(env.db, Run, run.id)
    assert failed is not None and failed.status is RunStatus.FAILED


@pytest.fixture
def issuer() -> FakeIssuer:
    return FakeIssuer()


@pytest.fixture
def admin(issuer: FakeIssuer) -> dict[str, str]:
    return as_(issuer, "root", groups=("stedra-admins",))


@pytest.fixture
def client(home: Home, stedra_home: Path, issuer: FakeIssuer) -> Iterator[TestClient]:
    (stedra_home / "config.yml").write_text(CONFIG)
    verifier = TokenVerifier(issuer.issuer, ["stedra-desktop"], jwks=issuer.jwks)
    engines = EngineRegistry({"fake": FakeEngine({})})
    with TestClient(create_app(home, engines=engines, verifier=verifier)) as c:
        yield c


@pytest.fixture
def repo(client: TestClient, git_repo: Path, admin: dict[str, str]) -> str:
    folder = git_repo / ".stedra" / "workflows" / "automated"
    folder.mkdir(parents=True)
    (folder / "workflow.yml").write_text(QUICK)
    ok(client.post("/repos", json={"path": str(git_repo), "name": "app"}, headers=admin), 201)
    return "app"


def _audited(client: TestClient, action: str) -> list[dict[str, Any]]:
    entries = audit.query(db_of(client), repo_ids=None, action=action, limit=10)
    return [{"actor": e.actor_name, "repo": e.repo_id, "detail": e.detail} for e in entries]


def test_settings_routes_need_admin(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    boss = grant(client, issuer, admin, "sue", "superuser")
    assert ok(client.get("/server/settings", headers=boss)) == {"capacity": 3, "slots_in_use": 0}

    refused = client.put("/server/settings", json={"capacity": 5}, headers=boss)
    assert refused.status_code == 403
    assert refused.json() == {"detail": "This needs the Admin role"}
    for bad in (0, 51, "lots"):
        response = client.put("/server/settings", json={"capacity": bad}, headers=admin)
        assert response.status_code == 422, response.text

    shown = ok(client.put("/server/settings", json={"capacity": 5}, headers=admin))
    assert shown == {"capacity": 5, "slots_in_use": 0}
    assert ok(client.get("/server/settings", headers=boss))["capacity"] == 5
    assert _audited(client, "server_settings") == [
        {"actor": "Root", "repo": None, "detail": {"capacity": 5}}
    ]


def test_settings_capacity_starts_from_config(
    home: Home, stedra_home: Path, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    """``server.capacity`` in config.yml (the Helm chart's value) until an Admin sets one."""
    (stedra_home / "config.yml").write_text(CONFIG.replace("server: {", "server: {capacity: 6, "))
    verifier = TokenVerifier(issuer.issuer, ["stedra-desktop"], jwks=issuer.jwks)
    engines = EngineRegistry({"fake": FakeEngine({})})
    with TestClient(create_app(home, engines=engines, verifier=verifier)) as client:
        assert ok(client.get("/server/settings", headers=admin))["capacity"] == 6
        ok(client.put("/server/settings", json={"capacity": 4}, headers=admin))
        assert ok(client.get("/server/settings", headers=admin))["capacity"] == 4


async def test_tick_uses_config_capacity(env: Env) -> None:
    _hold(env)
    config = Config(
        server=ServerConfig(capacity=1), defaults=DefaultsConfig(engine="fake", model="m")
    )
    server = Server(env.home, env.db, EngineRegistry({"fake": env.fake}), config)
    items = [_item(env, title=f"Item {n}") for n in range(2)]
    assert await Scheduler(server).tick() == [items[0].id]
    _go(env)
    await _drain(server)


def test_repo_settings_need_superuser(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    lead = grant(client, issuer, admin, "tom", "tech_lead")
    boss = grant(client, issuer, admin, "sue", "superuser")
    empty = {
        "test_command": None, "allowed_tools": "", "default_engine": "auto",
        "feature_workflow": "automated", "bug_workflow": "bugfix",
    }  # fmt: skip
    assert ok(client.get("/repos/app/settings", headers=lead)) == empty

    body = {"test_command": "make test", "default_engine": "claude"}
    refused = client.put("/repos/app/settings", json=body, headers=lead)
    assert refused.status_code == 403
    assert refused.json() == {"detail": "Changing repo settings needs the Superuser role on app"}
    bad = client.put("/repos/app/settings", json={"default_engine": "gpt"}, headers=boss)
    assert bad.status_code == 422

    want = {**empty, **body}
    assert ok(client.put("/repos/app/settings", json=body, headers=boss)) == want
    assert ok(client.get("/repos/app/settings", headers=lead)) == want
    tools = ok(client.put("/repos/app/settings", json={"allowed_tools": "Bash"}, headers=boss))
    assert tools == {**want, "allowed_tools": "Bash"}  # the rest kept

    repo_id = ok(client.get("/repos/app", headers=admin))["id"]
    assert _audited(client, "repo_settings") == [
        {"actor": "Sue", "repo": repo_id, "detail": {**want, "allowed_tools": "Bash"}},
        {"actor": "Sue", "repo": repo_id, "detail": want},
    ]


def test_auto_item_created_through_the_api_starts(
    client: TestClient, repo: str, admin: dict[str, str]
) -> None:
    new = {"type": "feature", "title": "Todo", "spec": "build it", "start_mode": "auto"}
    key = ok(client.post("/repos/app/work-items", json=new, headers=admin), 201)["key"]
    deadline = time.monotonic() + 20
    while (item := ok(client.get(f"/repos/app/work-items/{key}", headers=admin)))[
        "status"
    ] != "completed":
        assert time.monotonic() < deadline, item["status"]
        time.sleep(0.05)
    assert any(e["actor_name"] == "scheduler" for e in item["audit"])
