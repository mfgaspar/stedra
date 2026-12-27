"""Running workflows: creating runs, executing steps, pausing, resuming and aborting."""

from __future__ import annotations

import asyncio
import getpass
import json
import os
import re
import sys
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from stedra import notify, telemetry
from stedra.access import audit
from stedra.core import locks, store
from stedra.core.config import Config, load_config
from stedra.core.db import Database, utcnow
from stedra.core.home import Home
from stedra.core.ids import new_id
from stedra.core.models import (
    ExecStatus,
    Feature,
    Repo,
    Run,
    RunStatus,
    StepExec,
)
from stedra.engines.base import (
    EngineEvent,
    MessageEvent,
    ToolCallEvent,
    ToolResultEvent,
    Usage,
    UsageEvent,
)
from stedra.engines.registry import EngineError, EngineRegistry, default_registry
from stedra.repos import features, git
from stedra.repos.git import GitError
from stedra.repos.worktrees import commit_all, ensure_feature_worktree, merge_into_default
from stedra.runner import hooks
from stedra.runner.context import Scope, step_result
from stedra.runner.errors import (
    InputError,
    LimitExceeded,
    PausedByPerson,
    RunAborted,
    RunError,
    RunHookFailed,
    RunPaused,
    RunStopped,
    StepFailed,
)
from stedra.runner.questionnaire import Question
from stedra.runner.state import CompletedStep, RunFiles, RunState, check_transition
from stedra.runner.steps import (
    control,
    engine,
    gate,
    pull_request,
    questions,
    shell,
    subworkflow,
    webhook,
)
from stedra.runner.steps.base import Outcome
from stedra.runner.test_report_adapters import TestReportSession
from stedra.runner.test_reports import TestReport, is_test_command
from stedra.tracking import journal, records
from stedra.tracking.aggregate import LEAF
from stedra.workflows import expressions, loader, verification
from stedra.workflows.schema import (
    BaseStep,
    EngineSettings,
    InputSpec,
    InputType,
    Limits,
    Workflow,
    coerce_input,
)
from stedra.workitems.review_scores import parse_review_scores

SUMMARY_LIMIT = 500
ABORT_POLL_SECONDS = 0.25
EventSink = Callable[[dict[str, Any]], None]

LeafExecutor = Callable[["RunContext", Any, StepExec, Scope], Awaitable[Outcome]]

LEAF_EXECUTORS: dict[str, LeafExecutor] = {
    "command": engine.execute,
    "prompt": engine.execute,
    "shell": shell.execute,
    "webhook": webhook.execute,
    "pull-request": pull_request.execute,
    "gate": gate.execute,
    "questions": questions.execute,
}
CONTROL_EXECUTORS: dict[str, LeafExecutor] = {
    "if": control.execute_if,
    "switch": control.execute_switch,
    "while": control.execute_loop,
    "do-while": control.execute_loop,
    "fan-out": control.execute_fan_out,
    "fan-in": control.execute_fan_in,
    "workflow": subworkflow.execute,
}


def _starter(path: Path) -> str:
    """Who starts a run on this machine: the git user name, else the OS user."""
    try:
        name = git.user_name(path)
    except OSError:
        name = None
    return name or getpass.getuser()


# engine_options only the claude engine understands
CLAUDE_ONLY_OPTIONS = frozenset({"transport"})


@dataclass
class Interaction:
    """How a run talks to a person, when one is present."""

    interactive: bool = False
    auto_approve: bool = False  # gates take "approve" and confirmations say yes
    on_auto_approve: Callable[[str, str], None] | None = None  # (gate message, choice taken)
    ask_input: Callable[[str, InputSpec], str] | None = None
    ask_gate: Callable[[str, list[str]], str] | None = None
    ask_confirm: Callable[[str], bool] | None = None
    ask_question: Callable[[Question], str] | None = None


@dataclass
class EngineChoice:
    engine: str
    model: str | None
    reasoning_effort: str | None
    engine_options: dict[str, Any]


@dataclass
class Shared:
    """State shared by a root run and its child runs."""

    root_run_id: str
    run_limits: Limits
    abort_event: asyncio.Event = field(default_factory=asyncio.Event)
    stop_by: str | None = None  # set with abort_event when a person stopped the run instead
    spent_usd: float = 0.0
    # running engine calls, by step or hook execution: the budget set aside for each, and how
    # many calls could run at once where it started
    active: dict[str, tuple[float, int]] = field(default_factory=dict)
    # what finished calls spent, until their execution closes and spent_usd takes it over
    unclosed: dict[str, float] = field(default_factory=dict)
    call_stack: list[str] = field(default_factory=list)

    def reserve(self, exec_id: str, parallel: int) -> float | None:
        """Set aside a share of what is left of the run's budget for one engine call, so that
        concurrent calls can't each spend all of it. None when the run has no cap."""
        cap = self.run_limits.max_cost_usd
        if cap is None:
            return None
        held = sum(share for share, _ in self.active.values())
        left = cap - self.spent_usd - sum(self.unclosed.values()) - held
        if left <= 0:
            raise LimitExceeded(f"the run has no budget left of max_cost_usd ${cap}")
        # nested fan-outs differ in how many calls they run: leave room for the widest
        width = max([parallel, *(width for _, width in self.active.values())])
        share = left / max(width - len(self.active), 1)
        self.active[exec_id] = (share, parallel)
        return share

    def finish(self, exec_id: str, cost_usd: float) -> None:
        """An engine call ended: give back what it left of its share."""
        if self.active.pop(exec_id, None) is not None:
            self.unclosed[exec_id] = cost_usd

    def close(self, exec_id: str, cost_usd: float) -> None:
        self.active.pop(exec_id, None)
        self.unclosed.pop(exec_id, None)
        self.spent_usd += cost_usd


