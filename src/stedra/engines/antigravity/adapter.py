"""The Google Antigravity engine.

Runs the Antigravity CLI as a process (``agy --input-format stream-json --output-format
stream-json``, the prompt as one ``user`` line on stdin) with Stedra's skills, in the run's
worktree. Use it for one step, a workflow, or every run::

    defaults:
      engine: antigravity

How it differs from Claude Code, handled here:

- A skill task is sent as the skill's own text with its arguments in place, and slash
  commands are turned off so text in a prompt is never run as one. Skills are installed in
  ``.agents/skills``.
- A headless run cannot answer "may I run this?", so by default every tool call is approved
  (``--dangerously-skip-permissions``) with the terminal inside Antigravity's sandbox. Tool
  rules go to Antigravity for this run only (``--settings``): ``allowed_tools`` and
  ``disallowed_tools`` in Claude Code's form are translated, ``Bash(npm test)`` becoming
  ``command(npm test)``; Antigravity applies deny rules in every mode.
- Antigravity reports tokens but no cost, so dollar budgets and turn limits are not
  enforced. ``timeout`` stops a run that goes on too long.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from stedra.engines import cli_agent
from stedra.engines.antigravity.mapping import PRODUCT, AntigravityMapper
from stedra.engines.base import EngineOptions, EngineRun, EngineTask, Transcript
from stedra.engines.discovery import query_native_models
from stedra.engines.registry import EngineError

# Stedra's skills locate features through the sted CLI; headless runs can't ask
ALWAYS_ALLOWED = ["command(sted)"]
EFFORTS = ("low", "medium", "high", "xhigh", "max")
PERMISSION_MODES: dict[str, list[str]] = {
    "skip": ["--dangerously-skip-permissions"],  # approve every tool call (deny rules hold)
    "sandbox": ["--dangerously-skip-permissions", "--sandbox"],  # and sandbox the terminal
    "rules": [],  # the person's settings decide; what needs approval is refused
}
DEFAULT_PERMISSION_MODE = "sandbox"

ENGINE_OPTIONS = {
    **cli_agent.COMPATIBLE_OPTIONS,
    "permission_mode": "permission mode: "
    + ", ".join(PERMISSION_MODES)
    + f" (default {DEFAULT_PERMISSION_MODE})",
    "allowed_tools": "tools allowed without asking (list)",
    "disallowed_tools": "tools never allowed (list)",
    "add_dirs": "extra workspace directories (list)",
    "agent": "a named Antigravity agent to run (see `agy agents`)",
    "model_provider": "Antigravity's modelProvider for this run: gemini uses GEMINI_API_KEY",
    "timeout": "stop the run after this long, e.g. 30m (Antigravity's --print-timeout)",
    "cli_path": "path to a specific agy executable",
    "stream_text": "stream the reply as it is written (true or false)",
}

# Claude Code tool names and the Antigravity permission action that covers each
_RULE = re.compile(r"(\w+)(?:\((.*)\))?", re.DOTALL)
_ACTIONS = {
    "Bash": "command",
    "Write": "write_file",
    "Edit": "write_file",
    "MultiEdit": "write_file",
    "NotebookEdit": "write_file",
    "Read": "read_file",
    "WebFetch": "read_url",
}
_ARGUMENT_WILDCARD = re.compile(r"(:\*|\s\*)$")  # Bash(npm:*) / Bash(npm *) → command(npm)


def tool_rule(rule: str) -> str:
    """A tool rule in Antigravity's form: ``Bash(npm test)`` becomes ``command(npm test)``.
    Rules already in Antigravity's form, and ones with no counterpart, pass through."""
    match = _RULE.fullmatch(rule)
    action = _ACTIONS.get(match.group(1)) if match else None
    if match is None or action is None:
        return rule
    target = match.group(2)
    if not target:
        return f"{action}(*)"
    if action == "command":
        target = _ARGUMENT_WILDCARD.sub("", target).strip() or "*"
    return f"{action}({target})"


def cli_path() -> str | None:
    return cli_agent.which("agy")


