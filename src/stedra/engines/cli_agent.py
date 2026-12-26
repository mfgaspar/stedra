"""What the coding-agent CLIs that print JSON lines share: Cursor, Codex and Antigravity.

Each of them is one process per task: stedra writes the prompt to its stdin (so the prompt
never touches argv), reads one JSON object per line from stdout, keeps every line in the
transcript exactly as printed, and maps it to engine events with the agent's own mapper.
Stopping signals the whole process group.

The agents differ in their argv and their wire format only. An adapter supplies those two
(:class:`AgentCommand` and an :class:`AgentMapper`); everything else is here, including
where their skills go (``.agents/skills``, which all three read) and how a skill task
becomes a prompt.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from collections import deque
from collections.abc import AsyncIterator, Callable
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

from stedra.core import procs
from stedra.core.child_env import child_env
from stedra.engines.base import (
    EngineEvent,
    EngineOptions,
    EngineResult,
    EngineTask,
    NoticeEvent,
    PlanEvent,
    PlanItem,
    Transcript,
    skill_file,
)
from stedra.engines.claude import install as _claude
from stedra.engines.registry import EngineError

STOP_TIMEOUT_SECONDS = 10.0
LINE_LIMIT_BYTES = 64 * 1024 * 1024  # one JSON line can hold a large tool result
STDERR_LINES = 20
OUTPUT_LIMIT = 20_000  # characters of one tool result kept in an event (the transcript has all)

SKILLS_DIR = Path(".agents") / "skills"
# where a skill may live, in the order stedra looks: the project, then the person
SKILL_DIRS = (".agents/skills", ".claude/skills")
PERSONAL_SKILL_DIRS = (".agents/skills",)
ARGUMENTS = "$ARGUMENTS"

# options the Grill and drafting pass to every engine; harmless for these agents
COMPATIBLE_OPTIONS = {
    "transport": "accepted for compatibility; these agents always run as a CLI process",
}


# ----------------------------------------------------------------------- skills


def install(path: Path, *, worktree: bool = False) -> list[Path]:
    """Put Stedra's skills in ``.agents/skills`` and its templates in ``.stedra``."""
    return _claude.install(path, worktree=worktree, skills_dir=SKILLS_DIR)


def skill_text(cwd: Path, name: str) -> str | None:
    """The instructions of an installed skill (its SKILL.md without the front matter)."""
    file = skill_file(cwd, SKILL_DIRS, PERSONAL_SKILL_DIRS, name)
    if file is None:
        return None
    text = file.read_text(encoding="utf-8")
    if text.startswith("---"):
        _, _, rest = text[3:].partition("\n---")
        text = rest.partition("\n")[2] if rest else text
    return text.strip()


def prompt_for(task: EngineTask, cwd: Path) -> str:
    """A skill task is sent as the skill's own instructions with its arguments filled in
    (none of these agents fills in ``$ARGUMENTS``). A skill stedra can't find is asked for
    by name, with what its arguments are."""
    if task.kind != "skill":
        return task.text
    args = task.args or ""
    body = skill_text(cwd, task.text)
    if body is None:
        # never a leading "/": some agents would take it as one of their own commands
        said = f"`{args}`" if args else "nothing (it was given no arguments)"
        return f"Run the `{task.text}` skill. Where that skill says `{ARGUMENTS}`, read {said}."
    if ARGUMENTS in body:
        body = body.replace(ARGUMENTS, args)
    elif args:
        body += f"\n\nARGUMENTS: {args}"
    return (
        f"Carry out the `{task.text}` skill, whose instructions follow. If they have you run"
        f" another skill, read its SKILL.md under `{SKILLS_DIR.as_posix()}`; `{ARGUMENTS}` in a"
        " skill stands for the arguments it is called with.\n\n" + body
    )


# ---------------------------------------------------------------------- options


def check_options(engine: str, extra: dict[str, Any], known: dict[str, str]) -> None:
    unknown = sorted(set(extra) - set(known))
    if unknown:
        raise EngineError(
            f"unknown {engine} engine_options: {', '.join(unknown)} ({', '.join(sorted(known))})"
        )