def _summary(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= SUMMARY_LIMIT else text[:SUMMARY_LIMIT] + "…"


class RunContext:
    """Everything one run (root or child) needs while it executes."""

    def __init__(
        self,
        runner: Runner,
        run: Run,
        definition: Workflow,
        files: RunFiles,
        state: RunState,
        repo: Repo,
        feature: Feature | None,
        worktree: Path,
        shared: Shared,
    ) -> None:
        self.runner = runner
        self.run = run
        self.definition = definition
        self.files = files
        self.state = state
        self.repo = repo
        self.feature = feature
        self.worktree = worktree
        self.shared = shared
        self.results: dict[str, dict[str, Any]] = {}
        self.fan_results: dict[str, list[Any]] = {}
        self._seq = files.action_count()
        self._selection_notices: set[tuple[str, str, str]] = set()
        self._test_reports_by_step: dict[str, list[TestReport]] = {}
        self._test_report_sessions_by_step: dict[str, list[TestReportSession]] = {}
        self._test_report_tempdirs_by_step: dict[str, list[Any]] = {}

    # ------------------------------------------------------------------ helpers

    @property
    def db(self) -> Database:
        return self.runner.db

    @property
    def workflow_dir(self) -> str:
        return self.state.workflow_dir or str(self.files.dir)

    @property
    def scope(self) -> str:
        """``feature``, or ``repo`` for a run with no feature."""
        return "feature" if self.feature is not None else "repo"

    def env(self) -> dict[str, str]:
        env = {
            "STEDRA_RUN_ID": self.run.id,
            "STEDRA_REPO": self.repo.name,
            "STEDRA_SCOPE": self.scope,
            "STEDRA_WORKFLOW_DIR": self.workflow_dir,
        }
        if self.feature is not None:
            env["STEDRA_FEATURE"] = self.feature.name
        # skills call the sted CLI: make sure the one running this run is found first
        bin_dir = Path(sys.executable).parent
        cli_name = "sted.exe" if sys.platform == "win32" else "sted"
        if (bin_dir / cli_name).exists():
            env["PATH"] = f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"
        return env

    def expression_context(self, scope: Scope) -> dict[str, Any]:
        return {
            "inputs": self.run.inputs,
            "steps": self.results,
            "context": {
                "run_id": self.run.id,
                "workflow_dir": self.workflow_dir,
                "worktree": str(self.worktree),
                "repo": {"id": self.repo.id, "name": self.repo.name, "dir": str(self.worktree)},
                "constitution_exists": (
                    self.worktree / ".stedra" / "memory" / "constitution.md"
                ).is_file(),
                "feature": self._feature_context(),
                "engine": self.default_engine,
            },
            **scope.extras,
        }

    def _feature_context(self) -> dict[str, Any] | None:
        if self.feature is None:
            return None
        return {
            "id": self.feature.id,
            "name": self.feature.name,
            "branch": self.feature.branch,
            "dir": f"{features.SPECS_DIR}/{self.feature.name}",
        }

    def render(self, text: str, scope: Scope) -> Any:
        return expressions.render(text, self.expression_context(scope))

    def render_text(self, text: str, scope: Scope) -> str:
        return expressions.to_text(self.render(text, scope))

    def condition(self, text: str, scope: Scope) -> bool:
        return expressions.evaluate_condition(text, self.expression_context(scope))

    @property
    def default_engine(self) -> str:
        """The engine of a step that names none: the workflow's, the run's, else the default."""
        meta = self.definition.workflow
        requested = meta.engine or self.run.engine or self.runner.config.defaults.engine
        try:
            return self.runner.engines.resolve_engine(requested)
        except EngineError:
            return requested

    def engine_settings(self, step: EngineSettings, scope: Scope | None = None) -> EngineChoice:
        meta = self.definition.workflow
        config = self.runner.config
        defaults = config.defaults
        requested_engine = step.engine or meta.engine or self.run.engine or defaults.engine
        engine = self.runner.engines.resolve_engine(requested_engine)
        if requested_engine != "auto" and engine != requested_engine:
            status = self.runner.engines.statuses.get(requested_engine)
            if status is None:
                reason = "availability has not been discovered"
            elif status.problems:
                reason = "; ".join(status.problems)
            else:
                reason = "the engine is not ready"
            self._selection_notice(
                "engine",
                requested_engine,
                engine,
                f"Configured engine {requested_engine!r} is unavailable ({reason}); "
                f"using {engine!r}.",
                reason=reason,
            )
        # workflow-level options apply to every engine, so ones only Claude Code takes
        # (the transport) are left out for another engine instead of failing its step
        shared = {
            k: v
            for k, v in meta.engine_options.items()
            if engine == "claude" or k not in CLAUDE_ONLY_OPTIONS
        }
        options = {**config.engines.get(engine, {}), **shared, **step.engine_options}
        scope = scope or Scope()
        requested_model = (
            self._render_setting(step.model, scope)
            or self._render_setting(meta.model, scope)
            or defaults.model
        )
        model, model_reason = self.runner.engines.resolve_model(engine, requested_model)
        if model_reason:
            self._selection_notice("model", engine, requested_model or "auto", model_reason)
        return EngineChoice(
            engine=engine,
            model=model,
            reasoning_effort=self._render_setting(step.reasoning_effort, scope)
            or self._render_setting(meta.reasoning_effort, scope),
            engine_options={k: self._render_option(v, scope) for k, v in options.items()},
        )

    def _selection_notice(
        self, kind: str, requested: str, effective: str, message: str, *, reason: str | None = None
    ) -> None:
        key = (kind, requested, effective)
        if key in self._selection_notices:
            return
        self._selection_notices.add(key)
        self.emit("notice", message=message)
        if kind == "model":
            detail = {
                "kind": kind,
                "engine": requested,
                "requested": effective,
                "effective": "auto",
                "reason": reason or message,
            }
        else:
            detail = {
                "kind": kind,
                "requested": requested,
                "effective": effective,
                "reason": reason or message,
            }
        from stedra.workitems.service import for_run

        item = for_run(self.db, self.shared.root_run_id)
        audit.record(
            self.db,
            actor_id="stedra",
            actor_name="Stedra",
            action="execution_fallback",
            repo_id=self.repo.id,
            work_item_id=item.id if item is not None else None,
            run_id=self.run.id,
            detail=detail,
        )

    def _render_setting(self, value: str | None, scope: Scope) -> str | None:
        """A model or reasoning effort; one that renders empty falls back to the next level."""
        if value is None or "{{" not in value:
            return value
        return self.render_text(value, scope).strip() or None

    def _render_option(self, value: Any, scope: Scope) -> Any:
        """Expressions in engine_options; a list item that renders to a list is spliced in."""
        if isinstance(value, str):
            return self.render(value, scope) if "{{" in value else value
        if isinstance(value, list):
            out: list[Any] = []
            for item in value:
                rendered = self._render_option(item, scope)
                if isinstance(item, str) and isinstance(rendered, list):
                    out.extend(rendered)
                else:
                    out.append(rendered)
            return out
        if isinstance(value, dict):
            return {k: self._render_option(v, scope) for k, v in value.items()}
        return value

    def check_limits(self, limits: Limits, usage: Usage, share: float | None) -> None:
        if limits.max_cost_usd is not None and usage.cost_usd > limits.max_cost_usd:
            raise LimitExceeded(
                f"step cost ${usage.cost_usd:.4f} exceeds max_cost_usd ${limits.max_cost_usd}"
            )
        if limits.max_turns is not None and usage.turns > limits.max_turns:
            raise LimitExceeded(f"{usage.turns} turns exceeds max_turns {limits.max_turns}")
        if share is not None and usage.cost_usd > share:
            run_cap = self.shared.run_limits.max_cost_usd
            total = self.shared.spent_usd + usage.cost_usd
            if len(self.shared.active) > 1:
                raise LimitExceeded(
                    f"step cost ${usage.cost_usd:.4f} exceeds its ${share:.4f} share of the run's"
                    f" max_cost_usd ${run_cap}"
                )
            raise LimitExceeded(f"run cost ${total:.4f} exceeds max_cost_usd ${run_cap}")

    def clear_input(self, name: str | None) -> None:
        if name and self.run.inputs.get(name) not in (None, ""):
            self.run.inputs = {**self.run.inputs, name: ""}
            self.run.pause_requested = self._pause_requested()  # asked for during this step
            store.update(self.db, self.run)
            self.files.write_inputs(self.run.inputs)

    def save_state(self) -> None:
        self.files.write_state(self.state)

    def emit(self, type_: str, **data: Any) -> None:
        event = {"type": type_, "run_id": self.run.id, **data}
        self.files.append_event(event)
        if self.runner.on_event is not None:
            self.runner.on_event(event)
        if self.runner.telemetry is not None:
            self.runner.telemetry.handle(event)

    # ---------------------------------------------------------------- recording

    def record_action(
        self,
        step_exec_id: str | None,
        hook_exec_id: str | None,
        *,
        kind: str,
        tool_name: str | None = None,
        input_summary: str | None = None,
        result_summary: str | None = None,
        is_error: bool = False,
        duration_ms: int | None = None,
    ) -> int:
        self._seq += 1
        journal.append_action(
            self.files,
            journal.Action(
                run_id=self.run.id,
                step_exec_id=step_exec_id,
                hook_exec_id=hook_exec_id,
                seq=self._seq,
                kind=kind,
                tool_name=tool_name,
                input_summary=input_summary,
                result_summary=result_summary,
                is_error=is_error,
                duration_ms=duration_ms,
            ),
        )
        return self._seq

    def record_engine_event(
        self, step_exec_id: str | None, hook_exec_id: str | None, event: EngineEvent
    ) -> None:
        if step_exec_id and isinstance(event, ToolCallEvent):
            name = event.name.lower()
            command = next(
                (
                    event.input[key]
                    for key in ("command", "cmd", "script")
                    if isinstance(event.input.get(key), str)
                ),
                None,
            )
            if (
                command
                and re.search(r"bash|shell|powershell|terminal", name)
                and is_test_command(command)
            ):
                for session in self._test_report_sessions_by_step.get(step_exec_id, []):
                    session.observe_command(command)
        self.emit(
            "engine_event",
            exec_id=step_exec_id,
            hook_exec_id=hook_exec_id,
            event=asdict(event),
        )
        if isinstance(event, MessageEvent):
            self.record_action(
                step_exec_id, hook_exec_id, kind="message", input_summary=_summary(event.text)
            )
        elif isinstance(event, ToolCallEvent):
            self.record_action(
                step_exec_id,
                hook_exec_id,
                kind="tool_call",
                tool_name=event.name,
                input_summary=_summary(event.input),
            )
        elif isinstance(event, ToolResultEvent):
            self.record_action(
                step_exec_id,
                hook_exec_id,
                kind="tool_result",
                result_summary=_summary(event.output),
                is_error=event.is_error,
                duration_ms=event.duration_ms,
            )
        elif isinstance(event, UsageEvent):
            pass  # kept in the event log; totals go on the execution row

    def register_test_report_session(
        self,
        step_exec_id: str,
        session: TestReportSession,
        tempdir: Any,
    ) -> None:
        self._test_report_sessions_by_step.setdefault(step_exec_id, []).append(session)
        self._test_report_tempdirs_by_step.setdefault(step_exec_id, []).append(tempdir)

    # ---------------------------------------------------------------- execution

    async def guard(self, coro: Awaitable[Outcome], timeout: float | None) -> Outcome:
        """Run ``coro``, cancelling it on abort (RunAborted), a person's stop (RunStopped) or
        timeout (TimeoutError)."""
        task = asyncio.ensure_future(coro)
        abort = asyncio.ensure_future(self.shared.abort_event.wait())
        try:
            done, _ = await asyncio.wait(
                {task, abort}, timeout=timeout, return_when=asyncio.FIRST_COMPLETED
            )
            if task in done:
                return task.result()
            task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
            if abort in done:
                if self.shared.stop_by is not None:
                    raise RunStopped(self.shared.stop_by)
                raise RunAborted("aborted by request")
            raise TimeoutError
        finally:
            abort.cancel()

    async def run_steps(self, steps: list[Any], scope: Scope) -> None:
        for step in steps:
            await self.run_step(step, scope)

    async def run_step(self, step: BaseStep, scope: Scope) -> dict[str, Any]:
        """Execute one step (or replay it on resume); return what ``steps.<id>`` is."""
        if self.shared.abort_event.is_set() and self.shared.stop_by is None:
            raise RunAborted("aborted by request")
        # stopped between steps: the pause it also asked for stops the run before this one
        key = scope.key(step.id)
        done = self.state.completed.get(key)
        if done is not None:
            self.results[step.id] = done.result
            if step.kind == "fan-out":
                self.fan_results[step.id] = list(done.result["output"].get("results", []))
            return done.result
        self._check_pause(step, key)
        kind = step.kind
        if kind in LEAF_EXECUTORS:
            return await self._execute(step, scope, LEAF_EXECUTORS[kind], leaf=True)
        return await self._execute(step, scope, CONTROL_EXECUTORS[kind], leaf=False)

    def _pause_requested(self) -> bool:
        """Whether a person asked for a pause (on the root run, for a called workflow too)."""
        row = self.db.execute(
            "SELECT pause_requested FROM runs WHERE id = ?", (self.shared.root_run_id,)
        ).fetchone()
        return bool(row is not None and row[0])

    def _check_pause(self, step: BaseStep, key: str) -> None:
        """Stop before a step that hasn't run yet when a person asked for a pause."""
        if not self._pause_requested():
            return
        root = RunFiles(self.runner.home.run_dir(self.shared.root_run_id))
        asked = [e for e in root.read_events() if e.get("type") == "pause_requested"]
        by = str(asked[-1].get("by")) if asked else "unknown"
        self.state.paused_at = key  # the enclosing if / loop / call keep this key
        self.save_state()
        raise PausedByPerson(step.id, key, by)

    def _open_exec(self, step: BaseStep, scope: Scope, key: str) -> StepExec:
        existing_id = self.state.execs.get(key)
        if existing_id is not None:
            row = store.get(self.db, StepExec, existing_id)
            if row is not None and row.status in (ExecStatus.PAUSED, ExecStatus.RUNNING):
                row.status = ExecStatus.RUNNING
                row.error = None
                store.update(self.db, row)
                return row
        attempt = self.state.attempts.get(key, 0) + 1
        row = StepExec(
            id=new_id("exec"),
            run_id=self.run.id,
            step_id=step.id,
            step_type=step.kind,
            parent_exec_id=scope.parent_exec_id,
            iteration=scope.iteration,
            attempt=attempt,
            status=ExecStatus.RUNNING,
            started_at=utcnow(),
        )
        store.insert(self.db, row)
        self.state.execs[key] = row.id
        self.state.attempts[key] = attempt
        return row

    async def _execute(
        self, step: BaseStep, scope: Scope, executor: LeafExecutor, *, leaf: bool
    ) -> dict[str, Any]:
        key = scope.key(step.id)
        row = self._open_exec(step, scope, key)
        self.state.current_step_id = step.id
        self.run.current_step_id = step.id
        store.update(self.db, self.run)
        self.save_state()
        self.emit(
            "step_started",
            exec_id=row.id,
            step_id=step.id,
            key=key,
            step_type=row.step_type,
            parent_exec_id=scope.parent_exec_id,
            name=step.name,
            quiet=step.quiet,
        )

        plan = (
            hooks.step_hooks(self.definition, step.id, workflow_hooks=leaf)
            if leaf or step.kind == "fan-out"
            else None
        )
        try:
            if plan:
                outcome = await self._with_hooks(step, scope, row, plan, executor, leaf=leaf)
            else:
                outcome = await self._body(step, scope, row, executor, leaf=leaf)
        except RunPaused as paused:
            self._close(row, ExecStatus.PAUSED, error=paused.reason, leaf=leaf)
            # the innermost step (the gate itself) is where a resume choice belongs,
            # not the if / loop around it
            if self.state.paused_at is None:
                self.state.paused_at = key
            self.save_state()
            raise
        except RunAborted as aborted:
            self._close(row, ExecStatus.ABORTED, error=aborted.reason, leaf=leaf)
            raise
        except StepFailed as failed:
            self._close(row, ExecStatus.FAILED, error=str(failed), leaf=leaf)
            self._forget(key)
            raise
        except Exception as exc:  # unexpected: always stops the run
            self._close(row, ExecStatus.FAILED, error=f"internal error: {exc!r}", leaf=leaf)
            self._forget(key)
            raise StepFailed(step.id, f"internal error: {exc!r}") from exc

        self._close(row, outcome.status, error=outcome.error, output=outcome.output, leaf=leaf)
        result = step_result(outcome.status, outcome.output, row)
        self.results[step.id] = result
        is_failure = outcome.status is ExecStatus.FAILED
        if not is_failure or step.continue_on_error:
            self.state.completed[key] = CompletedStep(row.id, step.id, row.status.value, result)
            self.state.execs.pop(key, None)
        else:
            self._forget(key)
        self.save_state()
        if outcome.abort_run:
            raise RunAborted(outcome.abort_run)
        if is_failure and not step.continue_on_error:
            raise StepFailed(step.id, outcome.error or "failed")
        return result

    async def _body(
        self, step: BaseStep, scope: Scope, row: StepExec, executor: LeafExecutor, *, leaf: bool
    ) -> Outcome:
        """Run the step itself; expected problems become a failed outcome."""
        try:
            if leaf:
                return await self.guard(executor(self, step, row, scope), step.timeout)
            return await executor(self, step, row, scope)
        except EngineError as exc:
            return Outcome.failed(str(exc))
        except LimitExceeded as exc:
            return Outcome.failed(str(exc))
        except TimeoutError:
            return Outcome.failed(f"timeout after {step.timeout}s")
        except RunStopped as exc:
            return Outcome.failed(str(exc))
        except expressions.ExpressionError as exc:
            return Outcome.failed(f"expression error: {exc}")

    async def _with_hooks(
        self,
        step: BaseStep,
        scope: Scope,
        row: StepExec,
        plan: hooks.StepHooks,
        executor: LeafExecutor,
        *,
        leaf: bool,
    ) -> Outcome:
        """before hooks, the step, after hooks (on success), then the final hooks."""
        # A gate resumed after a pause keeps its row; hooks that already ran are not repeated.
        done = hooks.completed_keys(self.db, self.run.id, row.id)
        error = await hooks.run_group(self, plan.before, row, scope, skip=done)
        if error is not None:
            outcome = Outcome.failed(error)
        else:
            try:
                outcome = await self._body(step, scope, row, executor, leaf=leaf)
            except StepFailed:
                await hooks.run_group(self, plan.final, row, scope, skip=done)
                raise
            # after hooks can read the step's own result as steps.<id>
            self.results[step.id] = step_result(outcome.status, outcome.output, row)
            if outcome.status is ExecStatus.COMPLETED:
                error = await hooks.run_group(self, plan.after, row, scope, skip=done)
                if error is not None:
                    outcome = Outcome(ExecStatus.FAILED, outcome.output, error, outcome.abort_run)
        error = await hooks.run_group(self, plan.final, row, scope, skip=done)
        if error is not None and outcome.status is not ExecStatus.FAILED:
            outcome = Outcome(ExecStatus.FAILED, outcome.output, error, outcome.abort_run)
        return outcome

    def _forget(self, key: str) -> None:
        """A failed execution: the next resume starts a new attempt."""
        self.state.execs.pop(key, None)

    def _close(
        self,
        row: StepExec,
        status: ExecStatus,
        *,
        error: str | None,
        output: dict[str, Any] | None = None,
        leaf: bool,
    ) -> None:
        row.status = status
        row.error = error
        prior_reports = (row.output or {}).get("test_reports", [])
        next_reports = (output or {}).get("test_reports", [])
        reports: list[Any] = [
            report
            for report in (
                *prior_reports,
                *next_reports,
                *self._test_reports_by_step.pop(row.id, []),
            )
            if isinstance(report, dict) and isinstance(report.get("id"), str)
        ]
        combined_output = {**(row.output or {}), **(output or {})}
        report_status: Literal["passed", "failed", "unknown"] = (
            "passed"
            if status is ExecStatus.COMPLETED
            else "failed"
            if status is ExecStatus.FAILED
            else "unknown"
        )
        for session in self._test_report_sessions_by_step.pop(row.id, []):
            reports.extend(session.collect(self.run.id, row.step_id, report_status))
        for tempdir in self._test_report_tempdirs_by_step.pop(row.id, []):
            tempdir.cleanup()
        reports = [
            report
            for report in reports
            if isinstance(report, dict) and isinstance(report.get("id"), str)
        ]
        if output is not None or row.output is not None or reports:
            if reports:
                unique_reports = {report["id"]: report for report in reports}
                combined_output["test_reports"] = list(unique_reports.values())
            row.output = combined_output
        if status is not ExecStatus.PAUSED:
            row.ended_at = utcnow()
            if row.started_at is not None:
                row.duration_ms = int((row.ended_at - row.started_at).total_seconds() * 1000)
        if leaf:
            self.shared.close(row.id, row.cost_usd)  # hooks were counted as they finished
        elif status is not ExecStatus.PAUSED:
            self._roll_up(row)
        if status is not ExecStatus.PAUSED:
            # Kept apart while paused so a resumed gate doesn't count its hooks twice.
            hooks.fold_hook_metrics(self.db, row)
        store.update(self.db, row)
        self.files.write_step_record(row.id, records.step_record(self.db, self.files, row))
        self.emit(
            "step_finished",
            exec_id=row.id,
            step_id=row.step_id,
            status=status.value,
            error=error,
            cost_usd=row.cost_usd,
        )

    def _roll_up(self, row: StepExec) -> None:
        """Totals of a control step = sum of the executions beneath it.

        Usage comes from leaf steps; file changes from leaf steps and fan-outs (whose
        items share the worktree and are tracked as a whole). A fan-out keeps the
        changes its own tracking recorded.
        """
        own_changes = (row.files_changed, row.lines_added, row.lines_removed)
        totals = self.db.execute(
            f"""
            WITH RECURSIVE tree(id) AS (
                SELECT id FROM step_execs WHERE parent_exec_id = ?
                UNION ALL
                SELECT s.id FROM step_execs s JOIN tree t ON s.parent_exec_id = t.id
            )
            SELECT COALESCE(SUM(input_tokens), 0), COALESCE(SUM(output_tokens), 0),
                   COALESCE(SUM(cache_read_tokens), 0), COALESCE(SUM(cache_write_tokens), 0),
                   COALESCE(SUM(cost_usd), 0)
            FROM step_execs WHERE id IN (SELECT id FROM tree)
              AND step_type IN {LEAF}
            """,
            (row.id,),
        ).fetchone()
        (
            row.input_tokens,
            row.output_tokens,
            row.cache_read_tokens,
            row.cache_write_tokens,
            row.cost_usd,
        ) = totals
        if row.step_type == "fan-out":
            row.files_changed, row.lines_added, row.lines_removed = own_changes
            return
        changes = self.db.execute(
            f"""
            WITH RECURSIVE tree(id) AS (
                SELECT id FROM step_execs WHERE parent_exec_id = ?
                UNION ALL
                SELECT s.id FROM step_execs s JOIN tree t ON s.parent_exec_id = t.id
            )
            SELECT COALESCE(SUM(files_changed), 0), COALESCE(SUM(lines_added), 0),
                   COALESCE(SUM(lines_removed), 0)
            FROM step_execs WHERE id IN (SELECT id FROM tree)
              AND (step_type IN {LEAF} OR step_type = 'fan-out')
            """,
            (row.id,),
        ).fetchone()
        row.files_changed, row.lines_added, row.lines_removed = changes


# ============================================================================ runner


class Runner:
    """Creates and executes runs. One instance can drive many runs."""

    def __init__(
        self,
        db: Database,
        home: Home,
        *,
        engines: EngineRegistry | None = None,
        config: Config | None = None,
        interaction: Interaction | None = None,
        on_event: EventSink | None = None,
    ) -> None:
        self.db = db
        self.home = home
        self.engines = engines or default_registry()
        self.config = config or load_config(home)
        self.interaction = interaction or Interaction()
        self.on_event = on_event
        self.telemetry = telemetry.create(db, self.config)
        self.last_warnings: list[str] = []  # non-blocking guidance returned with the new run

    # ---------------------------------------------------------------- creating

    def resolve_inputs(
        self, definition: Workflow, raw: dict[str, Any], *, ask_missing: bool
    ) -> dict[str, Any]:
        unknown = sorted(set(raw) - set(definition.inputs))
        if unknown:
            raise InputError(f"Unknown input(s): {', '.join(unknown)}")
        resolved: dict[str, Any] = {}
        for name, spec in definition.inputs.items():
            if name in raw and raw[name] is not None:
                value: Any = raw[name]
            elif spec.default is not None:
                value = spec.default
            elif spec.required:
                ask = self.interaction.ask_input
                if not (ask_missing and self.interaction.interactive and ask):
                    raise InputError(f"Missing required input {name!r}")
                value = ask(name, spec)
            else:
                continue
            try:
                resolved[name] = coerce_input(spec, value)
            except ValueError as exc:
                raise InputError(f"Input {name!r}: {exc}") from exc
        return resolved

    def _feature_for(
        self, repo: Repo, definition: Workflow, inputs: dict[str, Any], feature_name: str | None
    ) -> Feature:
        if feature_name:
            if features.parse_name(feature_name) is None:
                raise RunError(f"{feature_name!r} is not a feature name (NNN-short-name)")
            return features.upsert_feature(self.db, repo, feature_name)
        short = inputs.get("feature_name") if "feature_name" in definition.inputs else None
        text = next(
            (
                str(inputs[name])
                for name, spec in definition.inputs.items()
                if spec.required and spec.type is InputType.STRING and inputs.get(name)
            ),
            definition.workflow.name,
        )
        name = features.allocate_name(Path(repo.path), text, short_name=short or None)
        return features.upsert_feature(self.db, repo, name)

    def create_run(
        self,
        repo: Repo,
        workflow: loader.LoadedWorkflow | str | None,
        inputs: dict[str, Any] | None = None,
        *,
        feature: str | None = None,
        started_by: str | None = None,
        engine: str | None = None,
        repo_lock: locks.Lock | None = None,
    ) -> Run:
        """Validate inputs, pick the feature and write the run (status ``created``).

        ``started_by`` is who starts it; without it, the repo's git user (else the OS user).
        ``engine`` is the run's engine for steps and hooks that name none and whose workflow
        names none (``auto`` or None: the configured default).

        No workflow means the configured default (``defaults.workflow``).
        """
        self.last_warnings = []
        workflow = workflow or self.config.defaults.workflow
        loaded = (
            loader.resolve(workflow, Path(repo.path)) if isinstance(workflow, str) else workflow
        )
        definition = loaded.definition
        resolved = self.resolve_inputs(definition, inputs or {}, ask_missing=True)
        run_engine = None if engine in (None, "auto") else engine
        repo_scope = definition.workflow.execution_scope == "repo"
        owns_repo_lock = False
        if repo_scope and repo_lock is None:
            try:
                repo_lock = locks.acquire(self.db, locks.repo_lock_key(repo.id))
            except locks.LockHeld as exc:
                self._check_no_repo_run(repo)
                raise RunError(
                    f"Repo {repo.name} already has an active run ({exc.info.run_id})"
                ) from exc
            repo_lock.keep_alive()
            owns_repo_lock = True
        if repo_scope:
            try:
                if feature:
                    raise RunError(
                        f"{definition.id} is a repo-scoped workflow; it takes no feature"
                    )
                self._check_no_repo_run(repo, repo_lock=repo_lock)
                feat = None
            except BaseException:
                if owns_repo_lock:
                    repo_lock.release()
                raise
        else:
            feat = self._feature_for(repo, definition, resolved, feature)
            held = locks.read_lock(self.db, locks.feature_lock_key(feat.id))
            if held is not None and not locks.is_stale(held):
                raise RunError(f"Feature {feat.name} already has an active run ({held.run_id})")
        try:
            run = Run(
                id=new_id("run"),
                repo_id=repo.id,
                feature_id=feat.id if feat else None,
                workflow_id=definition.id,
                workflow_version=definition.workflow.version,
                inputs=resolved,
                started_by=started_by or _starter(Path(repo.path)),
                engine=run_engine,
            )
            files = RunFiles(self.home.run_dir(run.id))
            files.create(loaded.path.read_text(), resolved)
            state = RunState(workflow_dir=str(loaded.directory), workflow_source=loaded.source)
            files.write_state(state)
            store.insert(self.db, run)
            if feat is None:
                files.append_event(
                    {"type": "run_created", "run_id": run.id, "feature": None, "scope": "repo"}
                )
            else:
                files.append_event(
                    {
                        "type": "run_created",
                        "run_id": run.id,
                        "feature": feat.name,
                        "warnings": self.last_warnings,
                    }
                )
            self.last_warnings = []
            return run
        finally:
            if owns_repo_lock:
                repo_lock.release()

    def _check_no_repo_run(self, repo: Repo, *, repo_lock: locks.Lock | None = None) -> None:
        """Allow only one active repo-scoped root workflow at a time."""
        active = store.select(
            self.db,
            Run,
            "repo_id = ? AND feature_id IS NULL AND parent_run_id IS NULL AND status IN (?, ?, ?)",
            (repo.id, RunStatus.CREATED.value, RunStatus.RUNNING.value, RunStatus.PAUSED.value),
            "created_at DESC",
        )
        found = active[0] if active else None
        active = (found.id, found.workflow_id, found.status) if found is not None else None
        held = locks.read_lock(self.db, locks.repo_lock_key(repo.id))
        owns_lock = (
            held is not None and repo_lock is not None and held.owner == repo_lock.info.owner
        )
        if active is None and held is not None and not locks.is_stale(held) and not owns_lock:
            holder = store.get(self.db, Run, str(held.run_id))
            workflow_id = holder.workflow_id if holder else "unknown"
            active = (str(held.run_id), workflow_id, RunStatus.RUNNING)
        if active is not None:
            run_id, workflow_id, status = active
            raise RunError(
                f"Repo {repo.name} already has a root workflow run "
                f"({run_id}, {workflow_id}) in {status.value} state; wait for it to finish"
            )

    def create_child_run(
        self,
        parent: RunContext,
        loaded: loader.LoadedWorkflow,
        inputs: dict[str, Any],
        *,
        parent_exec_id: str,
    ) -> Run:
        resolved = self.resolve_inputs(loaded.definition, inputs, ask_missing=False)
        run = Run(
            id=new_id("run"),
            repo_id=parent.repo.id,
            feature_id=parent.feature.id if parent.feature else None,
            workflow_id=loaded.id,
            workflow_version=loaded.definition.workflow.version,
            inputs=resolved,
            parent_run_id=parent.run.id,
            parent_exec_id=parent_exec_id,
            engine=parent.run.engine,  # a called workflow runs on its caller's engine
        )
        files = RunFiles(self.home.run_dir(run.id))
        files.create(loaded.path.read_text(), resolved)
        files.write_state(
            RunState(workflow_dir=str(loaded.directory), workflow_source=loaded.source)
        )
        store.insert(self.db, run)
        return run

    # --------------------------------------------------------------- executing

    def _load(self, run_id: str) -> tuple[Run, RunFiles, RunState, Workflow]:
        run = store.get(self.db, Run, run_id)
        if run is None:
            raise RunError(f"No run {run_id!r}")
        files = RunFiles(self.home.run_dir(run.id))
        state = files.read_state()
        definition = loader.parse_workflow(files.definition.read_text(), str(files.definition))
        return run, files, state, definition

    def _set_status(self, run: Run, state: RunState, files: RunFiles, status: RunStatus) -> None:
        check_transition(run.status, status)
        run.status = status
        state.status = status.value
        if status is RunStatus.RUNNING and run.started_at is None:
            run.started_at = utcnow()
        if status in (RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.ABORTED, RunStatus.PAUSED):
            run.ended_at = utcnow()
        store.update(self.db, run)
        files.write_state(state)

    def engines_used(self, definition: Workflow, run_engine: str | None = None) -> list[str]:
        """Engines a workflow's engine steps and hooks run on (called workflows use the
        run's engine, else the default, unless they say otherwise)."""
        meta = definition.workflow
        default = meta.engine or run_engine or self.config.defaults.engine
        names = {default}
        for _, step, _ in definition.iter_steps():
            if step.kind in ("command", "prompt"):
                names.add(getattr(step, "engine", None) or default)
        for hooks_list in definition.hooks.values():
            for hook in hooks_list:
                if hook.kind != "run":
                    names.add(hook.engine or default)
        resolved: set[str] = set()
        for name in names:
            try:
                resolved.add(self.engines.resolve_engine(name))
            except EngineError:
                resolved.add(name)  # an unresolved selection is handled by the step that needs it
        return sorted(resolved)

    def _install_engines(
        self, definition: Workflow, worktree: Path, run_engine: str | None = None
    ) -> None:
        """Make each engine's skills available in the run worktree, hidden from git."""
        for name in self.engines_used(definition, run_engine):
            if name == "auto":
                continue
            try:
                engine = self.engines.get(name)
            except EngineError:
                continue  # reported by the step that needs it
            try:
                engine.install(worktree, worktree=True)
            except GitError as exc:
                raise RunError(f"Could not install {name} files in {worktree}: {exc}") from exc

    def _spent(self, root_run_id: str) -> float:
        row = self.db.execute(
            f"""
            WITH RECURSIVE tree(id) AS (
                SELECT id FROM runs WHERE id = ?
                UNION ALL SELECT r.id FROM runs r JOIN tree t ON r.parent_run_id = t.id
            )
            SELECT
              (SELECT COALESCE(SUM(cost_usd), 0) FROM step_execs
               WHERE run_id IN (SELECT id FROM tree)
                 AND step_type IN {LEAF}),
              (SELECT COALESCE(SUM(h.cost_usd), 0)
               FROM hook_execs h LEFT JOIN step_execs s ON s.id = h.step_exec_id
               WHERE h.run_id IN (SELECT id FROM tree)
                 AND (s.id IS NULL OR s.status IN ('paused', 'running')
                      OR s.step_type NOT IN {LEAF}))
            """,
            (root_run_id,),
        ).fetchone()
        # Leaf rows already include their hooks once closed; count the rest separately.
        return float(row[0]) + float(row[1])

    async def execute(self, run_id: str, *, repo_lock: locks.Lock | None = None) -> Run:
        """Execute (or continue) a root run until it completes, pauses, fails or aborts."""
        run, files, state, definition = self._load(run_id)
        if run.parent_run_id is not None:
            raise RunError(f"{run_id} is a child run; resume its parent {run.parent_run_id}")
        if run.status not in (RunStatus.CREATED, RunStatus.PAUSED, RunStatus.FAILED):
            raise RunError(
                f"Run {run_id} is {run.status.value}; only created, paused or failed runs can run"
            )
        repo = store.get(self.db, Repo, run.repo_id)
        feature = store.get(self.db, Feature, run.feature_id) if run.feature_id else None
        repo_scope = definition.workflow.execution_scope == "repo"
        if repo is None or (feature is None and not repo_scope):
            raise RunError(f"Run {run_id} has no repo or feature record")
        if repo_lock is not None and (
            feature is not None or repo_lock.key != locks.repo_lock_key(repo.id)
        ):
            raise RunError(f"Run {run_id} cannot use the provided repo lock")
        lock = repo_lock or self._lock(run, repo, feature)
        lock.keep_alive()
        try:
            if feature is not None:
                worktree = ensure_feature_worktree(self.db, self.home, repo, feature)
            else:
                worktree = Path(repo.path)
            state.workdir = str(worktree)
            self._install_engines(definition, worktree, run.engine)
            run.abort_requested = False
            run.pause_requested = False  # a pause asked for while it wasn't executing
            state.error = None
            state.paused_at = None
            state.paused_by = None
            self._set_status(run, state, files, RunStatus.RUNNING)
            shared = Shared(
                root_run_id=run.id,
                run_limits=definition.workflow.limits.model_copy(
                    update={
                        "max_cost_usd": self.config.limits.run_cap(
                            definition.workflow.limits.max_cost_usd
                        )
                    }
                ),
                spent_usd=self._spent(run.id),
                call_stack=[definition.id],
            )
            rc = RunContext(self, run, definition, files, state, repo, feature, worktree, shared)
            if feature is not None:
                rc.emit(
                    "run_started",
                    workflow=definition.workflow.name,
                    feature=feature.name,
                    worktree=str(worktree),
                )
            else:
                rc.emit(
                    "run_started",
                    workflow=definition.workflow.name,
                    feature=None,
                    scope="repo",
                    worktree=str(worktree),
                )
            watcher = asyncio.create_task(self._watch_abort(run.id, shared))
            try:
                await self._drive(rc)
            finally:
                watcher.cancel()
                with suppress(asyncio.CancelledError):
                    await watcher
        finally:
            lock.release()
        return rc.run

    def _lock(self, run: Run, repo: Repo, feature: Feature | None) -> locks.Lock:
        """Take the run's feature lock, or its repo's lock for a repo-scoped run."""
        if feature is not None:
            key, busy = locks.feature_lock_key(feature.id), f"Feature {feature.name}"
        else:
            key, busy = locks.repo_lock_key(repo.id), f"Repo {repo.name}"
        try:
            return locks.acquire(self.db, key, run_id=run.id)
        except locks.LockHeld as exc:
            raise RunError(f"{busy} already has an active run ({exc.info.run_id})") from exc

    async def execute_child(
        self, parent: RunContext, child_id: str, *, parallel: int = 1
    ) -> Run:
        run, files, state, definition = self._load(child_id)
        if run.status is RunStatus.COMPLETED:
            return run
        if run.status is RunStatus.ABORTED:
            raise RunAborted(run.error or "child run aborted")
        state.error = None
        state.paused_at = None
        state.paused_by = None
        self._set_status(run, state, files, RunStatus.RUNNING)
        parent.shared.call_stack.append(definition.id)
        try:
            rc = RunContext(
                self,
                run,
                definition,
                files,
                state,
                parent.repo,
                parent.feature,
                parent.worktree,
                parent.shared,
            )
            rc.emit("run_started", parent_run_id=parent.run.id)
            await self._drive(rc, raise_on_stop=True, parallel=parallel)
        finally:
            parent.shared.call_stack.pop()
        return rc.run

    async def _drive(
        self, rc: RunContext, *, raise_on_stop: bool = False, parallel: int = 1
    ) -> None:
        run, state, files = rc.run, rc.state, rc.files
        scope = Scope(parallel=parallel)
        try:
            done = hooks.completed_keys(self.db, run.id, None)
            before = hooks.run_hooks(rc.definition, "before")
            error = await hooks.run_group(rc, before, None, scope, skip=done)
            if error is not None:
                raise RunHookFailed(error)
            await rc.run_steps(rc.definition.steps, scope)
            after = hooks.run_hooks(rc.definition, "after")
            error = await hooks.run_group(rc, after, None, scope, skip=done)
            if error is not None:
                raise RunHookFailed(error)
            outputs = {
                name: rc.render(spec.value, Scope()) for name, spec in rc.definition.outputs.items()
            }
            check_id = rc.definition.workflow.verification_check
            buggy = False
            if check_id is not None:
                check = rc.results[check_id]["output"]
                notes = rc.results.get("implement-remaining", {}).get("output") or {}
                try:
                    report = verification.build_verification_report(
                        check.get("stdout", ""), notes.get("text") or ""
                    )
                except ValueError as exc:
                    rc._forget(check_id)
                    raise StepFailed(check_id, str(exc)) from exc
                outputs["verification"] = report
                buggy = report["outcome"] == "buggy"
            run.outputs = outputs
            run.current_step_id = None
            state.current_step_id = None
            if self._commit_feature(rc, RunStatus.COMPLETED) and not buggy:
                self._merge_feature(rc)
            self._set_status(run, state, files, RunStatus.COMPLETED)
            rc.emit("run_finished", status="completed", outputs=outputs)
            self._notify(rc, "finished with unfinished verification" if buggy else "completed")
        except RunPaused as paused:
            run.error = paused.reason
            state.error = paused.reason
            # a person's pause is satisfied by any pause (a gate's included)
            run.pause_requested = False
            person = paused if isinstance(paused, PausedByPerson) else None
            state.paused_by = person.by if person else None
            self._commit_feature(rc, RunStatus.PAUSED)
            self._set_status(run, state, files, RunStatus.PAUSED)
            if person is not None:
                rc.emit(
                    "run_paused",
                    step_id=person.step_id,
                    reason=person.reason,
                    by=person.by,
                    at=person.key,
                )
            else:
                rc.emit("run_paused", step_id=paused.step_id, reason=paused.reason)
            self._notify(rc, self._waiting_for(rc, paused))
            if raise_on_stop:
                raise
        except RunAborted as aborted:
            run.error = aborted.reason
            state.error = aborted.reason
            self._commit_feature(rc, RunStatus.ABORTED)
            self._set_status(run, state, files, RunStatus.ABORTED)
            rc.emit("run_finished", status="aborted", reason=aborted.reason)
            if raise_on_stop:
                raise
        except (StepFailed, expressions.ExpressionError) as failed:
            stopped = rc.shared.stop_by
            run.error = f"stopped by {stopped}" if stopped is not None else str(failed)
            state.error = run.error
            self._commit_feature(rc, RunStatus.FAILED)
            self._set_status(run, state, files, RunStatus.FAILED)
            rc.emit("run_finished", status="failed", error=run.error)
            self._notify(rc, f"failed at {run.current_step_id or 'a step'}")

    def _notify(self, rc: RunContext, what: str) -> None:
        """A desktop notification for a root run that waits for a person or ends."""
        if rc.run.parent_run_id is not None:
            return  # the root run notifies for its called workflows
        notify.notify(f"{self.run_label(rc)} {what}", configured=self.config.notifications.enabled)

    @staticmethod
    def run_label(rc: RunContext) -> str:
        """A workflow on its repository, with the feature name when it has one."""
        feature = f" ({rc.feature.name})" if rc.feature is not None else ""
        return f"{rc.run.workflow_id} on {rc.repo.name}{feature}"

    def _waiting_for(self, rc: RunContext, paused: RunPaused) -> str:
        from stedra.tracking import views  # tracking reads the runner's files

        try:
            asked = views.waiting_questions(self.home, rc.run)
            if asked:
                return f"is waiting for your answers ({', '.join(q['id'] for q in asked)})"
            gate = views.waiting_gate(self.home, rc.run)
        except Exception:  # the notification falls back on the pause reason
            gate = None
        if gate and gate.get("message"):
            return f"is waiting at gate {gate['step_id']}: {gate['message']}"
        return f"is paused: {paused.reason}"

    def _commit_feature(self, rc: RunContext, status: RunStatus) -> bool:
        """A feature run that stops commits its worktree on the feature branch, so the work
        shows in the repo (``git diff main...<branch>``) and can be merged from there. A
        failure is recorded as an event and never changes the run's outcome. Returns
        whether the branch now holds the run's work."""
        if rc.feature is None or rc.run.parent_run_id is not None:
            return False
        try:
            self._commit_feature_branch(rc, status)
        except Exception as exc:  # never mask the run's own outcome
            rc.emit("feature_commit_failed", error=str(exc))
            return False
        return True

    def commit_feature_before_pull_request(self, rc: RunContext) -> str | None:
        """Commit a feature branch before publishing it; let errors fail the PR step."""
        if rc.feature is None:
            raise ValueError("a pull request requires a feature branch")
        try:
            return self._commit_feature_branch(rc, RunStatus.COMPLETED)
        except Exception as exc:
            rc.emit("feature_commit_failed", error=str(exc))
            raise

    @staticmethod
    def _commit_feature_branch(rc: RunContext, status: RunStatus) -> str | None:
        """Commit and record a feature branch; callers decide whether failures are fatal."""
        if rc.feature is None:
            return None
        if rc.run.parent_run_id is None:
            Runner._capture_review_scores(rc)
        state = "" if status is RunStatus.COMPLETED else f" ({status.value})"
        message = (
            f"{rc.feature.name}: {rc.definition.workflow.name}{state}\n\n"
            f"Run {rc.run.id} ({rc.definition.id})."
        )
        sha = commit_all(rc.worktree, message)
        if sha is not None:
            rc.emit("feature_committed", sha=sha, branch=rc.feature.branch)
        return sha

    @staticmethod
    def _capture_review_scores(rc: RunContext) -> None:
        """Snapshot scores only when this run's recorded changes include its review report."""
        if rc.feature is None:
            return
        try:
            report = features.feature_paths(rc.worktree, rc.feature.name).feature_dir / "review.md"
            relative_report = report.relative_to(rc.worktree).as_posix()
            from stedra.tracking import views

            changed = any(
                change.path == relative_report
                for execution in views.step_execs(rc.db, rc.run.id)
                for change in journal.read_changes(
                    RunFiles(rc.runner.home.run_dir(execution.run_id)), execution.id
                )
            )
            if not changed:
                return
            markdown = report.read_text() if report.is_file() else ""
            rc.files.write_review_scores(parse_review_scores(markdown))
        except (OSError, UnicodeError, ValueError) as exc:
            rc.emit("review_scores_capture_failed", error=str(exc))

    def _merge_feature(self, rc: RunContext) -> None:
        """A completed feature run fast-forwards the default branch to the feature branch
        (config ``features.merge``), so the work shows in the repo's own folder. When it
        can't, the reason is recorded and the run's outcome stays as it was."""
        if rc.feature is None or not self.config.features.merge:
            return
        pr_state = rc.results.get("pull-request", {}).get("output", {}).get("state")
        if pr_state in {"opened", "existing"}:
            return
        try:
            reason = merge_into_default(rc.repo, rc.feature.branch)
        except Exception as exc:  # never mask the run's own outcome
            reason = str(exc)
        if reason is None:
            rc.emit("feature_merged", branch=rc.feature.branch)
        else:
            rc.emit("feature_merge_pending", branch=rc.feature.branch, reason=reason)

    async def _watch_abort(self, run_id: str, shared: Shared) -> None:
        while not shared.abort_event.is_set():
            row = self.db.execute(
                "SELECT abort_requested FROM runs WHERE id = ?", (run_id,)
            ).fetchone()
            if row is not None and row[0]:
                shared.stop_by = self._stopped_by(run_id)
                shared.abort_event.set()
                return
            await asyncio.sleep(ABORT_POLL_SECONDS)

    def _stopped_by(self, run_id: str) -> str | None:
        """Who stopped the run, when its latest abort or stop request is a stop."""
        for event in reversed(RunFiles(self.home.run_dir(run_id)).read_events()):
            if event.get("type") == "abort_requested":
                return None
            if event.get("type") == "stop_requested":
                return str(event.get("by") or "unknown")
        return None

    # ------------------------------------------------------------ public verbs

    async def start(
        self,
        repo: Repo,
        workflow: loader.LoadedWorkflow | str,
        inputs: dict[str, Any] | None = None,
        *,
        feature: str | None = None,
    ) -> Run:
        run = self.create_run(repo, workflow, inputs, feature=feature)
        return await self.execute(run.id)

    async def resume(
        self,
        run_id: str,
        inputs: dict[str, Any] | None = None,
        *,
        choice: str | None = None,
    ) -> Run:
        """Continue a paused or failed run, optionally with new inputs or a gate choice."""
        self.prepare_resume(run_id, inputs, choice=choice)
        return await self.execute(run_id)

    def prepare_resume(
        self,
        run_id: str,
        inputs: dict[str, Any] | None = None,
        *,
        choice: str | None = None,
    ) -> Run:
        """Check a run can be resumed and record new inputs or a gate choice (no execution)."""
        run, files, state, definition = self._load(run_id)
        if run.parent_run_id is not None:
            raise RunError(f"{run_id} is a child run; resume its parent {run.parent_run_id}")
        if run.status not in (RunStatus.PAUSED, RunStatus.FAILED):
            raise RunError(
                f"Run {run_id} is {run.status.value}; only paused or failed runs can be resumed"
            )
        if choice is not None and (not state.paused_at or state.paused_by is not None):
            raise RunError(f"Run {run_id} is not waiting at a gate")
        if inputs:
            merged = {**run.inputs, **inputs}
            run.inputs = self.resolve_inputs(definition, merged, ask_missing=False)
            store.update(self.db, run)
            files.write_inputs(run.inputs)
        if choice is not None:
            target_files, target_state = self._deepest_paused(run_id, state)
            target_state.gate_choices[target_state.paused_at or ""] = choice
            target_files.write_state(target_state)
        return run

    def _deepest_paused(self, run_id: str, state: RunState) -> tuple[RunFiles, RunState]:
        """The run (this one or a child) whose gate is waiting."""
        files = RunFiles(self.home.run_dir(run_id))
        key = state.paused_at
        while key and key in state.children:
            child_files = RunFiles(self.home.run_dir(state.children[key]))
            child_state = child_files.read_state()
            if not child_state.paused_at:
                break
            files, state, key = child_files, child_state, child_state.paused_at
        return files, state

    def request_pause(self, run_id: str, by: str) -> Run:
        """A person pauses a run: a running one stops before its next step (a step that has
        started finishes first); a created one at once."""
        run, files, state, _ = self._load(run_id)
        if run.status is RunStatus.RUNNING:
            # only the flag: the runner writes the rest of this row as it goes
            self.db.execute("UPDATE runs SET pause_requested = 1 WHERE id = ?", (run.id,))
            run.pause_requested = True
            files.append_event({"type": "pause_requested", "run_id": run.id, "by": by})
            return run
        if run.status is RunStatus.CREATED:
            state.paused_by = by
            self._set_status(run, state, files, RunStatus.PAUSED)
            files.append_event({"type": "run_paused", "run_id": run.id, "by": by, "at": None})
            return run
        raise RunError(f"Run {run_id} is {run.status.value}; only a running run can be paused")

    def request_stop(self, run_id: str, by: str) -> Run:
        """A person stops a running run without discarding it: the engine turn in progress
        is interrupted and its step fails, as a crashed turn would (the run fails and a
        resume reruns that turn); between steps it pauses before the next one instead."""
        run, files, _, _ = self._load(run_id)
        if run.status is not RunStatus.RUNNING:
            raise RunError(f"Run {run_id} is {run.status.value}; only a running run can be stopped")
        # the events first: the abort watcher, on seeing the flag, reads them to tell a stop
        # from an abort (and the pause check reads who paused)
        files.append_event({"type": "pause_requested", "run_id": run.id, "by": by})
        files.append_event({"type": "stop_requested", "run_id": run.id, "by": by})
        # only the flags: the runner writes the rest of this row as it goes
        self.db.execute(
            "UPDATE runs SET abort_requested = 1, pause_requested = 1 WHERE id = ?", (run.id,)
        )
        run.abort_requested = run.pause_requested = True
        return run

    def request_abort(self, run_id: str) -> Run:
        """Abort a run: a running one stops between engine events; a paused or failed one
        at once (it can no longer be resumed)."""
        run, files, state, _ = self._load(run_id)
        if run.status is RunStatus.RUNNING:
            # the event first: once the watcher sees the flag, it must not read an earlier
            # stop as this request's meaning
            files.append_event({"type": "abort_requested", "run_id": run.id})
            run.abort_requested = True
            store.update(self.db, run)
            return run
        if run.status in (RunStatus.PAUSED, RunStatus.CREATED, RunStatus.FAILED):
            run.error = "aborted by request"
            state.error = run.error
            self._set_status(run, state, files, RunStatus.ABORTED)
            files.append_event({"type": "run_finished", "run_id": run.id, "status": "aborted"})
            return run
        raise RunError(f"Run {run_id} is {run.status.value}; nothing to abort")
