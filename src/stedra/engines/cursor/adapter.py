"""The Cursor engine.

Runs the Cursor CLI as a process (``cursor-agent -p --output-format stream-json``, prompt
on stdin) with Stedra's skills, in the run's worktree. Use it for one step, a workflow, or
every run::

    defaults:
      engine: cursor

How it differs from Claude Code, handled here:

- Cursor does not fill in a skill's ``$ARGUMENTS``, so a skill task is sent as the skill's
  own text with the arguments already in place. Skills are installed in ``.agents/skills``.
- A headless run cannot answer "may I run this?", so by default it runs with ``--force``
  (every tool allowed), trusts the worktree and approves its MCP servers. ``allowed_tools``
  is therefore already satisfied. Cursor has no per-run deny list, so a step that sets
  ``disallowed_tools`` fails instead of running without it; use ``permission_mode: rules``
  with the project's ``.cursor/cli.json`` for that.
- The reasoning effort travels with the model: ``model[effort=high]``.
- Cursor reports tokens but no cost, so dollar budgets and turn limits are not enforced.
"""

from __future__ import annotations

from pathlib import Path

from stedra.engines import cli_agent
from stedra.engines.base import EngineOptions, EngineRun, EngineTask, Transcript
from stedra.engines.cursor.mapping import PRODUCT, CursorMapper
from stedra.engines.discovery import query_native_models
from stedra.engines.registry import EngineError

BINARIES = ("cursor-agent", "agent")
# how each permission mode is asked for on the command line
PERMISSION_FLAGS: dict[str, list[str]] = {
    "force": ["--force"],  # every tool, unless the project's .cursor/cli.json denies it
    "auto-review": ["--auto-review"],  # Cursor's classifier runs what it judges safe
    "rules": [],  # only what the project's .cursor/cli.json allows
}

ENGINE_OPTIONS = {
    **cli_agent.COMPATIBLE_OPTIONS,
    "permission_mode": "permission mode: " + ", ".join(PERMISSION_FLAGS) + " (default force)",
    "allowed_tools": "tools allowed without asking (list); force mode already allows all",
    "disallowed_tools": "not supported by Cursor per run: deny tools in .cursor/cli.json",
    "sandbox": "Cursor's terminal sandbox: enabled or disabled (default: Cursor's setting)",
    "add_dirs": "extra workspace directories (list)",
    "approve_mcps": "approve the project's MCP servers without asking (default true)",
    "cli_path": "path to a specific cursor-agent executable",
    "stream_text": "stream the reply as it is written (true or false)",
}


def cli_path() -> str | None:
    """The Cursor CLI Stedra runs: ``cursor-agent`` on PATH, else ``agent``."""
    return cli_agent.which(*BINARIES)


def check() -> list[str]:
    return cli_agent.check_cli(
        cli_path(),
        engine="cursor",
        product="Cursor CLI",
        binary="cursor-agent",
        version_args=["--version"],
        auth_args=["status"],
        sign_in="run `cursor-agent login` or set CURSOR_API_KEY",
        signed_in=lambda proc: proc.returncode == 0 and "not logged in" not in proc.stdout.lower(),
        api_key_env=("CURSOR_API_KEY",),
    )


def model_for(model: str | None, effort: str | None) -> str | None:
    """Cursor takes the reasoning effort as a model parameter: ``model[effort=high]``."""
    if not model or not effort or "[" in model:
        return model
    return f"{model}[effort={effort}]"


def build_command(prompt: str, cwd: Path, options: EngineOptions) -> cli_agent.AgentCommand:
    extra = dict(options.engine_options)
    cli_agent.check_options("Cursor", extra, ENGINE_OPTIONS)
    if cli_agent.str_list(extra.get("disallowed_tools"), "disallowed_tools"):
        raise EngineError(
            "Cursor cannot deny tools for one run: remove disallowed_tools, or set"
            " permission_mode: rules and deny them in the project's .cursor/cli.json"
        )
    mode = cli_agent.choice(
        extra.get("permission_mode"), "permission_mode", tuple(PERMISSION_FLAGS), "force"
    )
    cli = extra.get("cli_path") or cli_path()
    if cli is None:
        raise EngineError("Cursor CLI is not installed (no `cursor-agent` on PATH)")
    argv = [
        str(cli),
        "--print",
        "--output-format=stream-json",
        "--trust",  # load the worktree's rules and skills; nobody is there to confirm
        *PERMISSION_FLAGS[mode],
    ]
    if extra.get("approve_mcps", True):
        argv.append("--approve-mcps")
    if extra.get("stream_text"):
        argv.append("--stream-partial-output")
    if "sandbox" in extra:
        argv.append(
            "--sandbox="
            + cli_agent.choice(extra["sandbox"], "sandbox", ("enabled", "disabled"), "enabled")
        )
    model = model_for(options.model, options.reasoning_effort)
    if model:
        argv.append(f"--model={model}")
    for directory in cli_agent.str_list(extra.get("add_dirs"), "add_dirs"):
        argv.append(f"--add-dir={directory}")
    if options.resume_session:
        argv.append(f"--resume={options.resume_session}")
    return cli_agent.AgentCommand(
        transport="cursor",
        argv=argv,
        cwd=cwd,
        stdin=prompt,
        env=dict(options.env),
        details={
            "permission_mode": mode,
            "model": model,
            "allowed_tools": cli_agent.str_list(extra.get("allowed_tools"), "allowed_tools"),
        },
    )


class CursorEngine:
    name = "cursor"
    resumes_sessions = True
    # drafting a work item promises attachment-only reads, which this CLI cannot enforce
    drafts_read_only = False

    def start(self, task: EngineTask, cwd: Path, options: EngineOptions) -> EngineRun:
        prompt = cli_agent.prompt_for(task, cwd)
        command = build_command(prompt, cwd, options)
        mapper = CursorMapper(stream_text=bool(options.engine_options.get("stream_text")))
        return cli_agent.AgentRun(
            prompt,
            command,
            mapper,
            Transcript(options.transcript),
            cli_agent.unenforced_limits(PRODUCT, options),
        )

    def install(self, path: Path, *, worktree: bool = False) -> list[Path]:
        return cli_agent.install(path, worktree=worktree)

    def check(self) -> list[str]:
        return check()

    def available_models(self) -> tuple[frozenset[str] | None, str | None]:
        return query_native_models(
            cli_path(),
            ("models",),
            engine="cursor",
            product="Cursor CLI",
        )
