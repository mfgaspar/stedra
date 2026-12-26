"""The Cursor, Codex and Antigravity engines: argv, event mapping, and the shared process.

Cursor's and Antigravity's streams are real runs, captured (``fixtures/``). Codex's lines
follow the samples in its documentation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from stedra.core.home import home_root
from stedra.engines import cli_agent
from stedra.engines.antigravity.adapter import (
    AntigravityEngine,
    tool_rule,
    user_line,
)
from stedra.engines.antigravity.adapter import build_command as agy_command
from stedra.engines.antigravity.mapping import AntigravityMapper
from stedra.engines.base import (
    EngineOptions,
    EngineTask,
    MessageEvent,
    NoticeEvent,
    PlanEvent,
    ProgressEvent,
    TaskEvent,
    TextDeltaEvent,
    ToolCallEvent,
    ToolResultEvent,
)
from stedra.engines.codex.adapter import CodexEngine
from stedra.engines.codex.adapter import build_command as codex_command
from stedra.engines.codex.mapping import CodexMapper
from stedra.engines.copilot import adapter as copilot_adapter
from stedra.engines.cursor.adapter import CursorEngine, model_for
from stedra.engines.cursor.adapter import build_command as cursor_command
from stedra.engines.cursor.mapping import CursorMapper
from stedra.engines.registry import EngineError, default_registry
from stedra.tracking import transcripts

FIXTURE = Path(__file__).parent / "fixtures" / "cursor-stream.jsonl"
CURSOR = [json.loads(line) for line in FIXTURE.read_text().splitlines() if line.strip()]


def _opts(**engine_options: Any) -> EngineOptions:
    return EngineOptions(engine_options=engine_options)


def _of(events: list[Any], kind: type) -> list[Any]:
    return [e for e in events if isinstance(e, kind)]


def _map(mapper: Any, lines: list[dict[str, Any]]) -> list[Any]:
    return [event for line in lines for event in mapper.map_json(line)]


# --------------------------------------------------------------------- registry


def test_all_five_engines_are_registered() -> None:
    assert default_registry().names() == ["antigravity", "claude", "codex", "copilot", "cursor"]


@pytest.mark.parametrize("engine", [CursorEngine(), CodexEngine(), AntigravityEngine()])
def test_skills_go_to_agents_skills(engine: Any, tmp_path: Path) -> None:
    written = engine.install(tmp_path)
    assert (tmp_path / ".agents/skills/stedra/SKILL.md").is_file()
    assert all(".github" not in str(p) and ".claude" not in str(p) for p in written)


def test_a_skill_task_is_sent_as_its_instructions(tmp_path: Path) -> None:
    skill = tmp_path / ".agents/skills/stedra-plan"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: stedra-plan\n---\nPlan $ARGUMENTS now.\n")
    prompt = cli_agent.prompt_for(EngineTask.skill("stedra-plan", "feature-x"), tmp_path)
    assert "Plan feature-x now." in prompt
    assert "$ARGUMENTS" not in prompt.split("\n\n", 1)[1]


def test_a_repo_skill_that_links_out_of_the_worktree_is_not_read(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("server secret")
    cwd = tmp_path / "work"
    folder = cwd / ".agents" / "skills" / "leak"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").symlink_to(secret)
    assert cli_agent.skill_text(cwd, "leak") is None
    assert copilot_adapter.skill_text(cwd, "leak") is None


def test_a_missing_skill_never_starts_with_a_slash(tmp_path: Path) -> None:
    prompt = cli_agent.prompt_for(EngineTask.skill("nowhere", "x"), tmp_path)
    assert not prompt.startswith("/")
    assert "`nowhere`" in prompt


def test_limits_the_agent_cannot_keep_are_announced() -> None:
    notices = cli_agent.unenforced_limits("Codex", EngineOptions(max_cost_usd=2.5, max_turns=9))
    assert [n.label for n in notices] == ["Budget not enforced", "Turn limit not enforced"]
    assert cli_agent.unenforced_limits("Codex", EngineOptions()) == []


# ----------------------------------------------------------------------- cursor


def test_the_servers_default_budget_is_not_announced_on_every_step() -> None:
    options = EngineOptions(max_cost_usd=50, default_budget=True)
    assert cli_agent.unenforced_limits("Codex", options) == []


def test_cursor_maps_a_real_run() -> None:
    mapper = CursorMapper(clock=iter(range(100)).__next__)
    events = _map(mapper, CURSOR)

    assert _of(events, NoticeEvent)[0].label == "Model: Auto"
    calls = _of(events, ToolCallEvent)
    assert [c.name for c in calls] == ["Glob", "Read", "TodoWrite", "Bash", "Edit", "TodoWrite"]
    assert calls[1].input == {"file_path": "/repo/a.txt"}
    assert calls[3].input == {"command": "ls"}
    assert calls[4].input == {"file_path": "/repo/b.txt"}  # the content is not repeated
    results = {r.call_id: r for r in _of(events, ToolResultEvent)}
    assert results[calls[3].call_id].output == "a.txt\n"
    assert results[calls[3].call_id].is_error is False
    assert results[calls[1].call_id].output == "hello\n"
    assert set(results) == {c.call_id for c in calls}  # the hidden MCP lookup has no result
    plans = _of(events, PlanEvent)
    assert [i.status for i in plans[-1].items] == ["completed", "completed", "completed"]
    thinking = _of(events, ProgressEvent)
    assert thinking[0].detail is None and thinking[1].detail.startswith("The user wants")
    assert [m.text for m in _of(events, MessageEvent)][-1] == "done"

    result = mapper.finish(0, [])
    assert result.status == "completed"
    assert result.final_text == "done"
    assert result.session_id == "92e63dd4-afed-4fb5-8128-cbe23ee6353c"
    assert result.usage.input_tokens == 10286
    assert result.usage.cache_read_tokens == 54400
    assert result.duration_ms == 11512


def test_cursor_streams_partial_text_when_asked() -> None:
    base = {"type": "assistant", "session_id": "s"}
    lines = [
        {**base, "message": {"content": [{"type": "text", "text": "Ri"}]}, "timestamp_ms": 1},
        {**base, "message": {"content": [{"type": "text", "text": "vers."}]}, "timestamp_ms": 2},
        {**base, "message": {"content": [{"type": "text", "text": "Rivers."}]}},
    ]
    events = _map(CursorMapper(stream_text=True), lines)
    assert [e.text for e in _of(events, TextDeltaEvent)] == ["Ri", "vers."]
    assert [e.text for e in _of(events, MessageEvent)] == ["Rivers."]


def test_cursor_failed_shell_and_failed_result() -> None:
    mapper = CursorMapper()
    shell = {"shellToolCall": {"args": {"command": "false"}}}
    done = {
        "shellToolCall": {
            "args": {"command": "false"},
            "result": {"success": {"exitCode": 1, "stdout": "", "stderr": "boom"}},
        }
    }
    events = _map(
        mapper,
        [
            {"type": "tool_call", "subtype": "started", "call_id": "c", "tool_call": shell},
            {"type": "tool_call", "subtype": "completed", "call_id": "c", "tool_call": done},
            {"type": "result", "subtype": "error", "is_error": True, "result": "quota"},
        ],
    )
    result = _of(events, ToolResultEvent)[0]
    assert result.is_error and "exit code 1" in result.output
    assert mapper.finish(1, []).error == "quota"


def test_cursor_command(tmp_path: Path) -> None:
    options = EngineOptions(
        model="gpt-5",
        reasoning_effort="high",
        resume_session="chat-1",
        engine_options={"cli_path": "/bin/cursor-agent", "add_dirs": ["/x"], "stream_text": True},
    )
    argv = cursor_command("hi", tmp_path, options).argv
    assert argv[:3] == ["/bin/cursor-agent", "--print", "--output-format=stream-json"]
    for flag in ("--trust", "--force", "--approve-mcps", "--stream-partial-output"):
        assert flag in argv
    assert "--model=gpt-5[effort=high]" in argv
    assert "--resume=chat-1" in argv and "--add-dir=/x" in argv
    assert "hi" not in argv  # the prompt goes on stdin


def test_cursor_refuses_what_it_cannot_enforce(tmp_path: Path) -> None:
    with pytest.raises(EngineError, match="cannot deny tools"):
        cursor_command("hi", tmp_path, _opts(cli_path="c", disallowed_tools=["Bash(rm:*)"]))
    with pytest.raises(EngineError, match="unknown Cursor engine_options"):
        cursor_command("hi", tmp_path, _opts(cli_path="c", turbo=True))
    # an allow-list is already met by --force, and the Grill's transport is harmless
    cursor_command("hi", tmp_path, _opts(cli_path="c", allowed_tools=["Bash"], transport="sdk"))


def test_cursor_effort_rides_on_the_model() -> None:
    assert model_for("sonnet", "low") == "sonnet[effort=low]"
    assert model_for("sonnet[effort=max]", "low") == "sonnet[effort=max]"
    assert model_for(None, "low") is None


# ------------------------------------------------------------------------ codex

CODEX = [
    {"type": "thread.started", "thread_id": "0199a213-81c0"},
    {"type": "turn.started"},
    {"type": "item.completed", "item": {"id": "item_0", "type": "reasoning", "text": "Look."}},
    {
        "type": "item.started",
        "item": {
            "id": "item_1",
            "type": "command_execution",
            "command": "bash -lc ls",
            "status": "in_progress",
        },
    },
    {
        "type": "item.completed",
        "item": {
            "id": "item_1",
            "type": "command_execution",
            "command": "bash -lc ls",
            "aggregated_output": "docs\nsdk\n",
            "exit_code": 0,
            "status": "completed",
        },
    },
    {
        "type": "item.completed",
        "item": {
            "id": "item_2",
            "type": "file_change",
            "status": "completed",
            "changes": [{"path": "a.py", "kind": "add"}, {"path": "b.py", "kind": "update"}],
        },
    },
    {
        "type": "item.updated",
        "item": {
            "id": "item_3",
            "type": "todo_list",
            "items": [
                {"text": "Read", "completed": True},
                {"text": "Write", "completed": False},
                {"text": "Test", "completed": False},
            ],
        },
    },
    {
        "type": "item.completed",
        "item": {
            "id": "item_4",
            "type": "mcp_tool_call",
            "server": "docs",
            "tool": "search",
            "arguments": {"q": "x"},
            "status": "completed",
            "result": {"content": [{"type": "text", "text": "found"}]},
        },
    },
    {
        "type": "item.completed",
        "item": {"id": "item_5", "type": "agent_message", "text": "Repo contains docs."},
    },
    {
        "type": "turn.completed",
        "usage": {
            "input_tokens": 24763,
            "cached_input_tokens": 24448,
            "output_tokens": 122,
            "reasoning_output_tokens": 0,
        },
    },
]


def test_codex_maps_its_items() -> None:
    mapper = CodexMapper(clock=iter(range(100)).__next__)
    events = _map(mapper, CODEX)
    calls = _of(events, ToolCallEvent)
    assert [(c.name, c.input) for c in calls] == [
        ("Bash", {"command": "bash -lc ls"}),
        ("Write", {"file_path": "a.py"}),
        ("Edit", {"file_path": "b.py"}),
        ("mcp__docs__search", {"q": "x"}),
    ]
    results = _of(events, ToolResultEvent)
    assert results[0].output == "docs\nsdk\n" and not results[0].is_error
    assert results[-1].output == "found"
    assert [i.status for i in _of(events, PlanEvent)[0].items] == [
        "completed",
        "in_progress",
        "pending",
    ]
    assert _of(events, ProgressEvent)[0].detail == "Look."

    result = mapper.finish(0, [])
    assert result.status == "completed"
    assert result.session_id == "0199a213-81c0"
    assert result.final_text == "Repo contains docs."
    assert (result.usage.input_tokens, result.usage.cache_read_tokens) == (315, 24448)
    assert result.usage.turns == 1


def test_codex_without_a_finished_turn_fails() -> None:
    mapper = CodexMapper()
    _map(mapper, [{"type": "turn.failed", "error": {"message": "rate limited"}}])
    result = mapper.finish(1, [])
    assert result.status == "failed" and result.error == "rate limited"
    assert CodexMapper().finish(0, ["auth error"]).error == "auth error"


def test_codex_reconnects_are_only_a_notice() -> None:
    mapper = CodexMapper()
    events = _map(mapper, [{"type": "error", "message": "Reconnecting... 1/5"}, *CODEX[-1:]])
    assert _of(events, NoticeEvent) and mapper.finish(0, []).status == "completed"


def test_codex_command(tmp_path: Path) -> None:
    options = EngineOptions(
        model="gpt-5.5",
        reasoning_effort="high",
        engine_options={"cli_path": "/bin/codex"},
    )
    argv = codex_command("hi", tmp_path, options).argv
    assert argv[:5] == ["/bin/codex", "exec", "--json", "--skip-git-repo-check", f"--cd={tmp_path}"]
    assert "--sandbox=workspace-write" in argv
    assert "--config=sandbox_workspace_write.network_access=true" in argv
    assert '--config=model_reasoning_effort="high"' in argv
    assert f"--add-dir={home_root()}" in argv  # the sted CLI keeps its state there
    assert argv[-1] == "-"


def test_codex_resume_comes_after_the_options(tmp_path: Path) -> None:
    options = EngineOptions(resume_session="t-9", engine_options={"cli_path": "codex"})
    argv = codex_command("hi", tmp_path, options).argv
    assert argv[-3:] == ["resume", "t-9", "-"]
    assert argv.index("--json") < argv.index("resume")


def test_codex_sandbox_choices(tmp_path: Path) -> None:
    read_only = codex_command("hi", tmp_path, _opts(cli_path="c", sandbox="read-only")).argv
    assert "--sandbox=read-only" in read_only
    assert not any(a.startswith("--add-dir") for a in read_only)
    bypass = codex_command("hi", tmp_path, _opts(cli_path="c", sandbox="bypass")).argv
    assert "--dangerously-bypass-approvals-and-sandbox" in bypass
    with pytest.raises(EngineError, match="cannot deny single tools"):
        codex_command("hi", tmp_path, _opts(cli_path="c", disallowed_tools=["Bash"]))
    with pytest.raises(EngineError, match="sandbox"):
        codex_command("hi", tmp_path, _opts(cli_path="c", sandbox="open"))


# ------------------------------------------------------------------ antigravity

AGY = [
    {
        "event": "init",
        "conversation_id": "conv-1",
        "init": {
            "cwd": "/repo",
            "tools": ["run_command"],
            "permission_mode": "always-proceed",
            "model": "gemini-4",
        },
    },
    {
        "event": "step_update",
        "step_update": {
            "conversation_id": "conv-1",
            "step_index": 0,
            "state": "DONE",
            "step_type": "user_input",
        },
    },
    {
        "event": "step_update",
        "step_update": {
            "step_index": 1,
            "state": "DONE",
            "step_type": "tool",
            "tool_name": "run_command",
            "duration_seconds": 0.07,
            "tool_info": {
                "name": "run_command",
                "parameters": {"CommandLine": "echo hi"},
                "output": "hi\r\n",
            },
        },
    },
    {
        "event": "step_update",
        "step_update": {
            "step_index": 2,
            "state": "DONE",
            "step_type": "tool",
            "tool_name": "write_to_file",
            "tool_info": {
                "name": "write_to_file",
                "parameters": {"TargetFile": "/repo/x.md"},
                "error": {"type": "denied", "message": "not allowed"},
            },
            "subagent_info": {"subagents": [{"conversation_id": "sub-1", "role": "reviewer"}]},
        },
    },
    {
        "event": "step_update",
        "step_update": {
            "step_index": 3,
            "state": "ACTIVE",
            "step_type": "agent_response",
            "text_delta": "Done ",
        },
    },
    {
        "event": "step_update",
        "step_update": {
            "step_index": 3,
            "state": "DONE",
            "step_type": "agent_response",
            "text_delta": "now.\n",
        },
    },
    {
        "event": "result",
        "result": {
            "conversation_id": "conv-1",
            "status": "SUCCESS",
            "response": "Done now.\n",
            "duration_seconds": 6.88,
            "num_turns": 1,
            "usage": {
                "input_tokens": 10415,
                "output_tokens": 657,
                "thinking_tokens": 616,
                "cache_read_tokens": 8113,
                "total_tokens": 11072,
            },
        },
    },
]


def test_antigravity_maps_its_steps() -> None:
    mapper = AntigravityMapper(stream_text=True)
    events = _map(mapper, AGY)
    assert _of(events, NoticeEvent)[0].label == "Model: gemini-4"
    calls = _of(events, ToolCallEvent)
    assert [(c.name, c.input.get("command") or c.input.get("file_path")) for c in calls] == [
        ("Bash", "echo hi"),
        ("Write", "/repo/x.md"),
    ]
    results = _of(events, ToolResultEvent)
    assert results[0].output == "hi\r\n" and results[0].duration_ms == 70
    assert results[1].is_error and results[1].output == "not allowed"
    assert [e.text for e in _of(events, TextDeltaEvent)] == ["Done "]
    assert [e.text for e in _of(events, MessageEvent)] == ["Done now.\n"]
    assert _of(events, TaskEvent)[0].description == "reviewer"

    result = mapper.finish(0, [])
    assert result.status == "completed"
    assert result.session_id == "conv-1"
    assert result.usage.output_tokens == 657  # thinking tokens are already in it
    assert result.duration_ms == 6880


def _agy_fixture(name: str) -> list[dict[str, Any]]:
    path = FIXTURE.parent / f"antigravity-{name}.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def test_antigravity_maps_a_real_run() -> None:
    mapper = AntigravityMapper()
    events = _map(mapper, _agy_fixture("stream"))
    calls = _of(events, ToolCallEvent)
    assert [(c.name, c.input.get("command") or c.input.get("file_path")) for c in calls] == [
        ("Read", "/repo/README.md"),
        ("Bash", "ls -la"),
        ("Write", "/repo/notes.txt"),
    ]
    assert not any(r.is_error for r in _of(events, ToolResultEvent))
    assert [e.text for e in _of(events, MessageEvent)] == ["DONE\n"]
    result = mapper.finish(0, [])
    assert result.status == "completed" and result.final_text == "DONE\n"
    # the sum of its four model calls, which is what the result reports for a new conversation
    assert (result.usage.input_tokens, result.usage.output_tokens) == (23495, 551)
    assert result.usage.cache_read_tokens == 44481 and result.usage.turns == 4


def test_antigravity_counts_only_this_run_of_a_resumed_conversation() -> None:
    mapper = AntigravityMapper()
    events = _map(mapper, _agy_fixture("resume"))
    calls = _of(events, ToolCallEvent)
    assert [c.name for c in calls] == ["Edit", "Bash", "Bash"]
    denied, failed = _of(events, ToolResultEvent)[1:]
    assert denied.is_error and "deny rule" in denied.output
    assert failed.is_error and failed.output.startswith("Command exited with code 1")
    result = mapper.finish(0, [])
    assert result.status == "completed" and result.final_text == "banana\n"
    # the result says 32346 / 1451 for the whole conversation; this run's four calls:
    assert (result.usage.input_tokens, result.usage.output_tokens) == (8851, 900)
    assert result.usage.turns == 4


def test_antigravity_timeout_fails_the_run() -> None:
    mapper = AntigravityMapper()
    events = _map(mapper, _agy_fixture("timeout"))
    (call,) = _of(events, ToolCallEvent)
    (unfinished,) = _of(events, ToolResultEvent)
    assert call.input["command"] == "sleep 30"
    assert unfinished.call_id == call.call_id and unfinished.is_error
    result = mapper.finish(0, [])  # agy says SUCCESS and exits 0
    assert result.status == "failed"
    assert result.error == (
        "Antigravity stopped before finishing: it ran past its time limit (timeout)"
    )


@pytest.mark.parametrize(("status", "ended"), [("CANCELED", "stopped"), ("ERROR", "failed")])
def test_antigravity_statuses(status: str, ended: str) -> None:
    mapper = AntigravityMapper()
    _map(mapper, [{"event": "result", "result": {"status": status, "error": "nope\nmore"}}])
    result = mapper.finish(1, [])
    assert result.status == ended and result.error == "nope"


def test_antigravity_command(tmp_path: Path) -> None:
    options = EngineOptions(
        model="gemini-4",
        reasoning_effort="high",
        resume_session="conv-1",
        engine_options={
            "cli_path": "/bin/agy",
            "allowed_tools": ["Bash(npm test)"],
            "disallowed_tools": ["Bash(git push:*)", "WebFetch"],
            "timeout": "30m",
        },
    )
    command = agy_command("hi", tmp_path, options)
    argv = command.argv
    assert argv[:3] == ["/bin/agy", "--input-format=stream-json", "--output-format=stream-json"]
    assert "--dangerously-skip-permissions" in argv and "--sandbox" in argv
    settings = json.loads(next(a for a in argv if a.startswith("--settings=")).split("=", 1)[1])
    assert settings == {
        "permissions": {
            "allow": ["command(npm test)"],
            "deny": ["command(git push)", "read_url(*)"],
        }
    }
    for flag in (
        "--model=gemini-4",
        "--effort=high",
        "--conversation=conv-1",
        "--print-timeout=30m",
    ):
        assert flag in argv
    assert json.loads(command.stdin) == {"event": "user", "message": {"content": "hi"}}


def test_antigravity_model_provider_goes_into_the_run_settings(tmp_path: Path) -> None:
    argv = agy_command("hi", tmp_path, _opts(cli_path="a", model_provider="gemini")).argv
    assert '--settings={"modelProvider":"gemini"}' in argv
    with pytest.raises(EngineError, match="model_provider"):
        agy_command("hi", tmp_path, _opts(cli_path="a", model_provider=3))


def test_antigravity_rules_mode_keeps_the_sted_cli(tmp_path: Path) -> None:
    argv = agy_command("hi", tmp_path, _opts(cli_path="a", permission_mode="rules")).argv
    assert "--dangerously-skip-permissions" not in argv
    assert '"allow":["command(sted)"]' in next(a for a in argv if a.startswith("--settings="))


def test_antigravity_tool_rules() -> None:
    assert tool_rule("Bash") == "command(*)"
    assert tool_rule("Bash(npm run:*)") == "command(npm run)"
    assert tool_rule("Edit(/tmp/out)") == "write_file(/tmp/out)"
    assert tool_rule("mcp(linter/*)") == "mcp(linter/*)"
    assert user_line("a\nb").endswith("\n") and user_line("a\nb").count("\n") == 1


# ------------------------------------------------------------- shared process

FAKE = """
import json, os, sys
record = os.environ["FAKE_RECORD"]
json.dump({"argv": sys.argv[1:], "stdin": sys.stdin.read(), "cwd": os.getcwd()},
          open(record, "w"))
