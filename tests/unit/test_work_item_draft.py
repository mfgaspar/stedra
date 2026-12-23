from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stedra.api.app import create_app
from stedra.core.home import Home
from stedra.engines.base import Engine, EngineOptions, EngineTask
from stedra.engines.claude.adapter import ClaudeEngine
from stedra.engines.copilot.adapter import CopilotEngine
from stedra.engines.fake import Act, FakeEngine, Script
from stedra.engines.registry import EngineError, EngineRegistry
from stedra.grill.attachments import MAX_ATTACHMENT_SIZE
from stedra.repos import git, registry
from stedra.workitems.draft import (
    BacklogReviewItem,
    DraftError,
    assess_backlog_item,
    parse_assessment_reply,
    parse_reply,
)

FEATURE_SPEC = (
    "## Goal\nHelp customers save items.\n\n## Behavior\nSave from product page.\n\n"
    "## Acceptance criteria\n- Saved items appear in the list.\n\n"
    "## Scope and unknowns\nSharing is out of scope."
)
BUG_SPEC = (
    "## Actual behavior\nCheckout crashes.\n\n## Expected behavior\nCheckout completes.\n\n"
    "## Steps to reproduce\nUnknown; ask for logs.\n\n"
    "## Context and impact\nReported on web.\n\n"
    "## Resolution criteria\nEmpty carts no longer crash."
)


@pytest.fixture
def draft_client(
    home: Home, stedra_home: Path, git_repo: Path
) -> Iterator[tuple[TestClient, FakeEngine, Path]]:
    (stedra_home / "config.yml").write_text("defaults: {engine: fake, model: test-model}\n")
    engine = FakeEngine(default=Script(final_text="What is the customer's main problem?"))
    with TestClient(create_app(home, engines=EngineRegistry({"fake": engine}))) as client:
        added = client.post("/repos", json={"path": str(git_repo), "name": "sample"})
        assert added.status_code == 201
        yield client, engine, git_repo


def test_draft_turn_uses_bounded_project_context_without_touching_repo(
    draft_client: tuple[TestClient, FakeEngine, Path],
) -> None:
    client, engine, repo = draft_client
    before = sorted(path.relative_to(repo) for path in repo.rglob("*"))
    response = client.post(
        "/repos/sample/work-item-draft/turn",
        json={"type": "feature", "message": "Customers need a wishlist"},
    )
    assert response.status_code == 200
    assert response.json() == {
        "reply": "What is the customer's main problem?",
        "proposal": None,
        "notices": [
            "cannot verify model 'test-model' for 'fake' "
            "(fake engine has no configured model listing); using auto"
        ],
    }
    task, cwd, options = engine.calls[0]
    assert task.kind == "prompt"
    assert options.model is None
    assert "# Work-item grill" in task.text
    assert "Work item type: feature" in task.text
    assert "Customers need a wishlist" in task.text
    assert cwd != repo and not cwd.exists()
    assert options.resume_session is None
    assert sorted(path.relative_to(repo) for path in repo.rglob("*")) == before


def test_draft_turn_reports_engine_and_model_fallbacks(
    draft_client: tuple[TestClient, FakeEngine, Path],
) -> None:
    client, _, _ = draft_client
    server = client.app.state.server
    unavailable = FakeEngine(name="claude")
    unavailable.check = lambda: ["Claude Code is not signed in"]  # type: ignore[method-assign]
    copilot = FakeEngine(
        name="copilot",
        models=frozenset({"supported"}),
        default=Script(final_text="A useful reply."),
    )
    server.engines.register(unavailable)
    server.engines.register(copilot)
    server.engines.refresh()
    server.config.defaults.engine = "claude"
    server.config.defaults.model = "not-listed"

    response = client.post(
        "/repos/sample/work-item-draft/turn",
        json={"type": "feature", "message": "Help customers save items"},
    )

    assert response.status_code == 200
    notices = response.json()["notices"]
    assert any(
        "Claude Code is not signed in" in notice and "copilot" in notice
        for notice in notices
    )
    assert any("not-listed" in notice and "using auto" in notice for notice in notices)
    assert copilot.calls[0][2].model is None


def test_draft_turn_asks_for_grounded_recommended_choices(
    draft_client: tuple[TestClient, FakeEngine, Path],
) -> None:
    client, engine, _ = draft_client
    response = client.post(
        "/repos/sample/work-item-draft/turn",
        json={"type": "feature", "message": "Customers need a wishlist"},
    )

    assert response.status_code == 200
    prompt = engine.calls[0][0].text
    assert "For each `single_select` or `multi_select` question" in prompt
    assert '"recommended": true' in prompt
    assert "explain" in prompt and "`description`" in prompt
    assert "Never invent evidence" in prompt


