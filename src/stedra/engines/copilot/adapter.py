"""The GitHub Copilot engine.

Runs the Copilot CLI as a process (``copilot --output-format=json``, prompt on stdin) with
the same skills, in the same worktree, as the Claude Code engine. Use it for one step, a
workflow, or every run::

    defaults:
      engine: copilot

Three things differ from Claude Code and are handled here:

- Copilot does not fill in a skill's ``$ARGUMENTS``, so a skill task is sent as the skill's
  own text with the arguments already in place.
- Copilot budgets in AI credits; ``max_cost_usd`` becomes ``--max-ai-credits`` at one cent a
  credit, and costs come back the same way.
- Tool rules are written ``shell(npm test)``, not ``Bash(npm test)``; rules in Claude Code's
  form are translated, so the same workflow runs on either engine.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from stedra.engines.base import EngineOptions, EngineRun, EngineTask, Transcript, skill_file
from stedra.engines.copilot import install as installer
from stedra.engines.copilot.cli import (
    DEFAULT_PERMISSION_MODE,
    PERMISSION_FLAGS,
    CopilotOptions,
    CopilotRun,
)
from stedra.engines.copilot.mapping import credits_for
from stedra.engines.registry import EngineError

# Stedra's skills locate features through the sted CLI; headless runs can't ask
ALWAYS_ALLOWED = ["shell(sted:*)"]
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")

# engine_options a workflow may set for Copilot (workflow, step or hook level)
ENGINE_OPTIONS = {
    "transport": "how Stedra runs Copilot: cli (default) or sdk",
    "permission_mode": "permission mode: " + ", ".join(PERMISSION_FLAGS)
    + f" (default {DEFAULT_PERMISSION_MODE})",
    "allowed_tools": "tools allowed without asking (list)",
    "disallowed_tools": "tools never allowed (list)",
    "allowed_urls": "URLs or domains Copilot may fetch without asking (list)",
    "add_dirs": "extra directories Copilot may access (list)",
    "cli_path": "path to a specific copilot executable",
    "stream_text": "stream the reply as it is written (sdk transport; true or false)",
    "draft_read_only": (
        "limit a temporary drafting chat to read-only attachment access (sdk transport)"
    ),
}

# where a skill may live, in the order Copilot looks: the project, then the person
# (Stedra installs to the first)
SKILL_DIRS = (".github/skills", ".agents/skills", ".claude/skills")
PERSONAL_SKILL_DIRS = (".copilot/skills", ".agents/skills")
ARGUMENTS = "$ARGUMENTS"

# Claude Code tool names and the Copilot permission kind that covers each
_RULE = re.compile(r"(\w+)(?:\((.*)\))?", re.DOTALL)
_KINDS = {
    "Bash": "shell",
    "Write": "write",
    "Edit": "write",
    "MultiEdit": "write",
    "NotebookEdit": "write",
    "Read": "read",
}


def tool_rule(rule: str) -> str:
    """A tool rule in Copilot's form: ``Bash(npm test)`` becomes ``shell(npm test)``.
    Rules already in Copilot's form, and ones with no counterpart, pass through."""
    match = _RULE.fullmatch(rule)
    kind = _KINDS.get(match.group(1)) if match else None
    if match is None or kind is None:
        return rule
    return f"{kind}({match.group(2)})" if match.group(2) else kind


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


def by_name(task: EngineTask) -> str:
    """A skill asked for by name, as a person would type it, with what its arguments are."""
    said = f"`{task.args}`" if task.args else "nothing (it was given no arguments)"
    return f"{task.label}\n\nWhere that skill says `{ARGUMENTS}`, read {said}."


def prompt_for(task: EngineTask, cwd: Path) -> str:
    """A skill task is sent as the skill's own instructions with its arguments filled in.
    A skill Stedra can't find is asked for by name."""
    if task.kind != "skill":
        return task.text
    args = task.args or ""
    body = skill_text(cwd, task.text)
    if body is None:
        return by_name(task)
    if ARGUMENTS in body:
        body = body.replace(ARGUMENTS, args)
    elif args:
        body += f"\n\nARGUMENTS: {args}"
    return (
        f"Carry out the `{task.text}` skill, whose instructions follow. If they have you run"
        f" another skill, load it with the skill tool; `{ARGUMENTS}` in a skill stands for"
        " the arguments it is called with.\n\n" + body
    )


