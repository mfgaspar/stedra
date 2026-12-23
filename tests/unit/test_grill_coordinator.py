from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from stedra.core import store
from stedra.core.config import Config, DefaultsConfig
from stedra.core.db import Database, utcnow
from stedra.core.home import Home
from stedra.core.models import Repo
from stedra.engines.base import (
    EngineOptions,
    EngineTask,
    NoticeEvent,
    PlanEvent,
    PlanItem,
    ProgressEvent,
    TaskEvent,
    TextDeltaEvent,
)
from stedra.engines.fake import Act, FakeEngine, Script, Usage
from stedra.engines.registry import EngineRegistry
from stedra.grill import presets
from stedra.grill import store as grill_store
from stedra.grill.coordinator import GrillCoordinator
from stedra.grill.models import (
    GrillEventKind,
    GrillSession,
    GrillSessionStatus,
    GrillTurn,
    GrillTurnStatus,
)
from stedra.repos import git, registry


def _session(
    db: Database,
    home: Home,
    git_repo: Path,
    *,
    preset: str = "shipped-defaults",
    coverage_mode: str = "optional",
) -> tuple[Repo, GrillSession]:
    repo = registry.add_repo(db, home, str(git_repo))
    session = grill_store.create_session(
        db,
        repo,
        by="Root",
        intention="Build a project",
        preset=preset,
        coverage_mode=coverage_mode,
        engine="copilot",
        model="gpt-test",
        branch="intention-foundation/grill-test",
        worktree_path="/tmp/grill-test",
    )
    return repo, session


def test_events_are_ordered_and_message_keys_are_idempotent(
    db: Database, home: Home, git_repo: Path
) -> None:
    _, session = _session(db, home, git_repo)

    turn = grill_store.enqueue_turn(db, session, "message-1", {"text": "hello", "by": "Root"})
    duplicate = grill_store.enqueue_turn(
        db, session, "message-1", {"text": "different", "by": "Root"}
    )

    assert duplicate.id == turn.id
    events = grill_store.events(db, session.id)
    assert [event.seq for event in events] == [1, 2]
    assert events[1].kind is GrillEventKind.MESSAGE
    assert turn.status is GrillTurnStatus.QUEUED


