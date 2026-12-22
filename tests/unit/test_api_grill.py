from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stedra.api.app import create_app
from stedra.core.home import Home
from stedra.engines.fake import Act, FakeEngine, Script, Usage
from stedra.engines.registry import EngineRegistry


@pytest.fixture
def client(
    home: Home, stedra_home: Path, git_repo: Path
) -> Iterator[tuple[TestClient, FakeEngine, Path]]:
    (stedra_home / "config.yml").write_text("defaults: {engine: fake, model: test-model}\n")
    engine = FakeEngine(
        default=Script(
            actions=[
                Act(
                    say="I'll capture that in the foundation.",
                    tool="Write",
                    tool_input={"file_path": ".intention/goal/problem.md"},
                    write={".intention/goal/problem.md": "# Problem\n"},
                    usage=Usage(input_tokens=10, output_tokens=5, cost_usd=0.03, turns=1),
                )
            ],
            final_text="The problem document is drafted.",
        )
    )
    with TestClient(create_app(home, engines=EngineRegistry({"fake": engine}))) as test_client:
        added = test_client.post("/repos", json={"path": str(git_repo), "name": "sample"})
        assert added.status_code == 201
        yield test_client, engine, git_repo


def _wait_for_turn(client: TestClient, session_id: str) -> dict[str, object]:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = client.get(f"/repos/sample/grill/sessions/{session_id}")
        assert response.status_code == 200
        data = response.json()
        turns = data["turns"]
        if turns and turns[-1]["status"] != "queued" and turns[-1]["status"] != "running":
            return data
        time.sleep(0.01)
    raise AssertionError("Grill turn did not complete")


def test_grill_api_creates_sdk_session_and_reports_only_its_usage(
    client: tuple[TestClient, FakeEngine, Path],
) -> None:
    http, engine, git_repo = client
    response = http.post(
        "/repos/sample/grill/sessions",
        json={"intention": "Build an issue tracker", "preset": "minimum"},
    )

    assert response.status_code == 201
    started = response.json()
    session_id = started["session"]["id"]
    assert started["session"]["coverage_mode"] == "optional"
    uploaded = http.post(
        f"/repos/sample/grill/sessions/{session_id}/attachments",
        files=[("files", ("research/notes.md", b"# User interviews\n", "text/markdown"))],
    )
    assert uploaded.status_code == 201
    attachment_id = uploaded.json()[0]["id"]
    sent = http.post(
        f"/repos/sample/grill/sessions/{session_id}/messages",
        json={
            "text": "Build an issue tracker",
            "attachments": [attachment_id],
        },
        headers={"Idempotency-Key": "initial-message"},
    )
    assert sent.status_code == 202
    result = _wait_for_turn(http, session_id)

    assert result["session"]["engine"] == "fake"
    assert result["session"]["model"] == "test-model"
    assert result["session"]["document_paths"] == [
        "goal/problem.md",
        "goal/requirements.md",
    ]
    assert result["spend_usd"] == 0.03
    assert result["attachments"][0]["relative_path"] == "research/notes.md"
    assert any(event["payload"].get("role") == "user" for event in result["events"])
    assert any(event["payload"].get("role") == "assistant" for event in result["events"])
    assert engine.calls[0][2].engine_options["transport"] == "sdk"
    assert engine.calls[0][0].text == "intention-foundation-grill"
    assert "research/notes.md" in (engine.calls[0][0].args or "")
    assert not (git_repo / ".intention/goal/problem.md").exists()
    listed = http.get(f"/repos/sample/grill/sessions/{session_id}/documents").json()["documents"]
    # the generated index follows the turn's documents
    assert [d["path"] for d in listed] == [".intention/goal/problem.md", ".intention/index.md"]
    assert listed[0] == {
        "path": ".intention/goal/problem.md",
        "size": len("# Problem\n"),
        "modified": engine.calls[0][1].joinpath(".intention/goal/problem.md").stat().st_mtime_ns,
        "change": {"added": 1, "removed": 0, "new": True},  # against main
    }
    view = http.get(f"/repos/sample/grill/sessions/{session_id}").json()
    assert view["unpublished"] is True