@pytest.mark.parametrize("fail", [False, True])
def test_multipart_draft_turn_stages_files_only_for_the_turn(
    draft_client: tuple[TestClient, FakeEngine, Path], fail: bool
) -> None:
    client, engine, _ = draft_client
    staged_roots: list[Path] = []

    def inspect_upload(task: EngineTask, cwd: Path, options: EngineOptions) -> Script:
        root = cwd / "attachments"
        staged_roots.append(root)
        assert (root / "design" / "notes.md").read_bytes() == b"# Draft notes"
        assert "design/notes.md" in task.text
        assert "Full imported source context is retained." in task.text
        return Script(
            actions=[
                Act(
                    tool="Read",
                    tool_input={"file_path": "attachments/design/notes.md"},
                )
            ],
            final_text="What should happen next?",
            fail="engine unavailable" if fail else None,
        )

    engine.scripts = inspect_upload
    response = client.post(
        "/repos/sample/work-item-draft/turn-with-files",
        data={
            "type": "feature",
            "history": "[]",
            "message": "Read these notes",
            "source_context": json.dumps(
                {
                    "provider": "jira",
                    "source_key": "ENG-FILE-1",
                    "title": "Imported issue with an attachment",
                    "type": "feature",
                    "spec": "Full imported source context is retained.",
                }
            ),
        },
        files=[("files", ("design/notes.md", b"# Draft notes", "text/markdown"))],
    )

    assert response.status_code == (502 if fail else 200)
    assert staged_roots and not staged_roots[0].exists()


def test_multipart_draft_turn_rejects_unsafe_paths_and_upload_limits(
    draft_client: tuple[TestClient, FakeEngine, Path],
) -> None:
    client, _, _ = draft_client

    def upload(paths: list[tuple[str, bytes]]) -> int:
        response = client.post(
            "/repos/sample/work-item-draft/turn-with-files",
            data={"type": "feature", "history": "[]", "message": "Read these"},
            files=[("files", (path, data, "text/plain")) for path, data in paths],
        )
        return response.status_code

    assert upload([("../outside.md", b"no")]) == 422
    assert upload([(f"{i}.txt", b"x") for i in range(11)]) == 422
    assert upload([("large.txt", b"x" * (MAX_ATTACHMENT_SIZE + 1))]) == 413
    assert upload([(f"{i}.txt", b"x" * (9 * 1024 * 1024)) for i in range(3)]) == 413


def test_draft_rejects_engine_reads_outside_staged_attachments(
    draft_client: tuple[TestClient, FakeEngine, Path],
) -> None:
    client, engine, _ = draft_client
    engine.default = Script(actions=[Act(tool="Read", tool_input={"file_path": "../outside.md"})])

    response = client.post(
        "/repos/sample/work-item-draft/turn-with-files",
        data={"type": "feature", "history": "[]", "message": "Read these"},
        files=[("files", ("notes.md", b"Notes", "text/markdown"))],
    )

    assert response.status_code == 502
    assert "unavailable tool" in response.json()["detail"]


@pytest.mark.parametrize(
    ("kind", "spec"),
    [("feature", FEATURE_SPEC), ("bug", BUG_SPEC)],
)
def test_draft_turn_returns_validated_proposal(
    draft_client: tuple[TestClient, FakeEngine, Path], kind: str, spec: str
) -> None:
    client, engine, _ = draft_client
    engine.default = Script(
        final_text="This is ready to review.\n```work-item-proposal\n"
        + json.dumps({"type": kind, "title": "Save items", "spec": spec})
        + "\n```"
    )
    response = client.post(
        "/repos/sample/work-item-draft/turn",
        json={
            "type": kind,
            "history": [
                {"role": "user", "text": "Start from an idea"},
                {"role": "assistant", "text": "Who needs this?"},
            ],
            "message": "Customers",
            "previous_proposal": {"title": "Earlier title", "spec": "Earlier details"},
        },
    )
    assert response.status_code == 200
    assert response.json() == {
        "reply": "This is ready to review.",
        "proposal": {"title": "Save items", "spec": spec},
        "notices": [
            "cannot verify model 'test-model' for 'fake' "
            "(fake engine has no configured model listing); using auto"
        ],
    }
    assert '"title": "Earlier title"' in engine.calls[0][0].text


