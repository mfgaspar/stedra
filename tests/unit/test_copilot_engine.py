"""The GitHub Copilot engine: ``copilot --output-format=json`` with the prompt on stdin."""

from __future__ import annotations

import json
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from copilot._generated.rpc import (
    PermissionDecisionApproveReadOnlyForSession,
    PermissionDecisionUserNotAvailable,
)
from copilot.session_events import (
    AssistantIntentData,
    AssistantMessageData,
    AssistantTurnEndData,
    PermissionRequestRead,
    PermissionRequestWrite,
    SessionErrorData,
    SessionIdleData,
    SessionMode,
    SkillInvokedData,
)

from stedra.engines.base import (
    EngineOptions,
    EngineTask,
    MessageEvent,
    NoticeEvent,
    ProgressEvent,
    TaskEvent,
    TextDeltaEvent,
    ToolCallEvent,
    ToolResultEvent,
    UsageEvent,
)
from stedra.engines.copilot import install as installer
from stedra.engines.copilot import sdk as copilot_sdk
from stedra.engines.copilot.adapter import CopilotEngine, build_options, prompt_for, tool_rule
from stedra.engines.copilot.cli import CopilotOptions, CopilotRun, build_command
from stedra.engines.copilot.mapping import CopilotMapper, credits_for
from stedra.engines.registry import EngineError, default_registry
from stedra.tracking import transcripts

DENIED = "Permission denied because no interactive user response was available."

# The shape the Copilot CLI prints (trimmed), including lines stedra ignores.
STREAM: list[dict[str, Any]] = [
    {"type": "session.start", "data": {"sessionId": "s-1", "copilotVersion": "1.0.114"}},
    {"type": "session.model_change", "data": {"newModel": "claude-sonnet-5.5"}},
    {"type": "session.skills_loaded", "ephemeral": True, "data": {"skills": []}},
    {"type": "user.message", "data": {"content": "Do it."}},
    {
        "type": "assistant.message",
        "data": {
            "model": "claude-sonnet-5.5",
            "content": "Writing it.",
            "reasoningText": "A file, then a check.",
            "toolRequests": [
                {"toolCallId": "t1", "name": "create", "arguments": {"path": "a.txt"}},
                {"toolCallId": "t2", "name": "bash", "arguments": {"command": "rm a.txt"}},
            ],
        },
    },
    {
        "type": "tool.execution_start",
        "data": {"toolCallId": "t1", "toolName": "create", "arguments": {"path": "a.txt"}},
    },
    {
        "type": "tool.execution_start",
        "data": {"toolCallId": "t2", "toolName": "bash", "arguments": {"command": "rm a.txt"}},
    },
    {
        "type": "tool.execution_complete",
        "data": {"toolCallId": "t1", "success": True, "result": {"content": "Created a.txt"}},
    },
    {
        "type": "tool.execution_complete",
        "data": {
            "toolCallId": "t2",
            "success": False,
            "error": {"message": DENIED, "code": "denied"},
        },
    },
    {"type": "assistant.turn_end", "data": {"turnId": "0"}},
    {"type": "assistant.message", "data": {"content": "Done.", "toolRequests": []}},
    {"type": "assistant.turn_end", "data": {"turnId": "1"}},
    {
        "type": "session.usage_checkpoint",
        "data": {
            "totalNanoAiu": 8_519_140_000,
            "accountingSnapshot": {
                "tokenDetails": {
                    "input": {"tokenCount": 10},
                    "cache_read": {"tokenCount": 59614},
                    "cache_write": {"tokenCount": 30380},
                    "output": {"tokenCount": 326},
                }
            },
        },
    },
    {"type": "assistant.idle", "ephemeral": True, "data": {}},
    {"type": "result", "sessionId": "s-1", "exitCode": 0, "usage": {"sessionDurationMs": 8505}},
]

FAILED: list[dict[str, Any]] = [
    {"type": "session.start", "data": {"sessionId": "s-2"}},
    {"type": "session.error", "data": {"errorType": "query", "message": "Model is gone."}},
    {"type": "result", "sessionId": "s-2", "exitCode": 1, "usage": {"sessionDurationMs": 12}},
]


# ---------------------------------------------------------------- mapping


