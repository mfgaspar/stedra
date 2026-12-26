"""The OpenAI Codex engine.

Runs the Codex CLI as a process (``codex exec --json -``, prompt on stdin) with Stedra's
skills, in the run's worktree. Use it for one step, a workflow, or every run::

    defaults:
      engine: codex

How it differs from Claude Code, handled here:

- Codex does not fill in a skill's ``$ARGUMENTS``, so a skill task is sent as the skill's
  own text with the arguments already in place. Skills are installed in ``.agents/skills``.
- Codex runs in its own sandbox instead of asking per tool. By default a step may write the
  worktree and the Stedra home (the skills call the ``sted`` CLI, which keeps its state
  there) and use the network, as the other engines can. ``sandbox`` and ``network_access``
  change that. ``allowed_tools`` is already satisfied; Codex has no per-tool deny list, so
  a step that sets ``disallowed_tools`` fails instead of running without it.
- Codex reports tokens but no cost, so dollar budgets and turn limits are not enforced.
"""

from __future__ import annotations

import json
from pathlib import Path

from stedra.core.home import home_root
from stedra.engines import cli_agent
from stedra.engines.base import EngineOptions, EngineRun, EngineTask, Transcript
from stedra.engines.codex.mapping import PRODUCT, CodexMapper
from stedra.engines.registry import EngineError

SANDBOXES = ("workspace-write", "read-only", "danger-full-access", "bypass")
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")

ENGINE_OPTIONS = {
    **cli_agent.COMPATIBLE_OPTIONS,
    "sandbox": (
        "Codex's sandbox: "
        + ", ".join(SANDBOXES)
        + " (default workspace-write; bypass turns the sandbox and approvals off)"
    ),
    "network_access": "allow the network in the workspace-write sandbox (default true)",
    "allowed_tools": "tools allowed without asking (list); the sandbox already allows them",
    "disallowed_tools": "not supported by Codex: use the sandbox to restrict a step",
    "add_dirs": "extra writable directories (list)",
    "profile": "a profile from the Codex config to use",
    "config": "extra Codex config overrides, key to value (mapping)",
    "cli_path": "path to a specific codex executable",
    "stream_text": "accepted for compatibility; Codex sends whole messages",
}


def cli_path() -> str | None:
    return cli_agent.which("codex")


def check() -> list[str]:
    return cli_agent.check_cli(
        cli_path(),
        engine="codex",
        product="Codex CLI",
        binary="codex",
        version_args=["--version"],
        auth_args=["login", "status"],
        sign_in="run `codex login` or set CODEX_API_KEY",
        api_key_env=("CODEX_API_KEY",),
    )


def _toml(value: object) -> str:
    """A ``-c key=value`` value: Codex parses it as TOML (JSON strings, numbers and
    booleans are valid TOML)."""
    return json.dumps(value)


def build_command(prompt: str, cwd: Path, options: EngineOptions) -> cli_agent.AgentCommand:
    extra = dict(options.engine_options)
    cli_agent.check_options("Codex", extra, ENGINE_OPTIONS)
    if cli_agent.str_list(extra.get("disallowed_tools"), "disallowed_tools"):
        raise EngineError(
            "Codex cannot deny single tools: remove disallowed_tools, or restrict the step"
            " with engine_options.sandbox (read-only)"
        )
    sandbox = cli_agent.choice(extra.get("sandbox"), "sandbox", SANDBOXES, "workspace-write")
    effort = options.reasoning_effort
    if effort is not None and effort not in EFFORTS:
        raise EngineError(f"reasoning_effort {effort!r} is not one of {', '.join(EFFORTS)}")
    cli = extra.get("cli_path") or cli_path()
    if cli is None:
        raise EngineError("Codex CLI is not installed (no `codex` on PATH)")
    argv = [
        str(cli),
        "exec",
        "--json",
        "--skip-git-repo-check",
        f"--cd={cwd}",
    ]
    if sandbox == "bypass":
        argv.append("--dangerously-bypass-approvals-and-sandbox")
    else:
        argv.append(f"--sandbox={sandbox}")
    overrides: dict[str, object] = {}
    if sandbox == "workspace-write":
        overrides["sandbox_workspace_write.network_access"] = bool(
            extra.get("network_access", True)
        )
    if effort:
        overrides["model_reasoning_effort"] = effort
    config = extra.get("config") or {}
    if not isinstance(config, dict):
        raise EngineError("engine_options.config must be a mapping of Codex config keys")
    overrides.update({str(k): v for k, v in config.items()})
    for key, value in overrides.items():
        argv.append(f"--config={key}={_toml(value)}")
    if options.model:
        argv.append(f"--model={options.model}")
    if extra.get("profile"):
        argv.append(f"--profile={extra['profile']}")
    writable = [] if sandbox == "read-only" else [str(home_root())]
    for directory in [*writable, *cli_agent.str_list(extra.get("add_dirs"), "add_dirs")]:
        argv.append(f"--add-dir={directory}")
    if options.resume_session:
        argv += ["resume", options.resume_session]
    argv.append("-")  # the prompt comes on stdin
    return cli_agent.AgentCommand(
        transport="codex",
        argv=argv,
        cwd=cwd,
        stdin=prompt,
        env=dict(options.env),
        details={
            "permission_mode": sandbox,
            "model": options.model,
            "allowed_tools": cli_agent.str_list(extra.get("allowed_tools"), "allowed_tools"),
        },
    )


class CodexEngine:
    name = "codex"
    resumes_sessions = True
    # drafting a work item promises attachment-only reads, which this CLI cannot enforce
    drafts_read_only = False

    def start(self, task: EngineTask, cwd: Path, options: EngineOptions) -> EngineRun:
        prompt = cli_agent.prompt_for(task, cwd)
        command = build_command(prompt, cwd, options)
        return cli_agent.AgentRun(
            prompt,
            command,
            CodexMapper(model=options.model),
            Transcript(options.transcript),
            cli_agent.unenforced_limits(PRODUCT, options),
        )

    def install(self, path: Path, *, worktree: bool = False) -> list[Path]:
        return cli_agent.install(path, worktree=worktree)

    def check(self) -> list[str]:
        return check()

    def available_models(self) -> tuple[frozenset[str] | None, str | None]:
        return (
            None,
            "Codex CLI has no authoritative non-interactive model-list command",
        )
