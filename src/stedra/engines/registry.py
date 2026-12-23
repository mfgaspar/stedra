"""Engine adapters by name."""

from __future__ import annotations

from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from threading import RLock
from types import MappingProxyType

from stedra.engines.base import Engine
from stedra.engines.discovery import EngineStatus


class EngineError(Exception):
    """An engine is unknown or unavailable."""


class EngineRegistry:
    def __init__(self, engines: dict[str, Engine] | None = None) -> None:
        self._engines: dict[str, Engine] = dict(engines or {})
        self._statuses: Mapping[str, EngineStatus] = MappingProxyType({})
        self._lock = RLock()

    def register(self, engine: Engine) -> None:
        with self._lock:
            self._engines[engine.name] = engine

    def get(self, name: str) -> Engine:
        with self._lock:
            engine = self._engines.get(name)
            known_names = sorted(self._engines)
        if engine is None:
            known = ", ".join(known_names) or "none"
            raise EngineError(f"Engine {name!r} is not available (available: {known})")
        return engine

    def names(self) -> list[str]:
        with self._lock:
            return sorted(self._engines)

    @property
    def statuses(self) -> Mapping[str, EngineStatus]:
        """The last complete, immutable engine capability snapshot."""
        return self._statuses

    def refresh(self) -> None:
        """Probe all registered engines concurrently and publish one complete snapshot."""
        with self._lock:
            engines = dict(self._engines)

        def probe(engine: Engine) -> EngineStatus:
            try:
                problems = tuple(engine.check())
            except Exception as exc:
                problems = (f"engine check failed: {type(exc).__name__}: {exc}",)
            try:
                models, model_problem = engine.available_models()
            except Exception as exc:
                models = None
                model_problem = f"model discovery failed: {type(exc).__name__}: {exc}"
            if models is not None:
                models = frozenset(models)
            return EngineStatus(not problems, problems, models, model_problem)

        if not engines:
            snapshot: dict[str, EngineStatus] = {}
        else:
            with ThreadPoolExecutor(
                max_workers=len(engines), thread_name_prefix="engine-discovery"
            ) as pool:
                futures = {name: pool.submit(probe, engine) for name, engine in engines.items()}
                snapshot = {name: future.result() for name, future in futures.items()}
        with self._lock:
            self._statuses = MappingProxyType(snapshot)

    def resolve_engine(self, requested: str) -> str:
        """Resolve auto or an unavailable engine using Stedra's stable preference order."""
        if requested != "auto":
            self.get(requested)
            status = self._statuses.get(requested)
            if status is not None and status.ready:
                return requested

        preference = ("claude", "copilot", "cursor", "codex", "antigravity")
        for name in preference:
            status = self._statuses.get(name)
            if status is not None and status.ready:
                return name

        diagnostics = []
        for name in self.names():
            status = self._statuses.get(name)
            if status is None:
                diagnostics.append(f"{name}: not probed")
            elif status.problems:
                diagnostics.append(f"{name}: {'; '.join(status.problems)}")
            else:
                diagnostics.append(f"{name}: unavailable")
        detail = "; ".join(diagnostics) or "no engines are registered"
        raise EngineError(f"No coding engine is ready for {requested!r}: {detail}")

    def resolve_model(self, engine: str, requested: str | None) -> tuple[str | None, str | None]:
        """Keep verified model IDs; use automatic selection when a request cannot be verified."""
        self.get(engine)
        if requested is None or requested == "auto":
            return None, None

        status = self._statuses.get(engine)
        if status is None:
            return None, f"model availability for {engine!r} has not been discovered; using auto"
        if status.models is None:
            detail = status.model_problem or "the CLI does not expose authoritative model metadata"
            return None, f"cannot verify model {requested!r} for {engine!r} ({detail}); using auto"
        if requested in status.models:
            return requested, None
        if not status.models:
            return (
                None,
                f"{engine!r} reported no available models; using auto instead of {requested!r}",
            )
        known = ", ".join(sorted(status.models))
        return (
            None,
            f"model {requested!r} is not available for {engine!r} "
            f"(available: {known}); using auto",
        )


def default_registry() -> EngineRegistry:
    """Engines shipped with stedra."""
    from stedra.engines.antigravity.adapter import AntigravityEngine
    from stedra.engines.claude.adapter import ClaudeEngine
    from stedra.engines.codex.adapter import CodexEngine
    from stedra.engines.copilot.adapter import CopilotEngine
    from stedra.engines.cursor.adapter import CursorEngine

    engines: list[Engine] = [
        ClaudeEngine(),
        CopilotEngine(),
        CursorEngine(),
        CodexEngine(),
        AntigravityEngine(),
    ]
    return EngineRegistry({engine.name: engine for engine in engines})