def test_maps_messages_tools_and_usage() -> None:
    mapper = CopilotMapper()
    events = [event for line in STREAM for event in mapper.map_json(line)]
    assert [type(e) for e in events] == [
        NoticeEvent,
        ProgressEvent,
        MessageEvent,
        ToolCallEvent,
        ToolCallEvent,
        ToolResultEvent,
        ToolResultEvent,
        UsageEvent,
        MessageEvent,
        UsageEvent,
        UsageEvent,
        UsageEvent,
    ]
    assert events[0] == NoticeEvent("model", "Model: claude-sonnet-5.5")
    assert events[3] == ToolCallEvent("t1", "create", {"path": "a.txt"})
    created, refused = events[5], events[6]
    assert isinstance(created, ToolResultEvent) and isinstance(refused, ToolResultEvent)
    assert created.output == "Created a.txt" and not created.is_error
    assert refused.output == DENIED and refused.is_error
    result = mapper.result
    assert result is not None and result.status == "completed" and result.error is None
    assert result.final_text == "Done." and result.session_id == "s-1"
    assert result.model == "claude-sonnet-5.5" and result.duration_ms == 8505
    usage = result.usage
    assert (usage.input_tokens, usage.output_tokens) == (10, 326)
    assert (usage.cache_read_tokens, usage.cache_write_tokens) == (59614, 30380)
    assert usage.turns == 2
    assert usage.cost_usd == pytest.approx(0.0851914)  # 8.52 AI credits at a cent each


def test_turns_count_before_any_usage_is_reported() -> None:
    mapper = CopilotMapper()
    events = [event for line in STREAM[:10] for event in mapper.map_json(line)]
    last = events[-1]
    assert isinstance(last, UsageEvent) and last.usage.turns == 1 and last.usage.cost_usd == 0


def test_a_failed_session_reports_what_copilot_said() -> None:
    mapper = CopilotMapper()
    for line in FAILED:
        mapper.map_json(line)
    assert mapper.result is not None
    assert mapper.result.status == "failed" and mapper.result.error == "Model is gone."


def test_a_budget_in_dollars_becomes_ai_credits() -> None:
    assert credits_for(5) == 500
    assert credits_for(0.555) == 56  # rounded up
    assert credits_for(0.05) == 30  # Copilot accepts no smaller cap


# ---------------------------------------------------------------- options


def test_tool_rules_are_translated_from_claude_codes_form() -> None:
    assert tool_rule("Bash(npm test)") == "shell(npm test)"
    assert tool_rule("Bash(git hash-object:*)") == "shell(git hash-object:*)"
    assert tool_rule("Bash") == "shell"
    assert tool_rule("Edit") == "write" and tool_rule("Read(.env)") == "read(.env)"
    assert tool_rule("shell(npm:*)") == "shell(npm:*)"  # already Copilot's
    assert tool_rule("WebFetch(domain:example.com)") == "WebFetch(domain:example.com)"


def test_command_line(tmp_path: Path) -> None:
    options = build_options(
        tmp_path,
        EngineOptions(
            model="gpt-5.5",
            reasoning_effort="high",
            max_cost_usd=2.5,
            engine_options={
                "cli_path": "/opt/copilot",
                "allowed_tools": ["Bash(npm test)", " ", "write"],
                "disallowed_tools": ["Bash(git push)"],
                "allowed_urls": ["example.com"],
                "add_dirs": ["/data"],
            },
        ),
    )
    assert build_command(options) == [
        "/opt/copilot",
        "--output-format=json",
        "--stream=off",
        "--no-color",
        "--no-ask-user",
        "--no-auto-update",
        "--trust-folder",  # a fresh session; a resumed one leaves it out
        "--allow-all-tools",
        "--model=gpt-5.5",
        "--reasoning-effort=high",
        "--max-ai-credits=250",
        "--allow-tool=shell(sted:*)",
        "--allow-tool=shell(npm test)",
        "--allow-tool=write",
        "--deny-tool=shell(git push)",
        "--allow-url=example.com",
        "--add-dir=/data",
    ]


def test_permission_modes(tmp_path: Path) -> None:
    def flags(mode: str) -> list[str]:
        extra = {"permission_mode": mode, "cli_path": "/opt/copilot"}
        return build_command(build_options(tmp_path, EngineOptions(engine_options=extra)))

    assert "--allow-all-tools" in flags("allow-all") and "--allow-all-paths" in flags("allow-all")
    assert "--allow-all-paths" not in flags("allow-tools")
    rules = flags("rules")
    assert "--allow-all-tools" not in rules and "--assisted-approval" not in rules
    with pytest.raises(EngineError, match="permission_mode"):
        flags("auto")