def _list(value: Any, name: str) -> list[str]:
    """A list of strings; surrounding spaces and empty entries are dropped (so
    ``"{{ inputs.tools | split(',') }}"`` works with an empty or spaced input)."""
    if isinstance(value, str):
        value = [value]
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return [v.strip() for v in value if v.strip()]
    raise EngineError(f"engine_options.{name} must be a list of strings")


def _rules(value: Any, name: str) -> list[str]:
    return [tool_rule(rule) for rule in _list(value, name)]


def build_options(cwd: Path, options: EngineOptions) -> CopilotOptions:
    extra = dict(options.engine_options)
    unknown = sorted(set(extra) - set(ENGINE_OPTIONS))
    if unknown:
        known = ", ".join(sorted(ENGINE_OPTIONS))
        raise EngineError(f"unknown Copilot engine_options: {', '.join(unknown)} ({known})")
    if extra.get("transport", "cli") not in ("cli", "sdk"):
        raise EngineError("engine_options.transport must be cli or sdk")
    mode = extra.get("permission_mode", DEFAULT_PERMISSION_MODE)
    if mode not in PERMISSION_FLAGS:
        raise EngineError(
            f"engine_options.permission_mode: {mode!r} (use {', '.join(PERMISSION_FLAGS)})"
        )
    effort = options.reasoning_effort
    if effort is not None and effort not in EFFORTS:
        raise EngineError(f"reasoning_effort {effort!r} is not one of {', '.join(EFFORTS)}")
    cap = options.max_cost_usd
    if options.default_budget and extra.get("transport") == "sdk":
        cap = None  # the SDK takes no credit limit; Stedra still checks what the step cost
    allowed = [*ALWAYS_ALLOWED, *_rules(extra.get("allowed_tools", []), "allowed_tools")]
    return CopilotOptions(
        cwd=cwd,
        permission_mode=mode,
        model=options.model,
        reasoning_effort=effort,
        max_ai_credits=None if cap is None else credits_for(cap),
        max_turns=options.max_turns,
        allowed_tools=list(dict.fromkeys(allowed)),
        disallowed_tools=_rules(extra.get("disallowed_tools", []), "disallowed_tools"),
        allowed_urls=_list(extra.get("allowed_urls", []), "allowed_urls"),
        add_dirs=_list(extra.get("add_dirs", []), "add_dirs"),
        cli_path=extra.get("cli_path"),
        env=dict(options.env),
        resume_session=options.resume_session,
        stream_text=bool(extra.get("stream_text")),
        draft_read_only=bool(extra.get("draft_read_only")),
    )


class CopilotEngine:
    name = "copilot"
    resumes_sessions = True

    def start(self, task: EngineTask, cwd: Path, options: EngineOptions) -> EngineRun:
        configured = build_options(cwd, options)
        if configured.draft_read_only and options.engine_options.get("transport") != "sdk":
            raise EngineError("Read-only drafting requires the Copilot SDK transport")
        prompt = prompt_for(task, cwd)
        transcript = Transcript(options.transcript)
        if options.engine_options.get("transport") == "sdk":
            from stedra.engines.copilot.sdk import CopilotSdkRun

            if configured.permission_mode not in ("allow-tools", "allow-all"):
                raise EngineError(
                    "Copilot SDK Foundation chat requires allow-tools or allow-all permission mode"
                )
            if options.engine_options.get("allowed_tools") or configured.disallowed_tools:
                raise EngineError("Copilot SDK transport does not support CLI tool rules")
            if (
                configured.allowed_urls
                or configured.add_dirs
                or configured.max_ai_credits is not None
            ):
                raise EngineError(
                    "Copilot SDK transport does not support URL, directory or credit rules"
                )
            return CopilotSdkRun(prompt, configured, transcript)
        return CopilotRun(prompt, configured, transcript)

    def install(self, path: Path, *, worktree: bool = False) -> list[Path]:
        return installer.install(path, worktree=worktree)

    def check(self) -> list[str]:
        return installer.check()

    def available_models(self) -> tuple[frozenset[str] | None, str | None]:
        return (
            None,
            "Copilot CLI exposes its model picker only interactively; "
            "no non-interactive model list is available",
        )