def str_list(value: Any, name: str) -> list[str]:
    """A list of strings; surrounding spaces and empty entries are dropped (so
    ``"{{ inputs.tools | split(',') }}"`` works with an empty or spaced input)."""
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return [v.strip() for v in value if v.strip()]
    raise EngineError(f"engine_options.{name} must be a list of strings")


def choice(value: Any, name: str, allowed: tuple[str, ...], default: str) -> str:
    if value is None:
        return default
    if value not in allowed:
        raise EngineError(f"engine_options.{name}: {value!r} (use {', '.join(allowed)})")
    return str(value)


def unenforced_limits(product: str, options: EngineOptions) -> list[NoticeEvent]:
    """Notices for limits the agent cannot keep: it reports no cost and has no turn cap."""
    notices = []
    if options.max_cost_usd is not None and not options.default_budget:
        notices.append(
            NoticeEvent(
                "limit",
                "Budget not enforced",
                f"{product} does not report cost, so the ${options.max_cost_usd:.2f} budget for"
                " this step cannot be enforced. Token counts are still recorded.",
                "warning",
            )
        )
    if options.max_turns is not None:
        notices.append(
            NoticeEvent(
                "limit",
                "Turn limit not enforced",
                f"{product} has no turn limit; max_turns {options.max_turns} does not apply.",
                "warning",
            )
        )
    return notices


# ------------------------------------------------------------------------ check


def check_cli(
    cli: str | None,
    *,
    engine: str,
    product: str,
    binary: str,
    version_args: list[str] | None,
    auth_args: list[str],
    sign_in: str,
    signed_in: Callable[[subprocess.CompletedProcess[str]], bool] | None = None,
    api_key_env: tuple[str, ...] = (),
) -> list[str]:
    """Problems that stop Stedra from running an agent CLI (empty when ready)."""
    if cli is None:
        return [f"{product} is not installed (no `{binary}` on PATH)"]

    def run(args: list[str]) -> subprocess.CompletedProcess[str] | str:
        try:
            return subprocess.run(
                [cli, *args],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
                env=child_env(engine),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return f"cannot run {cli}: {exc}"

    if version_args is not None:
        proc = run(version_args)
        if isinstance(proc, str):
            return [proc]
        if proc.returncode != 0:
            said = (proc.stderr or proc.stdout).strip()
            return [f"`{binary} {' '.join(version_args)}` failed: {said}"]
    if any(os.environ.get(name) for name in api_key_env):
        return []
    status = run(auth_args)
    if isinstance(status, str):
        return [status]
    ok = signed_in(status) if signed_in else status.returncode == 0
    if not ok:
        return [f"{product} is not signed in: {sign_in}"]
    return []


def which(*names: str) -> str | None:
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


# ------------------------------------------------------------------------ plans


def plan(items: list[tuple[str, str]]) -> PlanEvent | None:
    """A PlanEvent from (text, status) pairs; unknown statuses count as pending."""
    statuses: dict[str, Literal["in_progress", "completed"]] = {
        "in_progress": "in_progress",
        "completed": "completed",
    }
    found = [
        PlanItem(text.strip(), statuses.get(status, "pending"))
        for text, status in items
        if isinstance(text, str) and text.strip()
    ]
    return PlanEvent(tuple(found)) if found else None


def clip(text: str, limit: int = OUTPUT_LIMIT) -> str:
    return text if len(text) <= limit else text[:limit] + f"\n… ({len(text) - limit} more)"


def as_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, default=str)


# ---------------------------------------------------------------------- process


class AgentMapper(Protocol):
    """Turns one agent's JSON lines into engine events, and says how the run ended."""

    errors: list[str]

    def map_json(self, line: dict[str, Any]) -> list[EngineEvent]: ...

    def finish(self, exit_code: int, stderr: list[str]) -> EngineResult:
        """The result once the process has exited (it was not stopped)."""
        ...

    def unfinished(self, status: str, error: str | None) -> EngineResult:
        """The result when the run was stopped, or broke before it could report one."""
        ...


@dataclass(frozen=True)
class AgentCommand:
    """One agent process: what to run, where, and what to send it."""

    transport: str  # the engine's name, recorded in the transcript
    argv: list[str]
    cwd: Path
    stdin: str
    env: dict[str, str] = field(default_factory=dict)
    # recorded in the transcript's first line (the prompt, the argv and the cwd always are)
    details: dict[str, Any] = field(default_factory=dict)