def test_the_servers_default_budget_leaves_the_sdk_usable(tmp_path: Path) -> None:
    options = EngineOptions(
        env={"STEDRA_WORKFLOW_DIR": "/data/workflows/x"},
        max_cost_usd=50,
        default_budget=True,
        engine_options={"cli_path": "/opt/copilot"},
    )
    # the folder of the workflow's definition can be shared by every project
    assert not [a for a in build_command(build_options(tmp_path, options)) if "add-dir" in a]
    # the server's default budget doesn't make an SDK step fail: the SDK takes no credit limit
    sdk = replace(options, engine_options={"transport": "sdk"})
    CopilotEngine().start(EngineTask.prompt("hello"), tmp_path, sdk)
    with pytest.raises(EngineError, match="credit rules"):
        CopilotEngine().start(
            EngineTask.prompt("hello"), tmp_path, replace(sdk, default_budget=False)
        )


def test_sdk_file_tools_stay_in_the_worktree(tmp_path: Path) -> None:
    from stedra.engines.copilot.sdk import draft_permission_handler

    # not under the temporary directory, which sessions may use
    cwd = Path("/srv/stedra/worktree")
    handler = draft_permission_handler(CopilotOptions(cwd=cwd))

    def read(path: str, resolved: str | None = None) -> bool:
        request = PermissionRequestRead(intention="read", path=path, resolved_path=resolved)
        return not isinstance(handler(request, {}), PermissionDecisionUserNotAvailable)

    assert read("src/app.py") and read(str(cwd / "a.txt")) and read(str(tmp_path / "scratch"))
    assert not read("../other/secret.txt") and not read("/srv/stedra/config.yml")
    assert not read("link.md", "/srv/stedra/config.yml")
    anywhere = draft_permission_handler(CopilotOptions(cwd=cwd, permission_mode="allow-all"))
    outside = PermissionRequestRead(intention="read", path="/srv/stedra/config.yml")
    assert not isinstance(anywhere(outside, {}), PermissionDecisionUserNotAvailable)


def test_rejects_what_copilot_cannot_take(tmp_path: Path) -> None:
    with pytest.raises(EngineError, match="transport"):
        CopilotEngine().start(
            EngineTask.prompt("hello"),
            tmp_path,
            EngineOptions(engine_options={"transport": "unknown"}),
        )
    with pytest.raises(EngineError, match="reasoning_effort"):
        build_options(tmp_path, EngineOptions(reasoning_effort="extreme"))
    with pytest.raises(EngineError, match="allowed_tools must be a list"):
        build_options(tmp_path, EngineOptions(engine_options={"allowed_tools": [1]}))


def test_sdk_transport_does_not_change_default_cli(tmp_path: Path) -> None:
    engine = CopilotEngine()
    sdk = engine.start(
        EngineTask.prompt("hello"),
        tmp_path,
        EngineOptions(engine_options={"transport": "sdk"}, resume_session="session-1"),
    )
    assert type(sdk).__name__ == "CopilotSdkRun"
    assert sdk.options.resume_session == "session-1"
    assert isinstance(
        engine.start(
            EngineTask.prompt("hello"),
            tmp_path,
            EngineOptions(engine_options={"cli_path": "/opt/copilot"}),
        ),
        CopilotRun,
    )
    with pytest.raises(EngineError, match="does not support CLI tool rules"):
        engine.start(
            EngineTask.prompt("hello"),
            tmp_path,
            EngineOptions(
                engine_options={"transport": "sdk", "disallowed_tools": ["shell(git:*)"]}
            ),
        )