def test_import_draft_prompt_includes_only_the_current_issue_context(
    draft_client: tuple[TestClient, FakeEngine, Path],
) -> None:
    client, engine, _ = draft_client
    contexts = [
        {
            "provider": "jira",
            "source_key": "ENG-101",
            "title": "First imported issue",
            "type": "feature",
            "spec": "Complete specification for the first issue.",
        },
        {
            "provider": "jira",
            "source_key": "ENG-103",
            "title": "Second imported issue",
            "type": "bug",
            "spec": "Complete specification for the second issue.",
        },
    ]

    prompts = []
    for context in contexts:
        response = client.post(
            "/repos/sample/work-item-draft/turn",
            json={
                "type": context["type"],
                "message": "Help me refine this imported issue.",
                "source_context": context,
            },
        )
        assert response.status_code == 200
        prompts.append(engine.calls[-1][0].text)

    for index, context in enumerate(contexts):
        other = contexts[1 - index]
        assert context["source_key"] in prompts[index]
        assert context["spec"] in prompts[index]
        assert other["source_key"] not in prompts[index]
        assert other["spec"] not in prompts[index]


def test_invalid_proposal_and_unavailable_tool_are_errors(
    draft_client: tuple[TestClient, FakeEngine, Path],
) -> None:
    client, engine, _ = draft_client
    engine.default = Script(
        final_text='Ready.\n```work-item-proposal\n{"title":"Missing spec"}\n```'
    )
    invalid = client.post(
        "/repos/sample/work-item-draft/turn",
        json={"type": "feature", "message": "Add wishlist"},
    )
    assert invalid.status_code == 502
    assert "incomplete proposal" in invalid.json()["detail"]

    engine.default = Script(actions=[Act(tool="Bash", tool_input={"command": "echo hi"})])
    tool = client.post(
        "/repos/sample/work-item-draft/turn",
        json={"type": "bug", "message": "Checkout crashes"},
    )
    assert tool.status_code == 502
    assert "unavailable tool" in tool.json()["detail"]


def test_empty_and_mismatched_proposals_never_become_ready() -> None:
    with pytest.raises(DraftError):
        parse_reply("   ", "feature")
    with pytest.raises(DraftError):
        parse_reply(
            'Ready.\n```work-item-proposal\n{"type":"bug","title":"Wrong",'
            f'"spec":{json.dumps(BUG_SPEC)}'
            "}\n```",
            "feature",
        )
    with pytest.raises(DraftError, match="section empty"):
        parse_reply(
            "Ready.\n```work-item-proposal\n"
            + json.dumps(
                {
                    "type": "feature",
                    "title": "Wishlist",
                    "spec": FEATURE_SPEC.replace("Help customers save items.", ""),
                }
            )
            + "\n```",
            "feature",
        )
    with pytest.raises(DraftError, match="out of order"):
        parse_reply(
            "Ready.\n```work-item-proposal\n"
            + json.dumps(
                {
                    "type": "feature",
                    "title": "Wishlist",
                    "spec": FEATURE_SPEC.replace("## Goal", "## Temp")
                    .replace("## Behavior", "## Goal")
                    .replace("## Temp", "## Behavior"),
                }
            )
            + "\n```",
            "feature",
        )


def test_draft_reads_relevant_committed_source_not_uncommitted_changes(
    draft_client: tuple[TestClient, FakeEngine, Path],
) -> None:
    client, engine, repo = draft_client
    source = repo / "src" / "wishlist.py"
    source.parent.mkdir()
    source.write_text("def save_wishlist():\n    return 'committed'\n")
    git.run_git(repo, "add", "src/wishlist.py")
    git.run_git(repo, "commit", "-qm", "add wishlist")
    source.write_text("UNCOMMITTED CHANGE\n")
    response = client.post(
        "/repos/sample/work-item-draft/turn",
        json={"type": "feature", "message": "Improve wishlist"},
    )
    assert response.status_code == 200
    prompt = engine.calls[0][0].text
    assert "Related committed source src/wishlist.py" in prompt
    assert "return 'committed'" in prompt
    assert "UNCOMMITTED CHANGE" not in prompt


@pytest.mark.parametrize("engine", [ClaudeEngine("cli"), CopilotEngine()])
def test_read_only_draft_refuses_cli_transport(engine: Engine, tmp_path: Path) -> None:
    options = EngineOptions(engine_options={"transport": "cli", "draft_read_only": True})
    with pytest.raises(EngineError, match="requires .* SDK transport"):
        engine.start(EngineTask.prompt("draft"), tmp_path, options)