def check() -> list[str]:
    return cli_agent.check_cli(
        cli_path(),
        engine="antigravity",
        product="Antigravity CLI",
        binary="agy",
        version_args=["--version"],
        auth_args=["login", "--status"],
        sign_in="run `agy login` once in a terminal, or set GEMINI_API_KEY or AGY_ADC_AUTH",
        api_key_env=("GEMINI_API_KEY", "AGY_ADC_AUTH"),
    )


def settings_for(allowed: list[str], denied: list[str]) -> dict[str, Any]:
    permissions: dict[str, list[str]] = {}
    if allowed:
        permissions["allow"] = list(dict.fromkeys(tool_rule(r) for r in allowed))
    if denied:
        permissions["deny"] = list(dict.fromkeys(tool_rule(r) for r in denied))
    return {"permissions": permissions} if permissions else {}


def user_line(prompt: str) -> str:
    """The prompt as Antigravity's stream-json input: one ``user`` event, then end of input
    (which ends the session after its reply)."""
    return json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"


def build_command(prompt: str, cwd: Path, options: EngineOptions) -> cli_agent.AgentCommand:
    extra = dict(options.engine_options)
    cli_agent.check_options("Antigravity", extra, ENGINE_OPTIONS)
    mode = cli_agent.choice(
        extra.get("permission_mode"),
        "permission_mode",
        tuple(PERMISSION_MODES),
        DEFAULT_PERMISSION_MODE,
    )
    effort = options.reasoning_effort
    if effort is not None and effort not in EFFORTS:
        raise EngineError(f"reasoning_effort {effort!r} is not one of {', '.join(EFFORTS)}")
    cli = extra.get("cli_path") or cli_path()
    if cli is None:
        raise EngineError("Antigravity CLI is not installed (no `agy` on PATH)")
    allowed = cli_agent.str_list(extra.get("allowed_tools"), "allowed_tools")
    denied = cli_agent.str_list(extra.get("disallowed_tools"), "disallowed_tools")
    argv = [
        str(cli),
        "--input-format=stream-json",
        "--output-format=stream-json",
        "--disable-slash-commands",
        *PERMISSION_MODES[mode],
    ]
    if mode == "rules":
        allowed = [*ALWAYS_ALLOWED, *allowed]
    settings: dict[str, Any] = settings_for(allowed, denied)
    provider = extra.get("model_provider")
    if provider is not None:
        if not isinstance(provider, str) or not provider:
            raise EngineError("model_provider must be a provider name, e.g. gemini")
        settings["modelProvider"] = provider
    if settings:
        argv.append("--settings=" + json.dumps(settings, separators=(",", ":")))
    if options.model:
        argv.append(f"--model={options.model}")
    if effort:
        argv.append(f"--effort={effort}")
    if extra.get("agent"):
        argv.append(f"--agent={extra['agent']}")
    if extra.get("timeout"):
        argv.append(f"--print-timeout={extra['timeout']}")
    for directory in cli_agent.str_list(extra.get("add_dirs"), "add_dirs"):
        argv.append(f"--add-dir={directory}")
    if options.resume_session:
        argv.append(f"--conversation={options.resume_session}")
    return cli_agent.AgentCommand(
        transport="antigravity",
        argv=argv,
        cwd=cwd,
        stdin=user_line(prompt),
        env=dict(options.env),
        details={
            "permission_mode": mode,
            "model": options.model,
            "allowed_tools": settings.get("permissions", {}).get("allow", []),
            "disallowed_tools": settings.get("permissions", {}).get("deny", []),
        },
    )


class AntigravityEngine:
    name = "antigravity"
    resumes_sessions = True
    # drafting a work item promises attachment-only reads, which this CLI cannot enforce
    drafts_read_only = False

    def start(self, task: EngineTask, cwd: Path, options: EngineOptions) -> EngineRun:
        prompt = cli_agent.prompt_for(task, cwd)
        command = build_command(prompt, cwd, options)
        mapper = AntigravityMapper(
            stream_text=bool(options.engine_options.get("stream_text")), model=options.model
        )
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
            ("models", "--output-format", "json"),
            engine="antigravity",
            product="Antigravity CLI",
            json_output=True,
        )