@pytest.mark.asyncio
async def test_sdk_streams_and_resumes_without_a_cli_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, object]] = []

    class FakeSession:
        session_id = "session-1"

        def on(self, callback: Any) -> Any:
            self.callback = callback
            return lambda: None

        async def send(self, prompt: str, *, max_tool_turns: int | None = None) -> str:
            calls.append(("send", prompt))
            for kind, data in [
                ("assistant.message", AssistantMessageData(content="Hello.", message_id="m1")),
                ("assistant.turn_end", AssistantTurnEndData(turn_id="t1")),
                ("session.idle", SessionIdleData(mode=SessionMode.INTERACTIVE)),
            ]:
                self.callback(
                    SimpleNamespace(
                        type=kind, agent_id=None, data=data, timestamp=datetime.now(UTC)
                    )
                )
            return "request-1"

        async def disconnect(self) -> None:
            calls.append(("disconnect", self.session_id))

    class FakeClient:
        def __init__(self, **_: Any) -> None:
            pass

        async def __aenter__(self) -> FakeClient:
            return self

        async def __aexit__(self, *_: Any) -> None:
            pass

        async def resume_session(self, session_id: str, **_: Any) -> FakeSession:
            calls.append(("resume", session_id))
            return FakeSession()

    monkeypatch.setattr(copilot_sdk, "CopilotClient", FakeClient)
    run = CopilotEngine().start(
        EngineTask.prompt("hello"),
        tmp_path,
        EngineOptions(engine_options={"transport": "sdk"}, resume_session="session-1"),
    )
    events = [event async for event in run.events()]
    assert events[0] == MessageEvent("Hello.")
    assert run.result.status == "completed" and run.result.session_id == "session-1"
    assert run.result.final_text == "Hello." and run.result.usage.turns == 1
    assert calls == [("resume", "session-1"), ("send", "hello"), ("disconnect", "session-1")]


def test_sdk_draft_permission_handler_allows_only_attachment_reads(tmp_path: Path) -> None:
    from stedra.engines.copilot.sdk import draft_permission_handler

    attachments = tmp_path / "attachments"
    attachments.mkdir()
    (attachments / "notes.md").write_text("notes")
    (tmp_path / "secret.txt").write_text("secret")
    handler = draft_permission_handler(CopilotOptions(cwd=tmp_path, draft_read_only=True))

    allowed = handler(
        PermissionRequestRead(intention="read notes", path="attachments/notes.md"), None
    )
    outside = handler(PermissionRequestRead(intention="read secret", path="../secret.txt"), None)
    resolved_outside = handler(
        PermissionRequestRead(
            intention="read secret",
            path="attachments/notes.md",
            resolved_path="../secret.txt",
        ),
        None,
    )
    write = handler(
        PermissionRequestWrite(
            can_offer_session_approval=False,
            diff="",
            file_name="attachments/notes.md",
            intention="edit notes",
        ),
        None,
    )

    assert isinstance(allowed, PermissionDecisionApproveReadOnlyForSession)
    assert allowed.directories == [str(attachments.resolve())]
    assert isinstance(outside, PermissionDecisionUserNotAvailable)
    assert isinstance(resolved_outside, PermissionDecisionUserNotAvailable)
    assert isinstance(write, PermissionDecisionUserNotAvailable)

    empty_cwd = tmp_path / "empty"
    empty_cwd.mkdir()
    without_uploads = draft_permission_handler(CopilotOptions(cwd=empty_cwd, draft_read_only=True))
    assert isinstance(
        without_uploads(
            PermissionRequestRead(intention="read notes", path="attachments/notes.md"), None
        ),
        PermissionDecisionUserNotAvailable,
    )


def test_sdk_error_event_is_not_a_success(tmp_path: Path) -> None:
    run = CopilotEngine().start(
        EngineTask.prompt("hello"), tmp_path, EngineOptions(engine_options={"transport": "sdk"})
    )
    assert run._map(SessionErrorData(error_type="query", message="Model unavailable")) == []
    assert run.mapper.errors == ["Model unavailable"]


def test_missing_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(installer, "cli_path", lambda: None)
    with pytest.raises(EngineError, match="not installed"):
        build_command(build_options(tmp_path, EngineOptions()))
    assert installer.check() == ["GitHub Copilot CLI is not installed (no `copilot` on PATH)"]


def test_default_registry_has_copilot() -> None:
    assert isinstance(default_registry().get("copilot"), CopilotEngine)


# ---------------------------------------------------------------- prompts


def _skill(root: Path, name: str, body: str) -> None:
    folder = root / ".claude" / "skills" / name
    folder.mkdir(parents=True)
    front = f"---\nname: {name}\ndescription: A test skill.\n---\n\n"
    (folder / "SKILL.md").write_text(front + body)


