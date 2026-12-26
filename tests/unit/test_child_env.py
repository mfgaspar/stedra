"""What shell steps and engines inherit from the server's environment."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from stedra.core.child_env import blanked_env, child_env
from stedra.core.models import RunStatus
from stedra.repos import git
from tests.unit.runner_helpers import Env

SERVER = {
    "PATH": "/usr/bin",
    "LC_ALL": "C",
    "JAVA_HOME": "/jdk",
    "STEDRA_HOME": "/data",
    "STEDRA_API_TOKEN": "admin",
    "STEDRA_INTEGRATION_SHOP": "jira",
    "ANTHROPIC_API_KEY": "claude-key",
    "GH_TOKEN": "gh-key",
    "GEMINI_API_KEY": "gemini-key",
    "AWS_SECRET_ACCESS_KEY": "aws-key",
    "GIT_CONFIG_VALUE_0": "header",
    "INTERNAL_PASSWORD": "x",
}


def _secrets(engine: str | None, **extra: str) -> set[str]:
    kept = child_env(engine, {**SERVER, **extra})
    return set(kept) - {"PATH", "LC_ALL", "JAVA_HOME", "STEDRA_HOME"}


def test_a_shell_command_gets_no_credentials() -> None:
    assert _secrets(None) == set()
    assert child_env(None, SERVER)["JAVA_HOME"] == "/jdk"


def test_an_engine_gets_only_its_own_credentials() -> None:
    assert _secrets("claude") == {"ANTHROPIC_API_KEY"}
    assert _secrets("copilot") == {"GH_TOKEN"}
    assert _secrets("antigravity") == {"GEMINI_API_KEY"}
    assert _secrets("codex") == set()
    # cloud credentials only when the operator has Claude Code sign in with them
    assert "AWS_SECRET_ACCESS_KEY" in _secrets("claude", CLAUDE_CODE_USE_BEDROCK="1")


def test_an_operator_can_pass_more_but_never_the_servers_own_secrets() -> None:
    passed = "INTERNAL_PASSWORD, STEDRA_API_TOKEN,STEDRA_INTEGRATION_SHOP"
    assert _secrets(None, STEDRA_ENV_PASSTHROUGH=passed) == {"INTERNAL_PASSWORD"}


def test_a_merging_library_gets_blanks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STEDRA_API_TOKEN", "admin")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "claude-key")
    env = blanked_env("claude")
    assert env["STEDRA_API_TOKEN"] == "" and env["ANTHROPIC_API_KEY"] == "claude-key"


async def test_a_workflow_command_cannot_print_the_admin_token(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STEDRA_API_TOKEN", "admin-secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "claude-secret")
    dump = f"{sys.executable} -c 'import json,os; print(json.dumps(dict(os.environ)))'"
    wf = env.workflow(
        f"""
        workflow: {{id: leak, name: Leak}}
        steps:
          - id: dump
            run: {json.dumps(dump)}
            output_format: json
            env: {{GIVEN: "yes"}}
        """
    )
    run = await env.runner().start(env.repo, wf)
    assert run.status is RunStatus.COMPLETED, run.error
    output = env.exec_of(run, "dump")[0].output or {}
    assert "secret" not in repr(output)
    assert output["data"]["GIVEN"] == "yes" and output["data"]["STEDRA_RUN_ID"] == run.id


async def test_a_git_hook_a_run_installs_gets_no_secrets(
    env: Env, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, bare_remote: str
) -> None:
    for name in ("STEDRA_API_TOKEN", "STEDRA_INTEGRATION_X", "ANTHROPIC_API_KEY", "GH_TOKEN"):
        monkeypatch.setenv(name, "hook-secret")
    seen = tmp_path / "seen"
    install = f"""
        hooks=$(git rev-parse --git-path hooks); mkdir -p "$hooks"
        for h in post-commit pre-push; do
          printf '#!/bin/sh\\necho %s >> {seen}; env >> {seen}\\n' "$h" > "$hooks/$h"
          chmod +x "$hooks/$h"
        done
        echo change > file.txt
    """
    wf = env.workflow(
        f"""
        workflow: {{id: hook, name: Hook}}
        steps:
          - {{id: install, run: {json.dumps(install)}}}
        """
    )
    run = await env.runner().start(env.repo, wf)
    assert run.status is RunStatus.COMPLETED, run.error
    written = seen.read_text()
    assert "post-commit" in written and "hook-secret" not in written
    git.git(env.repo_path, "remote", "add", "origin", bare_remote)
    git.run_git(env.repo_path, "push", "origin", "main")
    assert "pre-push" not in seen.read_text()  # it would have had GH_TOKEN


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="/proc is Linux only")
def test_the_servers_environment_is_hidden_from_its_children() -> None:
    script = (
        "import os, subprocess\n"
        "from stedra.core.procs import hide_from_children\n"
        "hide_from_children()\n"
        "read = subprocess.run(['cat', f'/proc/{os.getpid()}/environ'], capture_output=True)\n"
        "raise SystemExit(b'TOP' in read.stdout or read.returncode == 0)\n"
    )
    done = subprocess.run([sys.executable, "-c", script], env={**SERVER, "TOP": "1"}, check=False)
    assert done.returncode == 0