def test_grill_api_persists_mandatory_coverage_mode(
    client: tuple[TestClient, FakeEngine, Path],
) -> None:
    http, _, _ = client
    response = http.post(
        "/repos/sample/grill/sessions",
        json={
            "intention": "Build an issue tracker",
            "preset": "minimum",
            "coverage_mode": "mandatory",
        },
    )

    assert response.status_code == 201
    session_id = response.json()["session"]["id"]
    assert response.json()["session"]["coverage_mode"] == "mandatory"
    assert (
        http.get(f"/repos/sample/grill/sessions/{session_id}").json()["session"]["coverage_mode"]
        == "mandatory"
    )


def test_grill_api_persists_custom_document_paths_and_resets_to_preset(
    client: tuple[TestClient, FakeEngine, Path],
) -> None:
    http, _, _ = client
    custom_paths = ["goal/problem.md", "solution/solution.md"]
    started = http.post(
        "/repos/sample/grill/sessions",
        json={
            "intention": "Build an issue tracker",
            "preset": "minimum",
            "custom_document_paths": custom_paths,
        },
    )

    assert started.status_code == 201
    session_id = started.json()["session"]["id"]
    assert started.json()["session"]["custom_document_paths"] == custom_paths
    assert started.json()["session"]["document_paths"] == custom_paths

    updated = http.patch(
        f"/repos/sample/grill/sessions/{session_id}",
        json={"preset": "minimum", "custom_document_paths": []},
    )
    assert updated.status_code == 200
    assert updated.json()["custom_document_paths"] == []
    assert updated.json()["document_paths"] == []

    reset = http.patch(
        f"/repos/sample/grill/sessions/{session_id}",
        json={"preset": "minimum"},
    )
    assert reset.status_code == 200
    assert reset.json()["custom_document_paths"] is None
    assert reset.json()["document_paths"] == [
        "goal/problem.md",
        "goal/requirements.md",
    ]


@pytest.mark.parametrize(
    "paths",
    [
        ["goal/problem.md", "goal/problem.md"],
        ["../../outside-foundation.md"],
    ],
)
def test_grill_api_rejects_invalid_custom_document_paths(
    client: tuple[TestClient, FakeEngine, Path],
    paths: list[str],
) -> None:
    http, _, _ = client
    response = http.post(
        "/repos/sample/grill/sessions",
        json={
            "intention": "Build an issue tracker",
            "preset": "minimum",
            "custom_document_paths": paths,
        },
    )

    assert response.status_code == 422


def test_grill_api_rejects_unknown_coverage_mode(
    client: tuple[TestClient, FakeEngine, Path],
) -> None:
    http, _, _ = client
    response = http.post(
        "/repos/sample/grill/sessions",
        json={"intention": "Build an issue tracker", "coverage_mode": "required"},
    )

    assert response.status_code == 422


def test_grill_preset_options_report_included_and_omitted_documents(
    client: tuple[TestClient, FakeEngine, Path],
) -> None:
    http, _, _ = client
    response = http.get("/repos/sample/grill/presets")

    assert response.status_code == 200
    options = {item["id"]: item for item in response.json()}
    assert options["minimum"]["included_documents"] == [
        "goal/problem.md",
        "goal/requirements.md",
    ]
    assert "goal/stakeholders.md" in options["minimum"]["omitted_documents"]
    assert options["all"]["omitted_documents"] == []


def test_grill_message_idempotency_requires_a_key_and_deduplicates(
    client: tuple[TestClient, FakeEngine, Path],
) -> None:
    http, _, _ = client
    started = http.post(
        "/repos/sample/grill/sessions",
        json={"intention": "Build an issue tracker", "preset": "lean"},
    ).json()
    session_id = started["session"]["id"]

    missing_key = http.post(
        f"/repos/sample/grill/sessions/{session_id}/messages",
        json={"text": "Add a user role"},
    )
    assert missing_key.status_code == 422

    first = http.post(
        f"/repos/sample/grill/sessions/{session_id}/messages",
        json={"text": "Add a user role"},
        headers={"Idempotency-Key": "message-2"},
    )
    duplicate = http.post(
        f"/repos/sample/grill/sessions/{session_id}/messages",
        json={"text": "different text"},
        headers={"Idempotency-Key": "message-2"},
    )

    assert first.status_code == 202
    assert duplicate.status_code == 202
    assert duplicate.json()["id"] == first.json()["id"]