def test_a_skill_is_sent_with_its_arguments_filled_in(tmp_path: Path) -> None:
    _skill(tmp_path, "stedra-plan", "# Plan\n\nThe request:\n\n$ARGUMENTS\n")
    prompt = prompt_for(EngineTask.skill("stedra-plan", "use -- flags"), tmp_path)
    assert prompt.startswith("Carry out the `stedra-plan` skill")
    assert prompt.endswith("# Plan\n\nThe request:\n\nuse -- flags")
    assert "description: A test skill" not in prompt  # the front matter stays out


def test_arguments_follow_a_skill_that_names_no_place_for_them(tmp_path: Path) -> None:
    _skill(tmp_path, "tidy", "Tidy the folder.\n")
    assert prompt_for(EngineTask.skill("tidy", "src"), tmp_path).endswith(
        "Tidy the folder.\n\nARGUMENTS: src"
    )
    assert prompt_for(EngineTask.skill("tidy"), tmp_path).endswith("Tidy the folder.")


def test_an_unknown_skill_is_asked_for_by_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    prompt = prompt_for(EngineTask.skill("their-skill", "now"), tmp_path)
    assert prompt.startswith("/their-skill now\n") and "read `now`" in prompt
    assert prompt_for(EngineTask.prompt("Just this."), tmp_path) == "Just this."


# ------------------------------------------------------------ the process


FAKE = """\
import json, os, sys, time
record = {"argv": sys.argv[1:], "stdin": sys.stdin.read(), "cwd": os.getcwd(),
          "env": {k: os.environ.get(k) for k in ("STEDRA_RUN_ID",)}}
with open(os.environ["FAKE_RECORD"], "w") as f:
    json.dump(record, f)
mode = os.environ.get("FAKE_MODE", "ok")
lines = json.load(open(os.environ["FAKE_LINES"]))
if mode == "crash":
    print("not json", flush=True)
    print("Error: not signed in", file=sys.stderr, flush=True)
    sys.exit(2)
for i, line in enumerate(lines):
    print(json.dumps(line), flush=True)
    if mode == "hang" and i == 4:
        time.sleep(3600)
"""


@pytest.fixture
def fake_cli(tmp_path: Path) -> dict[str, Any]:
    script = tmp_path / "copilot"
    script.write_text(f"#!{sys.executable}\n{FAKE}")
    script.chmod(0o755)
    lines = tmp_path / "lines.json"
    lines.write_text(json.dumps(STREAM))
    record = tmp_path / "record.json"
    work = tmp_path / "work"
    work.mkdir()
    env = {"FAKE_LINES": str(lines), "FAKE_RECORD": str(record), "STEDRA_RUN_ID": "r1"}
    return {"script": str(script), "record": record, "work": work, "env": env, "lines": lines}


def _start(fake: dict[str, Any], mode: str = "ok", transcript: Path | None = None) -> CopilotRun:
    run = CopilotEngine().start(
        EngineTask.prompt("Do it."),
        fake["work"],
        EngineOptions(
            env={**fake["env"], "FAKE_MODE": mode},
            engine_options={"cli_path": fake["script"]},
            transcript=transcript,
        ),
    )
    assert isinstance(run, CopilotRun)
    return run


async def test_runs_the_command(fake_cli: dict[str, Any]) -> None:
    run = _start(fake_cli)
    kinds = [e.kind async for e in run.events()]
    assert kinds.count("tool_call") == 2 and kinds[-1] == "usage_update"
    assert run.result.status == "completed" and run.result.usage.turns == 2
    record = json.loads(fake_cli["record"].read_text())
    assert record["stdin"] == "Do it."  # the prompt never touches argv
    assert record["argv"][0] == "--output-format=json" and "Do it." not in record["argv"]
    assert Path(record["cwd"]).resolve() == fake_cli["work"].resolve()
    assert record["env"] == {"STEDRA_RUN_ID": "r1"}


async def test_a_failed_session_fails_the_run(fake_cli: dict[str, Any]) -> None:
    fake_cli["lines"].write_text(json.dumps(FAILED))
    run = _start(fake_cli)
    _ = [e async for e in run.events()]
    assert run.result.status == "failed" and run.result.error == "Model is gone."


