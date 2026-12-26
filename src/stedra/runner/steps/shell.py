"""``shell`` steps: run a command in the feature worktree."""

from __future__ import annotations

import asyncio
import json
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import TYPE_CHECKING

from stedra.core import procs
from stedra.core.child_env import child_env
from stedra.core.models import StepExec
from stedra.runner.context import Scope
from stedra.runner.steps.base import Outcome
from stedra.runner.test_report_adapters import create_test_report_session
from stedra.runner.test_reports import build_test_report, is_reportable_command
from stedra.workflows.schema import ShellStep

if TYPE_CHECKING:
    from stedra.runner.runner import RunContext


MAX_OUTPUT_BYTES = 10 * 1024 * 1024  # of each stream held in memory, whatever a step captures


def _truncate(data: bytes, limit: int) -> str:
    text = data[:limit].decode(errors="replace")
    return text + ("\n[truncated]" if len(data) > limit else "")


async def run_shell(
    rc: RunContext, command: str, env: dict[str, str], *, limit: int = MAX_OUTPUT_BYTES
) -> tuple[int, bytes, bytes]:
    """Run ``command`` in the worktree; kill its process group if cancelled. Output past
    ``limit`` bytes per stream is dropped (at most ``limit + 1`` are returned)."""
    proc = await procs.start_shell(
        command,
        cwd=rc.worktree,
        env={**child_env(), **rc.env(), **env},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        **procs.group_kwargs(),
    )
    try:
        out, err = await procs.communicate_capped(proc, limit)
    except BaseException:
        procs.signal_tree(proc.pid, force=True)
        with suppress(Exception):
            await proc.wait()
        raise
    return proc.returncode or 0, out, err


async def execute(rc: RunContext, step: ShellStep, row: StepExec, scope: Scope) -> Outcome:
    command = step.run if step.strict else rc.render_text(step.run, scope)
    env = {key: rc.render_text(value, scope) for key, value in step.env.items()}
    rc.record_action(row.id, None, kind="tool_call", tool_name="shell", input_summary=command)
    effective_env = {**child_env(), **rc.env(), **env}
    with tempfile.TemporaryDirectory(prefix="stedra-test-report-") as report_path:
        report_session = create_test_report_session(
            command,
            report_dir=Path(report_path),
            env=effective_env,
        )
        command_env = {**env, **(report_session.env if report_session else {})}
        limit = (
            MAX_OUTPUT_BYTES
            if step.output_format == "json"
            else min(step.capture_max_bytes, MAX_OUTPUT_BYTES)
        )
        code, out, err = await run_shell(rc, command, command_env, limit=limit)
        reports = (
            report_session.collect(
                rc.run.id,
                row.step_id,
                "failed" if code != 0 else "passed",
            )
            if report_session
            else []
        )
    output: dict[str, object] = {"exit_code": code}
    if reports:
        output["test_reports"] = reports
    if step.capture:
        output["stdout"] = _truncate(out, min(step.capture_max_bytes, MAX_OUTPUT_BYTES))
        output["stderr"] = _truncate(err, min(step.capture_max_bytes, MAX_OUTPUT_BYTES))
    report_output = "\n".join(
        value
        for value in (
            str(output.get("stdout", "")),
            str(output.get("stderr", "")),
        )
        if value
    )
    report = (
        build_test_report(
            command,
            report_output,
            report_id=row.id,
            step_id=row.step_id,
            process_status="failed" if code != 0 else "passed",
            run_id=rc.run.id,
        )
        if not reports and is_reportable_command(command)
        else None
    )
    if report:
        output["test_reports"] = [report]
    rc.record_action(
        row.id,
        None,
        kind="tool_result",
        tool_name="shell",
        result_summary=f"exit {code}\n{_truncate(out + err, 500)}",
        is_error=code != 0,
    )
    if step.output_format == "json" and code == 0:
        if len(out) > MAX_OUTPUT_BYTES:
            return Outcome.failed(f"JSON output exceeds {MAX_OUTPUT_BYTES} bytes", **output)
        try:
            output["data"] = json.loads(out.decode() or "null")
        except json.JSONDecodeError as exc:
            return Outcome.failed(f"output is not valid JSON: {exc}", **output)
    if code != 0:
        return Outcome.failed(f"exit code {code}", **output)
    return Outcome.ok(**output)
