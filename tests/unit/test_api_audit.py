"""GET /audit: who sees what, filters, paging and the CSV export, over a fake Dex."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stedra.access import audit
from stedra.access.models import AuditEntry
from stedra.access.oidc import TokenVerifier
from stedra.api.app import create_app
from stedra.core import store
from stedra.core.home import Home
from stedra.engines.fake import FakeEngine
from stedra.engines.registry import EngineRegistry
from tests.unit.oidc_helpers import FakeIssuer
from tests.unit.test_api_access import CONFIG, as_, db_of, grant, ok, uid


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
    app = create_app(home, engines=EngineRegistry({"fake": FakeEngine({})}), verifier=verifier)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def repo(client: TestClient, git_repo: Path, admin: dict[str, str]) -> str:
    ok(client.post("/repos", json={"path": str(git_repo), "name": "app"}, headers=admin), 201)
    return "app"


def entries(client: TestClient, headers: dict[str, str], **params: object) -> list[dict]:  # type: ignore[type-arg]
    body = ok(client.get("/audit", params=params, headers=headers))  # type: ignore[arg-type]
    return list(body["entries"])


def test_admin_sees_all(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    grant(client, issuer, admin, "alice", "member")
    actions = {e["action"] for e in entries(client, admin)}
    assert {"add_repo", "member_set", "sign_in"} <= actions


def test_superuser_sees_repo(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    boss = grant(client, issuer, admin, "boss", "superuser")
    grant(client, issuer, admin, "alice", "member")
    seen = entries(client, boss)
    assert any(e["action"] == "member_set" and e["actor_id"] == uid("root") for e in seen)
    # sign-in rows carry no repo, so only the superuser's own are visible
    assert {e["actor_id"] for e in seen} == {uid("root"), uid("boss")}
    assert entries(client, boss, repo="app")  # repo= is allowed for a superuser there


def test_member_sees_only_own(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    grant(client, issuer, admin, "boss", "superuser")
    alice = grant(client, issuer, admin, "alice", "member")
    seen = entries(client, alice)
    assert seen and {e["actor_id"] for e in seen} == {uid("alice")}
    # an entry of someone else in another repo stays hidden, even filtered by user
    assert entries(client, alice, user=uid("boss")) == []


def test_own_entries_in_any_repo_plus_superuser_repos(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    boss = grant(client, issuer, admin, "boss", "superuser")
    db = db_of(client)
    audit.record(db, actor_id=uid("boss"), actor_name="Boss", action="elsewhere", repo_id="gone")
    audit.record(db, actor_id=uid("zed"), actor_name="Zed", action="theirs", repo_id="gone")
    actions = {e["action"] for e in entries(client, boss)}
    assert "elsewhere" in actions and "theirs" not in actions and "member_set" in actions


def test_member_sees_only_own_entries_in_repo(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    """``repo=`` for someone who isn't Superuser there narrows their own entries to that
    repo (not a 403): everyone reads their own entries."""
    alice = grant(client, issuer, admin, "alice", "tech_lead")
    db = db_of(client)
    audit.record(db, actor_id=uid("alice"), actor_name="Alice", action="mine", repo_id="gone")
    app_id = db.execute("SELECT id FROM repos WHERE name = 'app'").fetchone()["id"]
    audit.record(db, actor_id=uid("alice"), actor_name="Alice", action="here", repo_id=app_id)
    audit.record(db, actor_id=uid("zed"), actor_name="Zed", action="theirs", repo_id=app_id)
    seen = entries(client, alice, repo="app")
    assert [e["action"] for e in seen] == ["here"]  # not "mine" (another repo) nor Zed's
    assert entries(client, alice, repo="app", user=uid("zed")) == []
    assert entries(client, alice, repo="app", user=uid("alice")) == seen
    assert entries(client, admin, action="denied:read_repo_audit") == []
    stranger = as_(issuer, "nobody")
    assert entries(client, stranger, repo="app") == []


def test_denied_attempts_listed(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    alice = grant(client, issuer, admin, "alice", "member")
    refused = client.put("/repos/app/members/x@example.com", json={"role": "member"}, headers=alice)
    assert refused.status_code == 403
    denied = [e for e in entries(client, admin, action="denied:manage_members")]
    assert len(denied) == 1 and denied[0]["result"] == "denied"
    assert denied[0]["actor_id"] == uid("alice")
    assert [e["result"] for e in entries(client, alice, action="denied:manage_members")] == [
        "denied"
    ]


def test_filters(client: TestClient, repo: str, admin: dict[str, str]) -> None:
    db = db_of(client)
    audit.record(db, actor_id="x", actor_name="X", action="work_item_edit", work_item_id="CB-7")
    audit.record(db, actor_id="x", actor_name="X", action="work_item_edit", work_item_id="CB-8")
    assert [e["work_item_id"] for e in entries(client, admin, work_item="cb-7")] == ["CB-7"]
    assert len(entries(client, admin, user="x", action="work_item_edit")) == 2
    assert entries(client, admin, until="2000-01-01T00:00:00Z") == []
    assert entries(client, admin, since="2000-01-01T00:00:00Z")


def test_paging_next(client: TestClient, repo: str, admin: dict[str, str]) -> None:
    db = db_of(client)
    for i in range(5):
        audit.record(db, actor_id="x", actor_name="X", action=f"a{i}")
    first = ok(client.get("/audit", params={"user": "x", "limit": 2}, headers=admin))
    assert [e["action"] for e in first["entries"]] == ["a4", "a3"]
    assert first["next"] == first["entries"][-1]["id"]
    second = ok(
        client.get(
            "/audit", params={"user": "x", "limit": 2, "before": first["next"]}, headers=admin
        )
    )
    assert [e["action"] for e in second["entries"]] == ["a2", "a1"]
    last = ok(
        client.get(
            "/audit", params={"user": "x", "limit": 2, "before": second["next"]}, headers=admin
        )
    )
    assert [e["action"] for e in last["entries"]] == ["a0"] and last["next"] is None
    assert client.get("/audit", params={"limit": 501}, headers=admin).status_code == 422


def test_paging_with_or_actor(
    client: TestClient, repo: str, issuer: FakeIssuer, admin: dict[str, str]
) -> None:
    boss = grant(client, issuer, admin, "boss", "superuser")
    db = db_of(client)
    for i in range(4):
        audit.record(db, actor_id=uid("boss"), actor_name="Boss", action=f"mine{i}", repo_id="gone")
        audit.record(db, actor_id="x", actor_name="X", action=f"other{i}", repo_id=db_repo(db))
    seen: list[str] = []
    before = None
    while True:
        params: dict[str, object] = {"limit": 3}
        if before:
            params["before"] = before
        page = ok(client.get("/audit", params=params, headers=boss))  # type: ignore[arg-type]
        seen += [e["id"] for e in page["entries"]]
        before = page["next"]
        if before is None:
            break
    assert seen == sorted(set(seen), reverse=True)
    assert {"mine0", "other3"} <= {e["action"] for e in entries(client, boss, limit=500)}


def db_repo(db: object) -> str:
    from stedra.core.models import Repo

    return store.select(db, Repo, "1 = 1", ())[0].id  # type: ignore[arg-type]


def test_csv_export(client: TestClient, repo: str, admin: dict[str, str]) -> None:
    response = client.get("/audit", params={"format": "csv"}, headers=admin)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == 'attachment; filename="stedra-audit.csv"'
    lines = response.text.splitlines()
    assert lines[0].startswith("id,ts,actor_id,actor_name,action")
    assert any("add_repo" in line for line in lines[1:])


def test_csv_neutralises_formulas() -> None:
    evil = AuditEntry(
        actor_id="x", actor_name="=HYPERLINK(\"http://evil\")", action="+cmd", repo_id="-1",
        run_id="@r", work_item_id="\tx",
    )  # fmt: skip
    rows = audit.to_csv([evil]).splitlines()[1:]
    text = "\n".join(rows)
    assert "'=HYPERLINK" in text and ",'+cmd," in text and ",'-1," in text
    assert ",'@r," in text and "'\tx" in text
    spaced = [AuditEntry(actor_id="x", actor_name=name, action="a")
              for name in (" =1+1", "\u200b@SUM(A1)", "\n=1")]  # fmt: skip
    assert audit.to_csv(spaced).count("'") == 3
    plain = AuditEntry(actor_id="x", actor_name="Ana - QA", action="a")
    assert "'" not in audit.to_csv([plain])


def test_csv_pages_with_next_before(client: TestClient, repo: str, admin: dict[str, str]) -> None:
    db = db_of(client)
    for i in range(7):
        audit.record(db, actor_id="x", actor_name="X", action=f"a{i}")
    ids: list[str] = []
    params: dict[str, object] = {"format": "csv", "user": "x", "limit": 3}
    while True:
        response = client.get("/audit", params=params, headers=admin)  # type: ignore[arg-type]
        assert response.status_code == 200
        ids += [row.split(",")[0] for row in response.text.splitlines()[1:]]
        cursor = response.headers.get("x-next-before")
        if cursor is None:
            break
        params["before"] = cursor
    assert len(ids) == 7 and len(set(ids)) == 7 and ids == sorted(ids, reverse=True)