async def test_exit_without_result_fails_with_stderr(fake_cli: dict[str, Any]) -> None:
    run = _start(fake_cli, "crash")
    assert [e async for e in run.events()] == []
    assert run.result.status == "failed"
    assert run.result.error is not None
    assert "exited with code 2" in run.result.error and "not signed in" in run.result.error


async def test_missing_executable(fake_cli: dict[str, Any]) -> None:
    run = CopilotEngine().start(
        EngineTask.prompt("hi"),
        fake_cli["work"],
        EngineOptions(engine_options={"cli_path": str(fake_cli["work"] / "nope")}),
    )
    assert [e async for e in run.events()] == []
    assert run.result.status == "failed" and "cannot start" in (run.result.error or "")


async def test_stop_kills_the_process(fake_cli: dict[str, Any]) -> None:
    run = _start(fake_cli, "hang")
    events = run.events()
    first = await events.__anext__()
    if isinstance(first, NoticeEvent):
        first = await events.__anext__()
    assert isinstance(first, ProgressEvent) and first.stage == "thinking"
    started = time.monotonic()
    await run.stop()
    assert time.monotonic() - started < 5
    assert run.result.status == "stopped" and run.result.session_id == "s-1"
    await events.aclose()


# ------------------------------------------------------------ the transcript


async def test_transcript_reads_back(fake_cli: dict[str, Any], tmp_path: Path) -> None:
    transcript = tmp_path / "steps" / "x.transcript.jsonl"
    run = _start(fake_cli, transcript=transcript)
    _ = [e async for e in run.events()]
    lines = [json.loads(line) for line in transcript.read_text().splitlines()]
    assert lines[0]["type"] == "stedra_task" and lines[0]["prompt"] == "Do it."
    assert lines[1:-1] == STREAM  # exactly as printed
    assert lines[-1]["type"] == "stedra_result" and lines[-1]["status"] == "completed"
    found = [e for e in transcripts.entries(transcript) if e["kind"] != "system"]
    assert [e["kind"] for e in found] == [
        "task",
        "session",
        "message",
        "thinking",
        "message",
        "tool_call",
        "tool_call",
        "tool_result",
        "tool_result",
        "message",
        "result",
    ]
    assert found[1]["copilot_version"] == "1.0.114" and found[2]["role"] == "user"
    assert found[5]["name"] == "create" and found[5]["input"] == {"path": "a.txt"}
    assert found[8]["is_error"] and found[8]["output"] == DENIED
    result = found[-1]
    assert not result["is_error"] and result["turns"] == 2
    assert result["cost_usd"] == pytest.approx(0.0851914)


async def test_transcript_keeps_the_error(fake_cli: dict[str, Any], tmp_path: Path) -> None:
    fake_cli["lines"].write_text(json.dumps(FAILED))
    transcript = tmp_path / "x.transcript.jsonl"
    _ = [e async for e in _start(fake_cli, transcript=transcript).events()]
    found = transcripts.entries(transcript)
    assert {"kind": "error", "text": "Model is gone."} in found
    assert found[-1]["is_error"] and found[-1]["errors"] == ["Model is gone."]


def test_apply_patch_is_reported_as_one_write_per_file() -> None:
    patch = (
        "*** Begin Patch\n*** Add File: a/new.md\n+x\n*** Update File: b/old.md\n@@\n-x\n+y\n"
        "*** End Patch"
    )
    events = CopilotMapper().map_json(
        {
            "type": "tool.execution_start",
            "data": {"toolCallId": "c1", "toolName": "apply_patch", "arguments": patch},
        }
    )
    assert [(e.name, e.input["path"]) for e in events] == [
        ("create", "a/new.md"),
        ("edit", "b/old.md"),
    ]


def test_reasoning_maps_to_progress_with_its_text() -> None:
    mapper = CopilotMapper()
    events = mapper.map_json(
        {"type": "assistant.reasoning", "data": {"reasoningId": "r", "content": "Check the brief."}}
    )
    assert events == [ProgressEvent(stage="thinking", detail="Check the brief.")]
    assert mapper.map_json({"type": "assistant.reasoning", "data": {"content": ""}}) == []
    both = mapper.map_json(
        {"type": "assistant.message", "data": {"content": "Hi", "reasoningText": "Plan."}}
    )
    assert both == [ProgressEvent(stage="thinking", detail="Plan."), MessageEvent("Hi")]


