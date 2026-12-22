"""The fake engine: `Steps` picks the script for each task; `registry()` registers it as
`fake`, `claude` and `copilot`. With ``real_engines`` only the demo repos get the script and
every other repo runs the real Claude / Copilot engines (`Routed`)."""

from __future__ import annotations

import threading
from pathlib import Path

from demo.base import BILLING, PAYMENTS, Ctx
from demo.features import (
    analyze,
    assess,
    bug_fix,
    bug_test,
    checklist,
    clarify,
    constitution,
    converge,
    find_skills,
    implement,
    plan,
    specify,
    tasks,
)
from demo.grill import grill
from stedra.engines.base import Engine, EngineOptions, EngineRun, EngineTask
from stedra.engines.fake import FakeEngine, Script
from stedra.engines.registry import EngineRegistry, default_registry


class Steps:
    """The scripts for every built-in skill. Behaviour comes from the marker in the work
    item's spec, which reaches the engine as the args of specify/assess and is then read
    back from the feature's spec.md / assessment.md."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.first_run: dict[str, str] = {}  # feature -> its first run (later ones are retries)
        self.attempts: dict[str, int] = {}  # run -> fix/converge rounds so far

    # ------------------------------------------------------------------ helpers

    def __call__(self, task: EngineTask, cwd: Path, options: EngineOptions) -> Script:
        feature = options.env.get("STEDRA_FEATURE", "000-demo")
        run_id = options.env.get("STEDRA_RUN_ID", "run")
        with self.lock:
            first = self.first_run.setdefault(feature, run_id)
        ctx = Ctx(task, cwd, feature, run_id, retry=first != run_id, steps=self)
        ctx.env = options.env
        if task.kind == "prompt" and "Assess this single work item only." in task.text:
            return Script(final_text='{"status":"ready"}')
        if task.text == "intention-foundation-grill":
            return grill(ctx, task.args or "")
        handler = HANDLERS.get(task.text)
        if handler is None:
            return Script([*ctx.think(f"Running {task.text}."), ctx.say("Done."), ctx.cost(0.03)])
        return handler(ctx)

    def bump(self, run_id: str) -> int:
        with self.lock:
            self.attempts[run_id] = self.attempts.get(run_id, 0) + 1
            return self.attempts[run_id]


HANDLERS = {
    "stedra-constitution": constitution,
    "stedra-specify": specify,
    "stedra-clarify": clarify,
    "stedra-plan": plan,
    "stedra-find-skills": find_skills,
    "stedra-checklist": checklist,
    "stedra-tasks": tasks,
    "stedra-analyze": analyze,
    "stedra-implement": implement,
    "stedra-converge": converge,
    "stedra-bug-assess": assess,
    "stedra-bug-fix": bug_fix,
    "stedra-bug-test": bug_test,
}


SCRIPTED = (BILLING, PAYMENTS)


class Routed:
    """One engine name, two engines: the demo repos' runs get the scripted ``fake``, every
    other repo's the ``real`` one. Runs say their repo (STEDRA_REPO); installs are told by
    path (the repo or one of its worktrees, `<home>/worktrees/<repo>/...`)."""

    def __init__(self, fake: FakeEngine, real: Engine, scripted_paths: list[Path]) -> None:
        self.name = real.name
        self.resumes_sessions = real.resumes_sessions
        self.fake, self.real, self.scripted_paths = fake, real, scripted_paths

    def start(self, task: EngineTask, cwd: Path, options: EngineOptions) -> EngineRun:
        scripted = options.env.get("STEDRA_REPO") in SCRIPTED
        return (self.fake if scripted else self.real).start(task, cwd, options)

    def install(self, path: Path, *, worktree: bool = False) -> list[Path]:
        # A Grill turn on a demo repo runs the real engine (it sets no STEDRA_REPO), so it
        # needs its skill and templates like any other; only scripted workflow runs skip them.
        grill = "grill" in path.resolve().parts
        if not grill and any(path.resolve().is_relative_to(p) for p in self.scripted_paths):
            return []
        return self.real.install(path, worktree=worktree)

    def check(self) -> list[str]:
        return []  # the demo repos need nothing; a real run reports its own problems


def registry(*, real_engines: bool = False, home: Path | None = None) -> EngineRegistry:
    steps = Steps()
    fakes = {n: FakeEngine(steps, name=n) for n in ("fake", "claude", "copilot")}
    if not real_engines:
        return EngineRegistry(dict(fakes))
    assert home is not None
    scripted = [
        (home / where / name).resolve()
        for name in SCRIPTED
        for where in ("demo-repos", "worktrees")
    ]
    real = default_registry()
    routed: dict[str, Engine] = {"fake": fakes["fake"]}
    for name in ("claude", "copilot"):
        routed[name] = Routed(fakes[name], real.get(name), scripted)
    return EngineRegistry(routed)