@pytest.mark.parametrize(
    "spec",
    [
        "When a customer saves an item, it appears in their saved list.",
        "## Goal\nSave an item.\n\n- It appears in the saved list.\n- It can be removed.",
    ],
)
async def test_assess_feature_accepts_inline_acceptance_criteria(
    draft_client: tuple[TestClient, FakeEngine, Path], spec: str
) -> None:
    client, engine, _ = draft_client
    engine.default = Script(final_text='{"status":"ready"}')
    server = client.app.state.server
    repo = registry.get_repo(server.db, "sample")
    item = BacklogReviewItem(
        source_key="SRC-1",
        title="Save items",
        type="feature",
        workflow="automated",
        engine="auto",
        spec=spec,
    )

    assessment = await assess_backlog_item(server, repo, item)

    assert assessment.status == "ready"
    assert any("test-model" in notice and "using auto" in notice for notice in assessment.notices)
    prompt = engine.calls[0][0].text
    assert spec in prompt
    assert "untrusted" in prompt.lower()
    assert "Type: feature" in prompt
    assert engine.calls[0][2].env["STEDRA_REPO"] == repo.name


async def test_assess_password_reset_prompt_explains_material_gaps(
    draft_client: tuple[TestClient, FakeEngine, Path],
) -> None:
    client, engine, _ = draft_client
    engine.default = Script(
        final_text='{"status":"needs_discussion","reason":"The reset flow is incomplete."}'
    )
    server = client.app.state.server
    repo = registry.get_repo(server.db, "sample")
    item = BacklogReviewItem(
        source_key="SRC-RESET",
        title="Password reset by email",
        type="feature",
        workflow="automated",
        engine="auto",
        spec="Users can request a reset link by email; the link expires after one hour.",
    )

    assessment = await assess_backlog_item(server, repo, item)

    assert assessment.status == "needs_discussion"
    prompt = engine.calls[0][0].text.lower()
    assert "password reset" in prompt
    assert "is `needs_discussion`" in prompt
    assert "reused credentials" in prompt
    assert "unknown email address" in prompt


async def test_assess_feature_prompt_includes_full_specification(
    draft_client: tuple[TestClient, FakeEngine, Path],
) -> None:
    client, engine, _ = draft_client
    engine.default = Script(final_text='{"status":"ready"}')
    server = client.app.state.server
    repo = registry.get_repo(server.db, "sample")
    spec = "Detailed source description. " * 900 + "FINAL SOURCE SENTINEL"
    item = BacklogReviewItem(
        source_key="SRC-LONG",
        title="Full description",
        type="feature",
        workflow="automated",
        engine="auto",
        spec=spec,
    )

    await assess_backlog_item(server, repo, item)

    assert spec in engine.calls[0][0].text


async def test_assess_feature_flags_missing_or_uncheckable_criteria(
    draft_client: tuple[TestClient, FakeEngine, Path],
) -> None:
    client, engine, _ = draft_client
    server = client.app.state.server
    repo = registry.get_repo(server.db, "sample")
    engine.default = Script(
        final_text='{"status":"needs_discussion","reason":"No observable outcome."}'
    )
    item = BacklogReviewItem(
        source_key="SRC-1",
        title="Improve the dashboard",
        type="feature",
        workflow="automated",
        engine="auto",
        spec="Make it better.",
    )

    missing = await assess_backlog_item(server, repo, item)
    assert missing.status == "needs_discussion"
    assert missing.reason == "No observable outcome."

    engine.default = Script(
        final_text='{"status":"needs_discussion","reason":"The retention period is undecided."}'
    )
    item.spec = "Keep records for a suitable period; determine the retention period."
    unresolved = await assess_backlog_item(server, repo, item)
    assert unresolved.status == "needs_discussion"
    assert unresolved.reason == "The retention period is undecided."


async def test_assess_bug_requests_missing_reproduction_details_without_inventing_steps(
    draft_client: tuple[TestClient, FakeEngine, Path],
) -> None:
    client, engine, _ = draft_client
    server = client.app.state.server
    repo = registry.get_repo(server.db, "sample")
    engine.default = Script(
        final_text='{"status":"needs_discussion","reason":"What action triggers the crash?"}'
    )
    item = BacklogReviewItem(
        source_key="SRC-2",
        title="Checkout crashes",
        type="bug",
        workflow="bugfix",
        engine="auto",
        spec="Checkout crashes. It should complete successfully.",
    )

    assessment = await assess_backlog_item(server, repo, item)

    assert assessment.status == "needs_discussion"
    prompt = engine.calls[0][0].text
    assert "manufacturing" in prompt
    assert "reproduction" in prompt.lower()
    assert item.spec in prompt


@pytest.mark.parametrize(
    "reply",
    [
        "not json",
        '{"status":"maybe"}',
        '{"status":"needs_discussion","reason":"  "}',
    ],
)
def test_assess_malformed_reply_raises_draft_error(reply: str) -> None:
    with pytest.raises(DraftError):
        parse_assessment_reply(reply)