def test_maps_copilot_intent_and_skill_events_without_sensitive_payloads(
    tmp_path: Path,
) -> None:
    run = CopilotEngine().start(
        EngineTask.prompt("hello"),
        tmp_path,
        EngineOptions(engine_options={"transport": "sdk"}),
    )
    intent = run._map(AssistantIntentData(intent="Reviewing the requirements"))
    skill = run._map(
        SkillInvokedData(
            content="private skill instructions",
            name="requirements-review",
            path="/private/skills/requirements-review",
        )
    )

    assert intent == [ProgressEvent(stage="intent", label="Reviewing the requirements")]
    assert skill == [ProgressEvent(stage="skill", label="requirements-review")]
    assert "private skill instructions" not in repr(skill)
    assert "/private/skills/requirements-review" not in repr(skill)

    json_mapper = CopilotMapper()
    json_events = [
        event
        for line in (
            {"type": "assistant.intent", "data": {"intent": "Reviewing the requirements"}},
            {
                "type": "skill.invoked",
                "data": {
                    "name": "requirements-review",
                    "path": "/private/skills/requirements-review",
                    "content": "private skill instructions",
                },
            },
        )
        for event in json_mapper.map_json(line)
    ]
    assert json_events == intent + skill
    assert "private skill instructions" not in repr(json_events)
    assert "/private/skills/requirements-review" not in repr(json_events)


def test_copilot_installs_skills_in_github_skills(tmp_path: Path) -> None:
    written = CopilotEngine().install(tmp_path)
    rel = {str(p.relative_to(tmp_path)) for p in written}
    assert ".github/skills/intention-foundation-grill/SKILL.md" in rel
    assert not (tmp_path / ".claude").exists()


def test_copilot_passes_resume(tmp_path: Path) -> None:
    from stedra.engines.copilot.cli import CopilotOptions

    argv = build_command(CopilotOptions(cwd=tmp_path, cli_path="copilot", resume_session="s-9"))
    assert "--resume=s-9" in argv
    # Copilot refuses --trust-folder with --resume; the resumed session keeps its trust
    assert "--trust-folder" not in argv
    fresh = build_command(CopilotOptions(cwd=tmp_path, cli_path="copilot"))
    assert "--trust-folder" in fresh and not any(a.startswith("--resume") for a in fresh)
    assert CopilotEngine.resumes_sessions is True
    assert build_options(tmp_path, EngineOptions(resume_session="s-9")).resume_session == "s-9"


def test_maps_subagents_mcp_and_warnings() -> None:
    mapper = CopilotMapper()
    start = {"toolCallId": "c1", "agentDisplayName": "Explorer", "agentDescription": "look"}
    assert mapper.map_json({"type": "subagent.started", "data": start}) == [
        TaskEvent("c1", "Explorer", "running", "look")
    ]
    failed = mapper.map_json(
        {"type": "subagent.failed", "data": {**start, "error": "boom", "totalToolCalls": 2}}
    )
    assert failed == [TaskEvent("c1", "Explorer", "failed", "boom", 2, None)]
    [mcp] = mapper.map_json(
        {
            "type": "session.mcp_server_status_changed",
            "data": {"serverName": "git", "status": "failed", "error": "nope"},
        }
    )
    assert mcp == NoticeEvent("mcp", "MCP server git: failed", "nope", "error")
    [warning] = mapper.map_json({"type": "session.warning", "data": {"message": "slow  down"}})
    assert warning == NoticeEvent("warning", "slow down", None, "warning")


def test_maps_message_deltas() -> None:
    mapper = CopilotMapper()
    line = {"type": "assistant.message_delta", "data": {"messageId": "m", "deltaContent": "ab"}}
    assert mapper.map_json(line) == [TextDeltaEvent("m", "ab")]


def test_reasoning_deltas_show_one_live_thinking_status() -> None:
    mapper = CopilotMapper()
    delta = {"type": "assistant.reasoning_delta", "data": {}}
    assert mapper.map_json(delta) == [ProgressEvent(stage="thinking")]
    assert mapper.map_json(delta) == []  # not once per fragment
    mapper.map_json({"type": "assistant.reasoning", "data": {"content": "Thought."}})
    assert mapper.map_json(delta) == [ProgressEvent(stage="thinking")]  # the next block
