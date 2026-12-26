"""``command`` and ``prompt`` steps: run the engine and record what it does."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from stedra.core.child_env import child_env
from stedra.core.models import Metrics, StepExec
from stedra.engines.base import (
    EngineOptions,
    EngineTask,
    Usage,
    UsageEvent,
    with_stall_notices,
)
from stedra.runner.context import Scope
from stedra.runner.errors import LimitExceeded
from stedra.runner.steps.base import Outcome
from stedra.runner.test_report_adapters import create_test_report_session
from stedra.workflows.schema import CommandStep, EngineSettings, Limits, PromptStep

if TYPE_CHECKING:
    from stedra.runner.runner import RunContext


@dataclass
class EngineOutcome:
    ok: bool
    error: str | None
    final_text: str | None
    session_id: str | None


async def run_engine(
    rc: RunContext,
    task: EngineTask,
    settings_from: EngineSettings,
    limits: Limits,
    record: Metrics,
    *,
    step_exec_id: str | None,
    hook_exec_id: str | None = None,
    env: dict[str, str] | None = None,
    scope: Scope | None = None,
    resume_session: str | None = None,
) -> EngineOutcome:
    """Run one engine task, streaming its events into the trace and usage into ``record``."""
    settings = rc.engine_settings(settings_from, scope)
    engine = rc.runner.engines.get(settings.engine)
    exec_id = hook_exec_id or step_exec_id or rc.run.id
    share = rc.shared.reserve(exec_id, scope.parallel if scope else 1)
    caps = [b for b in (limits.max_cost_usd, share) if b is not None]
    report_env: dict[str, str] = {}
    if step_exec_id:
        tempdir = tempfile.TemporaryDirectory(prefix="stedra-test-report-")
        report_session = create_test_report_session(
            None,
            report_dir=Path(tempdir.name),
            env={**child_env(settings.engine), **rc.env(), **(env or {})},
        )
        if report_session:
            rc.register_test_report_session(step_exec_id, report_session, tempdir)
            report_env = report_session.env
        else:
            tempdir.cleanup()
    options = EngineOptions(
        model=settings.model,
        reasoning_effort=settings.reasoning_effort,
        max_turns=limits.max_turns,
        max_cost_usd=min(caps) if caps else None,
        default_budget=limits.max_cost_usd is None
        and rc.definition.workflow.limits.max_cost_usd is None,
        engine_options=settings.engine_options,
        env={**rc.env(), **(env or {}), **report_env},
        transcript=rc.files.transcript(hook_exec_id or step_exec_id or "run"),
        resume_session=resume_session,
    )
    record.engine = settings.engine
    record.model = settings.model
    rc.emit(
        "engine_started",
        exec_id=step_exec_id,
        hook_exec_id=hook_exec_id,
        task=task.label,
        engine=settings.engine,
        model=settings.model,
    )
    run = engine.start(task, rc.worktree, options)
    usage = Usage()
    limit_error: str | None = None
    try:
        async for event in with_stall_notices(run.events()):
            rc.record_engine_event(step_exec_id, hook_exec_id, event)
            if isinstance(event, UsageEvent):
                usage = event.usage
                apply_usage(record, usage)
                rc.check_limits(limits, usage, share)
    except LimitExceeded as exc:
        limit_error = str(exc)
        await run.stop()
    except BaseException:
        await run.stop()
        raise
    result = run.result
    if result.usage.cost_usd >= usage.cost_usd:
        usage = result.usage
    apply_usage(record, usage)
    rc.shared.finish(exec_id, usage.cost_usd)
    record.session_id = result.session_id
    record.model = result.model or record.model
    if limit_error:
        return EngineOutcome(False, limit_error, None, result.session_id)
    if result.status == "completed":
        return EngineOutcome(True, None, result.final_text, result.session_id)
    return EngineOutcome(False, result.error or result.status, None, result.session_id)


NOTES_HEADING = (
    "Notes from the team (given while the run waited for answers: context for the open"
    " questions, never an answer to one):"
)


def with_notes(args: str | None, notes: list[dict[str, Any]]) -> str | None:
    """A skill's arguments followed by the notes people gave since its run's last engine
    step, one line each with who gave it."""
    if not notes:
        return args
    lines = "\n".join(f"- {note.get('by') or 'Someone'}: {note['text']}" for note in notes)
    return f"{args or ''}\n\n{NOTES_HEADING}\n{lines}".lstrip()


async def execute(
    rc: RunContext, step: CommandStep | PromptStep, row: StepExec, scope: Scope
) -> Outcome:
    given = len(rc.state.notes)
    if isinstance(step, CommandStep):
        # an empty optional input leaves stray spaces (``"{{ inputs.sources }} draft"``)
        args = (rc.render_text(step.input.args, scope).strip() or None) if step.input.args else None
        args = with_notes(args, rc.state.notes[rc.state.notes_given : given])
        task = EngineTask.skill(step.command, args)
    else:
        task = EngineTask.prompt(rc.render_text(step.prompt, scope))
    result = await run_engine(rc, task, step, step.limits, row, step_exec_id=row.id, scope=scope)
    if result.ok:
        if isinstance(step, CommandStep) and rc.state.notes_given < given:
            rc.state.notes_given = given  # a failed turn gets them again when it reruns
            rc.save_state()
        return Outcome.ok(text=result.final_text, session_id=result.session_id)
    return Outcome.failed(result.error or "failed", session_id=result.session_id)


def apply_usage(record: Metrics, usage: Usage) -> None:
    record.input_tokens = usage.input_tokens
    record.output_tokens = usage.output_tokens
    record.cache_read_tokens = usage.cache_read_tokens
    record.cache_write_tokens = usage.cache_write_tokens
    record.cost_usd = usage.cost_usd
    record.turns = usage.turns
