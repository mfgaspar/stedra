from __future__ import annotations

from threading import Event, Thread
from time import sleep

import pytest

from stedra.engines import discovery
from stedra.engines.discovery import EngineStatus
from stedra.engines.fake import FakeEngine
from stedra.engines.registry import EngineError, EngineRegistry


class DiscoverableFake(FakeEngine):
    def __init__(
        self,
        name: str,
        *,
        problems: list[str] | None = None,
        models: frozenset[str] | None = None,
        model_problem: str | None = None,
    ) -> None:
        super().__init__(name=name)
        self.problems = problems or []
        self.models = models
        self.model_problem = model_problem

    def check(self) -> list[str]:
        return self.problems

    def available_models(self) -> tuple[frozenset[str] | None, str | None]:
        return self.models, self.model_problem


def registry(*engines: DiscoverableFake) -> EngineRegistry:
    result = EngineRegistry({engine.name: engine for engine in engines})
    result.refresh()
    return result


def test_auto_uses_fixed_preference_order() -> None:
    engines = [
        DiscoverableFake(name, models=frozenset())
        for name in ("antigravity", "cursor", "copilot", "claude", "codex")
    ]
    assert registry(*engines).resolve_engine("auto") == "claude"


def test_explicit_ready_engine_is_preserved() -> None:
    engines = [
        DiscoverableFake("claude", models=frozenset()),
        DiscoverableFake("codex", models=frozenset()),
    ]
    assert registry(*engines).resolve_engine("codex") == "codex"


def test_unavailable_explicit_engine_falls_back_to_first_ready() -> None:
    engines = [
        DiscoverableFake("claude", problems=["not installed"]),
        DiscoverableFake("copilot", models=frozenset()),
        DiscoverableFake("codex", models=frozenset()),
    ]
    assert registry(*engines).resolve_engine("claude") == "copilot"


def test_unknown_engine_names_remain_errors() -> None:
    with pytest.raises(EngineError, match="typo.*not available"):
        registry(DiscoverableFake("claude", models=frozenset())).resolve_engine("typo")


def test_no_ready_engine_error_includes_probe_diagnostics() -> None:
    engines = [
        DiscoverableFake("claude", problems=["Claude CLI missing"]),
        DiscoverableFake("copilot", problems=["not signed in"]),
    ]
    with pytest.raises(EngineError) as error:
        registry(*engines).resolve_engine("auto")
    assert "Claude CLI missing" in str(error.value)
    assert "not signed in" in str(error.value)


def test_model_status_distinguishes_unsupported_listing_from_empty_listing() -> None:
    result = registry(
        DiscoverableFake("claude", models=None, model_problem="model query unsupported"),
        DiscoverableFake("copilot", models=frozenset()),
    )
    assert result.statuses["claude"].models is None
    assert result.statuses["copilot"].models == frozenset()
    with pytest.raises(TypeError):
        result.statuses["codex"] = EngineStatus(True, (), frozenset(), None)  # type: ignore[index]


def test_known_model_is_preserved_and_missing_model_falls_back_to_auto() -> None:
    result = registry(
        DiscoverableFake("claude", models=frozenset({"opus", "sonnet"})),
    )
    assert result.resolve_model("claude", "opus") == ("opus", None)
    effective, reason = result.resolve_model("claude", "unknown")
    assert effective is None
    assert "unknown" in (reason or "")
    assert result.resolve_model("claude", "auto") == (None, None)


def test_unsupported_model_query_uses_auto_and_keeps_diagnostic() -> None:
    result = registry(
        DiscoverableFake("claude", models=None, model_problem="native list command failed"),
    )
    effective, reason = result.resolve_model("claude", "opus")
    assert effective is None
    assert "native list command failed" in (reason or "")


def test_native_model_query_runs_metadata_command_without_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[list[str], dict[str, object]]] = []

    class Result:
        returncode = 0
        stdout = "- claude-sonnet-4-5\n- claude-opus-4-1\n"
        stderr = ""

    def run(command: list[str], **kwargs: object) -> Result:
        calls.append((command, kwargs))
        return Result()

    monkeypatch.setattr(discovery.subprocess, "run", run)
    monkeypatch.setattr(discovery, "child_env", lambda engine: {"FOR": engine})
    models, problem = discovery.query_native_models(
        "/usr/bin/cursor-agent", ("models",), engine="cursor", product="Cursor CLI"
    )
    assert models == frozenset({"claude-sonnet-4-5", "claude-opus-4-1"})
    assert problem is None
    assert calls == [
        (
            ["/usr/bin/cursor-agent", "models"],
            {"capture_output": True, "text": True, "timeout": 15, "check": False,
             "env": {"FOR": "cursor"}},
        )
    ]


def test_native_model_query_failure_keeps_diagnostic(monkeypatch: pytest.MonkeyPatch) -> None:
    class Result:
        returncode = 2
        stdout = ""
        stderr = "not signed in"

    monkeypatch.setattr(discovery.subprocess, "run", lambda *_args, **_kwargs: Result())
    models, problem = discovery.query_native_models(
        "/usr/bin/agy",
        ("models", "--output-format", "json"),
        engine="antigravity",
        product="Antigravity CLI",
        json_output=True,
    )
    assert models is None
    assert "not signed in" in (problem or "")


def test_json_model_query_preserves_authoritative_empty_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Result:
        returncode = 0
        stdout = '{"models": []}'
        stderr = ""

    monkeypatch.setattr(discovery.subprocess, "run", lambda *_args, **_kwargs: Result())
    models, problem = discovery.query_native_models(
        "/usr/bin/agy",
        ("models", "--output-format", "json"),
        engine="antigravity",
        product="Antigravity CLI",
        json_output=True,
    )
    assert models == frozenset()
    assert problem is None


def test_refresh_replaces_the_snapshot_atomically() -> None:
    entered = Event()
    release = Event()

    class SlowEngine(DiscoverableFake):
        def check(self) -> list[str]:
            entered.set()
            assert release.wait(2)
            return ["new problem"]

    slow = SlowEngine("claude", models=frozenset({"old"}))
    fast = DiscoverableFake("copilot", models=frozenset({"model"}))
    result = registry(slow, fast)
    previous = result.statuses
    slow.models = frozenset({"new"})
    thread = Thread(target=result.refresh)
    thread.start()
    assert entered.wait(1)
    sleep(0.02)
    assert result.statuses is previous
    release.set()
    thread.join(2)
    assert not thread.is_alive()
    assert result.statuses is not previous
    assert result.statuses["claude"] == EngineStatus(
        ready=False,
        problems=("new problem",),
        models=frozenset({"new"}),
        model_problem=None,
    )