def result_entry(result: EngineResult) -> dict[str, Any]:
    """The transcript's last line: how the run ended, in Stedra's terms."""
    return {
        "type": "stedra_result",
        "status": result.status,
        "turns": result.usage.turns,
        "cost_usd": result.usage.cost_usd,
        "duration_ms": result.duration_ms,
        "error": result.error,
        "session_id": result.session_id,
    }


class AgentRun:
    """One agent process for one task. ``prompt`` is what was asked (for the transcript);
    ``command.stdin`` is what is written to the process, which may wrap it."""

    def __init__(
        self,
        prompt: str,
        command: AgentCommand,
        mapper: AgentMapper,
        transcript: Transcript | None = None,
        notices: list[NoticeEvent] | None = None,
    ) -> None:
        self.prompt = prompt
        self.command = command
        self.mapper = mapper
        self.transcript = transcript or Transcript(None)
        self.notices = list(notices or [])
        self._proc: asyncio.subprocess.Process | None = None
        self._stderr: deque[str] = deque(maxlen=STDERR_LINES)
        self._result: EngineResult | None = None
        self._stopped = False

    @property
    def argv(self) -> list[str]:
        return self.command.argv

    @property
    def result(self) -> EngineResult:
        if self._result is not None:
            return self._result
        status = "stopped" if self._stopped else "failed"
        return self.mapper.unfinished(status, None if self._stopped else "no result reported")

    def _task_entry(self) -> dict[str, Any]:
        return {
            "type": "stedra_task",
            "transport": self.command.transport,
            "prompt": self.prompt,
            "cwd": str(self.command.cwd),
            **self.command.details,
            "argv": self.command.argv,
        }

    async def events(self) -> AsyncIterator[EngineEvent]:
        command = self.command
        try:
            proc = await asyncio.create_subprocess_exec(
                *command.argv,
                cwd=str(command.cwd),
                env={
                    **child_env(command.transport),
                    **{k: str(v) for k, v in command.env.items()},
                },
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=LINE_LIMIT_BYTES,
                **procs.group_kwargs(),  # stop() signals the whole process group
            )
        except OSError as exc:
            self._result = self.mapper.unfinished(
                "failed", f"cannot start {command.argv[0]}: {exc}"
            )
            return
        self._proc = proc
        self.transcript.write(self._task_entry())
        for notice in self.notices:
            yield notice
        assert proc.stdin and proc.stdout and proc.stderr
        stderr = asyncio.create_task(self._drain(proc.stderr))
        try:
            with suppress(BrokenPipeError, ConnectionResetError):
                proc.stdin.write(command.stdin.encode())
                await proc.stdin.drain()
                proc.stdin.close()
            async for raw in proc.stdout:
                line = raw.strip()
                if not line:
                    continue
                self.transcript.write_raw(line.decode(errors="replace"))  # exactly as printed
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    self._stderr.append(line.decode(errors="replace"))
                    continue
                if isinstance(data, dict):
                    for event in self.mapper.map_json(data):
                        yield event
            code = await proc.wait()
            await stderr
            if not self._stopped:
                self._result = self.mapper.finish(code, list(self._stderr))
        finally:
            await self._terminate()
            stderr.cancel()
            if self._stderr:
                self.transcript.write({"type": "stedra_stderr", "lines": list(self._stderr)})
            self.transcript.write(result_entry(self.result))

    async def stop(self) -> None:
        self._stopped = True
        await self._terminate()

    async def _terminate(self) -> None:
        proc = self._proc
        if proc is not None:
            await procs.stop_tree(proc, STOP_TIMEOUT_SECONDS)

    async def _drain(self, stream: asyncio.StreamReader) -> None:
        async for raw in stream:
            text = raw.decode(errors="replace").rstrip()
            if text:
                self._stderr.append(text)


def failure(product: str, code: int, errors: list[str], stderr: list[str]) -> str:
    """Why an agent run failed, in its own words where it gave any."""
    said = "\n".join([*errors, *stderr]).strip()
    return said or f"{product} exited with code {code}"