def test_create_session_archives_prior_session_and_keeps_history(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo, previous = _session(db, home, git_repo)

    current = grill_store.create_session(
        db,
        repo,
        by="Root",
        intention="Continue with a new idea",
        preset="lean",
        engine="claude",
        model="sonnet",
        branch="intention-foundation/grill-next",
        worktree_path="/tmp/grill-next",
    )

    archived = store.get(db, GrillSession, previous.id)
    assert archived is not None
    assert archived.status is GrillSessionStatus.ARCHIVED
    assert current.status is GrillSessionStatus.ACTIVE
    assert len(grill_store.sessions(db, repo.id)) == 2


def test_mandatory_prompt_requires_only_the_selected_preset_documents(
    db: Database, home: Home, git_repo: Path
) -> None:
    _, session = _session(db, home, git_repo, preset="minimum", coverage_mode="mandatory")
    turn = grill_store.enqueue_turn(
        db, session, "mandatory-start", {"text": "Build an issue tracker"}
    )
    from stedra.api.app import Server

    server = Server(
        home,
        db,
        EngineRegistry({"fake": FakeEngine()}),
        Config(defaults=DefaultsConfig(engine="fake")),
    )
    prompt = GrillCoordinator(server)._prompt(session, turn)

    assert "Document coverage mode: mandatory" in prompt
    for path in presets.paths(presets.Preset.MINIMUM):
        assert f"- {path}" in prompt
    assert "Required documents from the Minimum:" in prompt
    assert "Other catalog documents are optional" in prompt
    assert "- goal/glossary.md" not in prompt
    assert "provide clickable options in a `grill-question` JSON fence" in prompt
    assert 'mark exactly one option with `"recommended": true`' in prompt
    assert "still choose a tentative recommendation" in prompt


@pytest.mark.parametrize(
    ("custom_paths", "expected_required"),
    [
        (["solution/solution.md"], "- solution/solution.md"),
        ([], "(none)"),
    ],
)
def test_custom_mandatory_prompt_requires_only_custom_documents(
    db: Database,
    home: Home,
    git_repo: Path,
    custom_paths: list[str],
    expected_required: str,
) -> None:
    _, session = _session(db, home, git_repo, preset="minimum", coverage_mode="mandatory")
    session.custom_document_paths = custom_paths
    turn = grill_store.enqueue_turn(
        db, session, "custom-mandatory-start", {"text": "Build an issue tracker"}
    )
    from stedra.api.app import Server

    server = Server(
        home,
        db,
        EngineRegistry({"fake": FakeEngine()}),
        Config(defaults=DefaultsConfig(engine="fake")),
    )
    prompt = GrillCoordinator(server)._prompt(session, turn)

    assert "Required documents from the Custom selection:" in prompt
    assert expected_required in prompt
    if not custom_paths:
        assert "- goal/problem.md" not in prompt


def test_optional_custom_prompt_prioritizes_selected_documents_without_forbidding_others(
    db: Database, home: Home, git_repo: Path
) -> None:
    _, session = _session(db, home, git_repo, preset="minimum")
    session.custom_document_paths = ["solution/solution.md"]
    turn = grill_store.enqueue_turn(
        db, session, "optional-custom-start", {"text": "Build an issue tracker"}
    )
    from stedra.api.app import Server

    server = Server(
        home,
        db,
        EngineRegistry({"fake": FakeEngine()}),
        Config(defaults=DefaultsConfig(engine="fake")),
    )
    prompt = GrillCoordinator(server)._prompt(session, turn)

    assert "Document selection reference: Custom selection" in prompt
    assert "- solution/solution.md" in prompt
    assert "Other catalog documents are also available" in prompt


def test_coordinator_runs_serialized_sdk_turns_in_a_grill_worktree(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = registry.add_repo(db, home, str(git_repo))
    engine = FakeEngine(
        default=Script(
            actions=[
                Act(
                    tool="Read",
                    tool_input={"file_path": "goal/problem.md"},
                ),
                Act(
                    say="I have enough detail to draft requirements.",
                    tool="Write",
                    tool_input={"file_path": "goal/requirements.md"},
                    write={"goal/requirements.md": "# Requirements\n"},
                    usage=Usage(input_tokens=12, output_tokens=7, cost_usd=0.02, turns=1),
                ),
                Act(tool="Bash", tool_input={"command": "cat .env"}),
                Act(tool="Grep", tool_input={"pattern": "private phrase"}),
                Act(
                    tool="Grep",
                    tool_input={"patterns": ["phrase one", "phrase two"]},
                ),
                Act(
                    tool="CustomSensitiveTool",
                    tool_input={"path": "../outside.txt", "secret": "private"},
                ),
            ],
            final_text="Drafted requirements.",
        )
    )
    from stedra.api.app import Server

    server = Server(
        home,
        db,
        EngineRegistry({"fake": engine}),
        Config(defaults=DefaultsConfig(engine="fake")),
    )
    coordinator = GrillCoordinator(server)
    session = coordinator.create_session(
        repo, intention="Build an issue tracker", preset="minimum", by="Root"
    )
    turn = coordinator.enqueue(session, "Start with the problem", key="message-1", by="Root")

    asyncio.run(coordinator.run_next(repo, session))

    completed = store.get(db, GrillTurn, turn.id)
    assert completed is not None
    assert completed.status is GrillTurnStatus.COMPLETED
    assert completed.result is not None
    assert completed.result["usage"]["cost_usd"] == 0.02
    assert (Path(session.worktree_path) / "goal/requirements.md").read_text() == (
        "# Requirements\n"
    )
    assert not (git_repo / "goal/requirements.md").exists()
    assert engine.calls[0][0].kind == "skill"
    assert engine.calls[0][0].text == "intention-foundation-grill"
    assert "Build an issue tracker" in (engine.calls[0][0].args or "")
    assert "Document coverage mode: optional" in (engine.calls[0][0].args or "")
    assert "- goal/problem.md" in (engine.calls[0][0].args or "")
    assert "goal/stakeholders.md" not in (engine.calls[0][0].args or "")
    assert engine.calls[0][2].engine_options["transport"] == "sdk"
    assert engine.calls[0][2].resume_session is None
    assert any(
        event.kind is GrillEventKind.MESSAGE and event.payload.get("role") == "assistant"
        for event in grill_store.events(db, session.id)
    )
    assert any(event.kind is GrillEventKind.USAGE for event in grill_store.events(db, session.id))
    activities = [
        event
        for event in grill_store.events(db, session.id)
        if event.kind is GrillEventKind.ACTIVITY
    ]
    starts = [event for event in activities if event.payload["state"] == "running"]
    completions = [event for event in activities if event.payload["state"] != "running"]
    assert [event.payload["category"] for event in starts] == [
        "read",
        "file_change",
        "command",
        "search",
        "search",
        "other",
    ]
    assert [event.payload["count"] for event in starts] == [1, 1, 1, 1, 2, 1]
    assert starts[0].payload["path"] == "goal/problem.md"
    assert starts[1].payload["path"] == "goal/requirements.md"
    assert starts[-1].payload["label"] == "Agent action"
    assert [event.payload["activity_seq"] for event in completions] == [
        start.seq for start in starts
    ]
    assert [event.payload["duration_ms"] for event in completions] == [1] * len(starts)
    assert all(
        not any(key in event.payload for key in ("command", "pattern", "patterns", "secret"))
        for event in activities
    )
    assert all(
        not any(
            secret in str(event.payload)
            for secret in (
                "cat .env",
                "phrase two",  # only a search's first phrase is shown, as its query
                "../outside.txt",
                "CustomSensitiveTool",
            )
        )
        for event in activities
    )
    assert all("call-" not in str(event.payload) for event in activities)


def test_coordinator_persists_reasoning_plan_and_subagent_activity(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = registry.add_repo(db, home, str(git_repo))
    engine = FakeEngine(
        default=Script(
            actions=[
                Act(
                    progress=ProgressEvent(
                        stage="thinking",
                        detail="\x00Checking\n  the brief " + "y" * 700,
                    )
                ),
                Act(
                    plan=PlanEvent(
                        (
                            PlanItem("Read docs", "completed"),
                            PlanItem("\x00", "pending"),
                            PlanItem("Draft", "in_progress"),
                        )
                    )
                ),
                Act(
                    tool="Bash",
                    tool_input={"command": "secret --token abc", "description": "List files"},
                ),
                Act(tool="Task", tool_input={"description": "Survey docs"}),
                Act(tool="Read", tool_input={}, parent_call_id="task-1"),
            ],
            final_text="Finished",
        )
    )
    from stedra.api.app import Server

    server = Server(
        home,
        db,
        EngineRegistry({"fake": engine}),
        Config(defaults=DefaultsConfig(engine="fake")),
    )
    coordinator = GrillCoordinator(server)
    session = coordinator.create_session(
        repo, intention="Build an issue tracker", preset="minimum", by="Root"
    )
    coordinator.enqueue(session, "Start", key="rich-test", by="Root")

    asyncio.run(coordinator.run_next(repo, session))

    events = grill_store.events(db, session.id)
    progress = [e.payload for e in events if e.kind is GrillEventKind.PROGRESS]
    thinking, plan = progress
    assert thinking["stage"] == "thinking" and thinking["detail"].startswith("Checking the brief y")
    assert len(thinking["detail"]) <= 2000 and "\x00" not in thinking["detail"]
    assert plan["stage"] == "plan"
    assert plan["items"] == [
        {"text": "Read docs", "status": "completed"},
        {"text": "Draft", "status": "in_progress"},
    ]
    running = [
        e.payload
        for e in events
        if e.kind is GrillEventKind.ACTIVITY and e.payload.get("state") == "running"
    ]
    assert running[0]["category"] == "command" and running[0]["description"] == "List files"
    assert running[1]["category"] == "subagent" and running[1]["description"] == "Survey docs"
    assert running[2].get("subagent") is True and "subagent" not in running[0]
    assert "secret" not in str([e.payload for e in events])


def test_coordinator_persists_results_files_notices_and_tasks(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = registry.add_repo(db, home, str(git_repo))
    engine = FakeEngine(
        default=Script(
            actions=[
                Act(event=NoticeEvent("model", "Model: claude-x")),
                Act(event=TaskEvent("t1", "Survey docs", "running")),
                Act(event=TaskEvent("t1", "Survey docs", "running", tool_uses=3)),
                Act(
                    tool="Bash",
                    tool_input={"command": "ls"},
                    tool_output="a\nb\nc\nd\ne\nf\ng\nh",
                ),
                Act(tool="Grep", tool_input={"pattern": "TODO"}, tool_output="x.md\ny.md"),
                Act(
                    tool="Write",
                    tool_input={"file_path": "docs/new.md", "content": "one\ntwo"},
                    write={"docs/new.md": "one\ntwo"},
                ),
                Act(
                    tool="Edit",
                    tool_input={"file_path": "README.md", "old_string": "a", "new_string": "b\nc"},
                ),
                Act(
                    tool="Bash",
                    tool_input={"command": "false"},
                    tool_output="Exit code 2\nboom",
                    tool_error=True,
                ),
                Act(event=NoticeEvent("denied", "Permission denied: Bash", "rm -rf x", "warning")),
                Act(event=TaskEvent("t1", "Survey docs", "completed", "Found 3 gaps")),
            ],
            final_text="Finished",
        )
    )
    from stedra.api.app import Server

    server = Server(
        home, db, EngineRegistry({"fake": engine}), Config(defaults=DefaultsConfig(engine="fake"))
    )
    coordinator = GrillCoordinator(server)
    session = coordinator.create_session(repo, intention="Build it", preset="minimum", by="Root")
    (Path(session.worktree_path) / "README.md").write_text("a")
    coordinator.enqueue(session, "Start", key="detail-test", by="Root")

    asyncio.run(coordinator.run_next(repo, session))

    events = grill_store.events(db, session.id)
    progress = [e.payload for e in events if e.kind is GrillEventKind.PROGRESS]
    stages = [p["stage"] for p in progress]
    assert stages == ["notice", "task", "notice", "task", "files"]
    assert progress[0]["label"] == "Model: claude-x"
    assert progress[1]["state"] == "running" and progress[3]["detail"] == "Found 3 gaps"
    assert progress[2]["category"] == "denied" and progress[2]["severity"] == "warning"
    assert progress[4]["items"] == [
        {"path": "docs/new.md", "action": "created"},
        {"path": "README.md", "action": "edited"},
    ]
    done = [
        e.payload for e in events if e.kind is GrillEventKind.ACTIVITY and "result" in e.payload
    ]
    assert done[0]["result"] == {"exit_code": 0, "output": "c\nd\ne\nf\ng\nh"}
    assert done[1]["result"] == {"hits": 2}
    assert done[-1]["state"] == "failed"
    assert done[-1]["result"]["exit_code"] == 2 and "boom" in done[-1]["result"]["error"]
    running = [
        e.payload
        for e in events
        if e.kind is GrillEventKind.ACTIVITY and e.payload.get("state") == "running"
    ]
    assert running[1]["query"] == "TODO"
    assert running[2]["change"] == {"added": 2, "removed": 0, "preview": ["+ one", "+ two"]}
    assert running[3]["change"]["removed"] == 1 and running[3]["change"]["added"] == 2


def test_coordinator_stores_streamed_reply_text_in_pieces(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = registry.add_repo(db, home, str(git_repo))
    piece = "word " * 30  # 150 characters
    engine = FakeEngine(
        default=Script(
            actions=[
                Act(event=TextDeltaEvent("m1", piece)),
                Act(event=TextDeltaEvent("m1", "tail\x00")),  # too short to store on its own
                Act(event=TextDeltaEvent("m1", piece)),
                Act(say="Final reply"),
            ],
            final_text="Final reply",
        )
    )
    from stedra.api.app import Server

    server = Server(
        home, db, EngineRegistry({"fake": engine}), Config(defaults=DefaultsConfig(engine="fake"))
    )
    coordinator = GrillCoordinator(server)
    session = coordinator.create_session(repo, intention="Build it", preset="minimum", by="Root")
    coordinator.enqueue(session, "Start", key="stream-test", by="Root")

    asyncio.run(coordinator.run_next(repo, session))

    events = grill_store.events(db, session.id)
    chunks = [e.payload for e in events if e.payload.get("stage") == "stream"]
    assert [c["index"] for c in chunks] == [0, 1]
    assert chunks[0]["text"] == piece and chunks[1]["text"] == "tail" + piece
    assert engine.calls[0][2].engine_options["stream_text"] is True
    final = [
        e for e in events if e.kind is GrillEventKind.MESSAGE and e.payload["role"] == "assistant"
    ]
    assert final[-1].payload["text"] == "Final reply"
    assert final[-1].seq > max(e.seq for e in events if e.payload.get("stage") == "stream")


def test_coordinator_persists_only_safe_progress_event_payloads(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = registry.add_repo(db, home, str(git_repo))
    engine = FakeEngine(
        default=Script(
            actions=[
                Act(
                    progress=ProgressEvent(
                        stage="thinking",
                        label="raw private reasoning that must not be persisted",
                    )
                ),
                Act(progress=ProgressEvent(stage="intent", label="Investigating docs")),
                Act(
                    progress=ProgressEvent(
                        stage="intent",
                        label=("\x00Review\t" + "x" * 140 + "\x7f"),
                    )
                ),
                Act(progress=ProgressEvent(stage="intent", label="\x00\t")),
                Act(progress=ProgressEvent(stage="skill", label="intention-foundation")),
                Act(
                    progress=ProgressEvent(
                        stage="skill",
                        label="private skill content at /private/skill.md",
                    )
                ),
                Act(progress=ProgressEvent(stage="skill")),
                Act(
                    tool="Skill",
                    tool_input={
                        "command": "private tool command",
                        "path": "docs/private-skill.md",
                        "content": "private skill content",
                        "search": "private search text",
                    },
                    call_id_suffix="#secondary",
                ),
            ],
            final_text="Finished",
        )
    )
    from stedra.api.app import Server

    server = Server(
        home,
        db,
        EngineRegistry({"fake": engine}),
        Config(defaults=DefaultsConfig(engine="fake")),
    )
    coordinator = GrillCoordinator(server)
    session = coordinator.create_session(
        repo, intention="Build an issue tracker", preset="minimum", by="Root"
    )
    coordinator.enqueue(session, "Start", key="progress-test", by="Root")

    asyncio.run(coordinator.run_next(repo, session))

    events = grill_store.events(db, session.id)
    progress = [event for event in events if event.kind is GrillEventKind.PROGRESS]
    assert [event.payload["stage"] for event in progress] == [
        "thinking",
        "intent",
        "intent",
        "skill",
        "skill",
        "skill",
    ]
    assert [event.payload["label"] for event in progress] == [
        "Thinking",
        "Investigating docs",
        "Review" + "x" * 114,
        "Using intention-foundation",
        "Using skill",
        "Using skill",
    ]
    assert all(
        {"turn_id", "stage", "label"} <= set(event.payload)
        and set(event.payload) <= {"turn_id", "stage", "label"}
        and isinstance(event.payload["turn_id"], str)
        for event in progress
    )
    assert len(progress[2].payload["label"]) == 120
    assert all(
        not any(
            private_value in str(event.payload)
            for private_value in (
                "raw private reasoning",
                "private skill content",
                "/private/skill.md",
                "private tool command",
                "private search text",
                '"content"',
            )
        )
        for event in progress
    )

    skill_starts = [
        event
        for event in events
        if event.kind is GrillEventKind.ACTIVITY and event.payload.get("label") == "Using skill"
    ]
    assert len(skill_starts) == 1
    assert "path" not in skill_starts[0].payload
    skill_completions = [
        event
        for event in events
        if event.kind is GrillEventKind.ACTIVITY
        and event.payload.get("activity_seq") == skill_starts[0].seq
    ]
    assert skill_starts[0].payload["state"] == "running"
    assert [event.payload["state"] for event in skill_completions] == ["done"]
    assert all(
        not any(
            private_value in str(event.payload)
            for private_value in (
                "private skill content",
                "docs/private-skill.md",
                "private tool command",
                "private search text",
            )
        )
        for event in [*skill_starts, *skill_completions]
    )


def test_new_grill_session_carries_only_intention_documents_from_latest_archived_session(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = registry.add_repo(db, home, str(git_repo))
    from stedra.api.app import Server

    server = Server(
        home,
        db,
        EngineRegistry({"fake": FakeEngine()}),
        Config(defaults=DefaultsConfig(engine="fake")),
    )
    coordinator = GrillCoordinator(server)
    earlier = coordinator.create_session(
        repo, intention="Start foundation", preset="minimum", by="Root"
    )
    earlier_doc = Path(earlier.worktree_path) / ".fidelity/goal/earlier.md"
    earlier_doc.parent.mkdir(parents=True)
    earlier_doc.write_text("# Earlier session\n")

    latest = coordinator.create_session(
        repo, intention="Continue foundation", preset="minimum", by="Root"
    )
    latest_worktree = Path(latest.worktree_path)
    tracked_doc = latest_worktree / ".intention/goal/tracked.md"
    tracked_doc.parent.mkdir(parents=True, exist_ok=True)
    tracked_doc.write_text("# Tracked document\n")
    git.git(latest_worktree, "add", ".intention/goal/tracked.md")
    git.git(latest_worktree, "commit", "-m", "add tracked Fidelity document")
    untracked_doc = latest_worktree / ".intention/product/untracked.md"
    untracked_doc.parent.mkdir(parents=True)
    untracked_doc.write_text("# Untracked document\n")
    unrelated = latest_worktree / "project-notes.txt"
    unrelated.write_text("Do not carry this file forward.\n")

    latest.status = GrillSessionStatus.ARCHIVED
    latest.archived_at = utcnow()
    store.update(db, latest)
    default_sha = git.rev_parse(git_repo, repo.default_branch or "main")

    current = coordinator.create_session(
        repo, intention="Refine foundation", preset="minimum", by="Root"
    )
    current_worktree = Path(current.worktree_path)

    assert (current_worktree / ".intention/goal/tracked.md").read_text() == ("# Tracked document\n")
    assert (current_worktree / ".intention/product/untracked.md").read_text() == (
        "# Untracked document\n"
    )
    assert (current_worktree / ".intention/goal/earlier.md").read_text() == ("# Earlier session\n")
    assert not (current_worktree / "project-notes.txt").exists()
    assert tracked_doc.read_text() == "# Tracked document\n"
    assert untracked_doc.read_text() == "# Untracked document\n"
    assert not (Path(earlier.worktree_path) / ".fidelity").exists()
    assert (Path(earlier.worktree_path) / ".intention/goal/earlier.md").exists()
    assert git.rev_parse(git_repo, current.branch) == default_sha


def test_new_grill_session_migrates_default_branch_documents_without_mutating_it(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = registry.add_repo(db, home, str(git_repo))
    legacy_file = git_repo / ".fidelity/goal/problem.md"
    legacy_file.parent.mkdir(parents=True)
    legacy_file.write_text("# Existing default-branch document\n")
    git.git(git_repo, "add", ".fidelity/goal/problem.md")
    git.git(git_repo, "commit", "-m", "add legacy Foundation document")
    from stedra.api.app import Server

    server = Server(
        home,
        db,
        EngineRegistry({"fake": FakeEngine()}),
        Config(defaults=DefaultsConfig(engine="fake")),
    )

    session = GrillCoordinator(server).create_session(
        repo, intention="Start foundation", preset="minimum", by="Root"
    )

    assert git.rev_parse(git_repo, session.branch) == git.rev_parse(
        git_repo, repo.default_branch or "main"
    )
    worktree = Path(session.worktree_path)
    assert not (worktree / ".fidelity").exists()
    assert (worktree / ".intention/goal/problem.md").read_text() == (
        "# Existing default-branch document\n"
    )
    assert legacy_file.read_text() == "# Existing default-branch document\n"


def test_new_grill_session_fails_cleanly_when_latest_worktree_is_missing(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = registry.add_repo(db, home, str(git_repo))
    from stedra.api.app import Server

    server = Server(
        home,
        db,
        EngineRegistry({"fake": FakeEngine()}),
        Config(defaults=DefaultsConfig(engine="fake")),
    )
    coordinator = GrillCoordinator(server)
    previous = coordinator.create_session(
        repo, intention="Start foundation", preset="minimum", by="Root"
    )
    previous.worktree_path = str(home.worktrees / repo.name / "grill" / "missing")
    store.update(db, previous)
    branches_before = set(git.local_branches(git_repo))
    worktrees_before = {item.path for item in git.worktree_list(git_repo)}

    with pytest.raises(ValueError, match="previous Grill worktree"):
        coordinator.create_session(
            repo, intention="Continue foundation", preset="minimum", by="Root"
        )

    assert set(git.local_branches(git_repo)) == branches_before
    assert {item.path for item in git.worktree_list(git_repo)} == worktrees_before


def test_stopped_turn_resumes_the_same_sdk_session(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = registry.add_repo(db, home, str(git_repo))
    engine = FakeEngine(default=Script(actions=[Act(sleep=30)]))
    from stedra.api.app import Server

    server = Server(
        home,
        db,
        EngineRegistry({"fake": engine}),
        Config(defaults=DefaultsConfig(engine="fake")),
    )
    coordinator = GrillCoordinator(server)
    session = coordinator.create_session(
        repo, intention="Build an issue tracker", preset="minimum", by="Root"
    )
    first = coordinator.enqueue(session, "Start", key="one", by="Root")

    async def stop_then_continue() -> None:
        task = asyncio.create_task(coordinator.run_next(repo, session))
        while session.id not in coordinator.running:
            await asyncio.sleep(0.01)
        await coordinator.stop(session.id)
        assert await task is None

    asyncio.run(stop_then_continue())

    stopped = store.get(db, GrillTurn, first.id)
    assert stopped is not None
    assert stopped.status is GrillTurnStatus.STOPPED
    engine.default = Script(final_text="Continued")
    second = coordinator.enqueue(session, "Continue", key="two", by="Root")
    assert asyncio.run(coordinator.run_next(repo, session)) is True
    completed = store.get(db, GrillTurn, second.id)
    assert completed is not None
    assert completed.status is GrillTurnStatus.COMPLETED
    assert engine.calls[1][2].resume_session == "fake-session"
    assert engine.calls[1][2].model is None


def test_changed_configuration_fails_instead_of_switching_engines(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = registry.add_repo(db, home, str(git_repo))
    engine = FakeEngine(models=frozenset({"different-model"}))
    from stedra.api.app import Server

    server = Server(
        home,
        db,
        EngineRegistry({"fake": engine}),
        Config(defaults=DefaultsConfig(engine="fake")),
    )
    coordinator = GrillCoordinator(server)
    session = coordinator.create_session(
        repo, intention="Build an issue tracker", preset="minimum", by="Root"
    )
    turn = coordinator.enqueue(session, "Start", key="one", by="Root")
    server.config.defaults.model = "different-model"

    assert asyncio.run(coordinator.run_next(repo, session)) is True

    failed = store.get(db, GrillTurn, turn.id)
    assert failed is not None
    assert failed.status is GrillTurnStatus.FAILED
    assert "configured engine or model changed" in (failed.result or {}).get("error", "")
    assert engine.calls == []


def test_discovery_refresh_keeps_grill_session_on_its_pinned_engine(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = registry.add_repo(db, home, str(git_repo))
    copilot = FakeEngine(name="copilot", models=frozenset({"gpt-test"}))
    claude = FakeEngine(name="claude", models=frozenset({"other-model"}))
    from stedra.api.app import Server

    engines = EngineRegistry({"copilot": copilot})
    server = Server(
        home,
        db,
        engines,
        Config(defaults=DefaultsConfig(engine="auto", model="gpt-test")),
    )
    coordinator = GrillCoordinator(server)
    session = coordinator.create_session(
        repo, intention="Build an issue tracker", preset="minimum", by="Root"
    )
    turn = coordinator.enqueue(session, "Start", key="one", by="Root")

    engines.register(claude)
    engines.refresh()

    assert engines.resolve_engine("auto") == "claude"
    assert engines.resolve_model("claude", "gpt-test")[0] is None
    assert asyncio.run(coordinator.run_next(repo, session)) is True

    completed = store.get(db, GrillTurn, turn.id)
    assert completed is not None
    assert completed.status is GrillTurnStatus.COMPLETED
    assert session.engine == "copilot"
    assert session.model == "gpt-test"
    assert len(copilot.calls) == 1
    assert copilot.calls[0][2].model == "gpt-test"
    assert claude.calls == []


def test_discovery_refresh_does_not_switch_when_pinned_engine_is_unready(
    db: Database, home: Home, git_repo: Path
) -> None:
    class ToggleEngine(FakeEngine):
        ready = True

        def check(self) -> list[str]:
            return [] if self.ready else ["not configured"]

    repo = registry.add_repo(db, home, str(git_repo))
    copilot = ToggleEngine(name="copilot")
    claude = FakeEngine(name="claude")
    from stedra.api.app import Server

    engines = EngineRegistry({"copilot": copilot})
    server = Server(
        home,
        db,
        engines,
        Config(defaults=DefaultsConfig(engine="auto")),
    )
    coordinator = GrillCoordinator(server)
    session = coordinator.create_session(
        repo, intention="Build an issue tracker", preset="minimum", by="Root"
    )
    turn = coordinator.enqueue(session, "Start", key="one", by="Root")

    copilot.ready = False
    engines.register(claude)
    engines.refresh()

    assert engines.resolve_engine("auto") == "claude"
    assert asyncio.run(coordinator.run_next(repo, session)) is True

    failed = store.get(db, GrillTurn, turn.id)
    assert failed is not None
    assert failed.status is GrillTurnStatus.FAILED
    assert "copilot is not ready" in (failed.result or {}).get("error", "")
    assert copilot.calls == []
    assert claude.calls == []


def test_copilot_session_usage_is_counted_as_turn_deltas(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = registry.add_repo(db, home, str(git_repo))

    def scripts(_task: EngineTask, _cwd: Path, options: EngineOptions) -> Script:
        resumed = options.resume_session is not None
        usage = Usage(
            input_tokens=150 if resumed else 100,
            output_tokens=30 if resumed else 20,
            cost_usd=0.15 if resumed else 0.1,
            turns=2 if resumed else 1,
        )
        return Script(
            actions=[Act(usage=usage)],
            session_id="copilot-grill-session",
        )

    engine = FakeEngine(scripts, name="copilot")
    from stedra.api.app import Server

    server = Server(
        home,
        db,
        EngineRegistry({"copilot": engine}),
        Config(defaults=DefaultsConfig(engine="copilot")),
    )
    coordinator = GrillCoordinator(server)
    session = coordinator.create_session(
        repo, intention="Build an issue tracker", preset="minimum", by="Root"
    )
    first = coordinator.enqueue(session, "Start", key="one", by="Root")
    assert asyncio.run(coordinator.run_next(repo, session)) is True
    second = coordinator.enqueue(session, "Continue", key="two", by="Root")
    assert asyncio.run(coordinator.run_next(repo, session)) is True

    first_result = store.get(db, GrillTurn, first.id)
    second_result = store.get(db, GrillTurn, second.id)
    assert first_result is not None and second_result is not None
    assert first_result.result["usage"]["cost_usd"] == 0.1
    assert second_result.result["usage"]["cost_usd"] == pytest.approx(0.05)


def test_non_resumable_engine_cannot_start_a_grill_session(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = registry.add_repo(db, home, str(git_repo))
    engine = FakeEngine(resumes_sessions=False)
    from stedra.api.app import Server

    server = Server(
        home,
        db,
        EngineRegistry({"fake": engine}),
        Config(defaults=DefaultsConfig(engine="fake")),
    )

    with pytest.raises(ValueError, match="does not support resumable"):
        GrillCoordinator(server).create_session(
            repo, intention="Build an issue tracker", preset="minimum", by="Root"
        )