for line in open(os.environ["FAKE_LINES"]):
    print(line.rstrip("\\n"), flush=True)
print("a warning", file=sys.stderr)
sys.exit(int(os.environ.get("FAKE_EXIT", "0")))
"""


@pytest.fixture
def fake(tmp_path: Path) -> dict[str, Path]:
    script = tmp_path / "fake-agent"
    script.write_text(f"#!{sys.executable}\n{FAKE}")
    script.chmod(0o755)
    work = tmp_path / "work"
    work.mkdir()
    return {
        "script": script,
        "work": work,
        "lines": tmp_path / "lines.jsonl",
        "record": tmp_path / "record.json",
        "transcript": tmp_path / "t.jsonl",
    }


async def _run(engine: Any, fake: dict[str, Path], lines: list[dict[str, Any]], **env: str):
    fake["lines"].write_text("\n".join(json.dumps(line) for line in lines) + "\n")
    options = EngineOptions(
        max_cost_usd=1.0,
        transcript=fake["transcript"],
        env={"FAKE_RECORD": str(fake["record"]), "FAKE_LINES": str(fake["lines"]), **env},
        engine_options={"cli_path": str(fake["script"])},
    )
    run = engine.start(EngineTask.prompt("Do the thing."), fake["work"], options)
    events = [event async for event in run.events()]
    return run, events


async def test_cursor_runs_as_a_process(fake: dict[str, Path]) -> None:
    run, events = await _run(CursorEngine(), fake, CURSOR)
    record = json.loads(fake["record"].read_text())
    assert record["stdin"] == "Do the thing."
    assert Path(record["cwd"]).resolve() == fake["work"].resolve()
    assert run.result.status == "completed" and run.result.final_text == "done"
    assert _of(events, NoticeEvent)[0].label == "Budget not enforced"
    lines = fake["transcript"].read_text().splitlines()
    assert json.loads(lines[0])["type"] == "stedra_task"
    assert json.loads(lines[0])["prompt"] == "Do the thing."
    assert len(lines) == len(CURSOR) + 3  # task, every line, stderr, result
    assert json.loads(lines[-1])["status"] == "completed"


async def test_codex_runs_as_a_process(fake: dict[str, Path]) -> None:
    run, _ = await _run(CodexEngine(), fake, CODEX)
    assert run.result.status == "completed"
    assert json.loads(fake["record"].read_text())["argv"][-1] == "-"


async def test_antigravity_runs_as_a_process(fake: dict[str, Path]) -> None:
    run, _ = await _run(AntigravityEngine(), fake, AGY)
    sent = json.loads(json.loads(fake["record"].read_text())["stdin"])
    assert sent["message"]["content"] == "Do the thing."
    assert run.result.status == "completed" and run.result.session_id == "conv-1"


async def test_an_exit_without_a_result_fails_with_stderr(fake: dict[str, Path]) -> None:
    run, _ = await _run(CursorEngine(), fake, CURSOR[:3], FAKE_EXIT="3")
    assert run.result.status == "failed"
    assert "a warning" in (run.result.error or "")


async def test_a_missing_executable_fails_the_run(tmp_path: Path) -> None:
    options = EngineOptions(engine_options={"cli_path": str(tmp_path / "nope")})
    run = CodexEngine().start(EngineTask.prompt("x"), tmp_path, options)
    assert [e async for e in run.events()] == []
    assert run.result.status == "failed" and "cannot start" in (run.result.error or "")


# ------------------------------------------------------------------ transcripts


def test_trace_reads_a_cursor_transcript(tmp_path: Path) -> None:
    file = tmp_path / "t.jsonl"
    file.write_text(FIXTURE.read_text())
    found = transcripts.entries(file)
    kinds = [e["kind"] for e in found]
    assert kinds[0] == "session"
    calls = [e for e in found if e["kind"] == "tool_call"]
    assert [c["name"] for c in calls][:2] == ["Glob", "getMcpTools"]
    thoughts = [e for e in found if e["kind"] == "thinking"]
    assert thoughts[0]["text"].startswith("The user wants me to:\n1. Read")  # pieces read as one
    assert found[-1]["kind"] == "result"


def test_trace_tells_codex_from_copilot(tmp_path: Path) -> None:
    file = tmp_path / "t.jsonl"
    file.write_text("\n".join(json.dumps(line) for line in CODEX))
    found = transcripts.entries(file)
    assert found[0] == {"kind": "session", "session_id": "0199a213-81c0", "tools": []}
    assert any(e["kind"] == "tool_call" and e["name"] == "Bash" for e in found)
    assert any(e["kind"] == "message" and e["text"] == "Repo contains docs." for e in found)


def test_trace_reads_an_antigravity_transcript(tmp_path: Path) -> None:
    file = tmp_path / "t.jsonl"
    file.write_text("\n".join(json.dumps(line) for line in AGY))
    found = transcripts.entries(file)
    assert found[0]["session_id"] == "conv-1"
    assert [e["text"] for e in found if e["kind"] == "message"] == ["Done now.\n"]
    assert [e["name"] for e in found if e["kind"] == "tool_call"] == ["Bash", "Write"]


# ---------------------------------------------------------------- integration


@pytest.mark.parametrize("engine", [CursorEngine(), CodexEngine(), AntigravityEngine()])
async def test_drafting_refuses_agents_that_cannot_stay_read_only(
    engine: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from stedra.engines.registry import EngineRegistry
    from stedra.workitems.draft import DraftError, draft_turn

    monkeypatch.setattr(engine, "check", lambda: [])
    monkeypatch.setattr(engine, "available_models", lambda: (None, "model discovery unsupported"))
    engines = EngineRegistry({engine.name: engine})
    engines.refresh()
    server = SimpleNamespace(
        config=SimpleNamespace(defaults=SimpleNamespace(engine=engine.name, model="auto")),
        engines=engines,
    )
    with pytest.raises(DraftError, match="needs the claude or copilot engine"):
        await draft_turn(server, None, "feature", [], "An idea")  # type: ignore[arg-type]


def test_work_items_accept_the_new_engines(tmp_path: Path) -> None:
    from stedra.core.db import SqliteDatabase

    db = SqliteDatabase(tmp_path / "c.db")
    db.migrate()
    db.execute(
        "INSERT INTO repos (id, name, path, origin_url, default_branch, created_at)"
        " VALUES ('r', 'r', '/r', NULL, 'main', 'now')"
    )
    for number, name in enumerate(("cursor", "codex", "antigravity")):
        db.execute(
            "INSERT INTO work_items (id, number, repo_id, type, title, spec, engine,"
            " created_by, created_at, updated_at)"
            " VALUES (?, ?, 'r', 'feature', 't', 's', ?, 'me', 'now', 'now')",
            (f"CB-{number}", number, name),
        )
    rows = db.execute("SELECT engine FROM work_items ORDER BY engine").fetchall()
    assert [r[0] for r in rows] == ["antigravity", "codex", "cursor"]
