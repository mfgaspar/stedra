from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
from typer.testing import Result

from stedra.engines.claude import install as installer
from stedra.engines.copilot import install as copilot_installer


@pytest.fixture(autouse=True)
def _engine_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    """Don't depend on this machine's Claude Code sign-in."""
    monkeypatch.setattr(installer, "check", lambda: [])


def status(repo: Path) -> str:
    return subprocess.run(
        ["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout


def test_init_fresh_repo(
    cli: Callable[..., Result], git_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(git_repo)
    result = cli("init", "--json")
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["registered"] is True
    assert ".claude/skills/stedra-specify/SKILL.md" in data["written"]
    assert ".claude/skills/stedra/SKILL.md" in data["written"]
    assert ".stedra/templates/stedra/spec.md" in data["written"]
    assert ".gitignore" in data["written"]
    assert "/.stedra/runs/" in (git_repo / ".gitignore").read_text()
    # nothing is committed: the files are new and untracked
    assert "?? .claude/" in status(git_repo)

    again = cli("init", "--json")
    assert again.exit_code == 0, again.output
    assert json.loads(again.output) | {"repo": None} == {
        "repo": None,
        "registered": False,
        "written": [],
    }

    text = cli("init")
    assert "Already registered" in text.output and "already in place" in text.output


def test_init_keeps_existing_constitution_and_gitignore(
    cli: Callable[..., Result], git_repo: Path
) -> None:
    (git_repo / ".stedra" / "memory").mkdir(parents=True)
    (git_repo / ".stedra" / "memory" / "constitution.md").write_text("# Ours\n")
    (git_repo / ".gitignore").write_text("node_modules/\n/.stedra/runs/\n")
    result = cli("init", "--path", str(git_repo), "--json")
    assert result.exit_code == 0, result.output
    assert ".stedra/memory/constitution.md" not in json.loads(result.output)["written"]
    assert (git_repo / ".stedra/memory/constitution.md").read_text() == "# Ours\n"
    lines = (git_repo / ".gitignore").read_text().splitlines()
    assert lines[:2] == ["node_modules/", "/.stedra/runs/"]
    assert lines.count("/.stedra/runs/") == 1 and "/.stedra/tmp/" in lines


def test_init_errors(cli: Callable[..., Result], git_repo: Path, tmp_path: Path) -> None:
    unknown = cli("init", "--path", str(git_repo), "--engine", "nope")
    assert unknown.exit_code == 1 and "Engine 'nope' is not available" in unknown.output

    plain = tmp_path / "plain"
    plain.mkdir()
    not_git = cli("init", "--path", str(plain))
    assert not_git.exit_code == 1 and "error:" in not_git.output

    assert cli("init", "--path", str(git_repo)).exit_code == 0
    worktree = tmp_path / "wt"
    subprocess.run(
        ["git", "worktree", "add", "-q", "-b", "other", str(worktree)], cwd=git_repo, check=True
    )
    nested = cli("init", "--path", str(worktree))
    assert nested.exit_code == 1 and "run sted init in the main checkout" in nested.output


def test_unknown_configured_engine_is_not_replaced(
    cli: Callable[..., Result], stedra_home: Path
) -> None:
    (stedra_home / "config.yml").write_text("defaults: {engine: missing-agent}\n")

    result = cli("check")

    assert result.exit_code == 1
    assert "Engine 'missing-agent' is not available" in result.output


def test_check(cli: Callable[..., Result], git_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(git_repo)
    before = cli("check", "--json")
    assert before.exit_code == 1
    checks = {c["name"]: c for c in json.loads(before.output)["checks"]}
    assert checks["git"]["ok"] and checks["engine claude"]["ok"]
    assert not checks["repository registered"]["ok"]
    assert checks["repository registered"]["fix"] == "run `sted init` here"
    assert checks["repository initialized"]["required"] is False

    assert cli("init").exit_code == 0
    after = cli("check", "--json")
    assert after.exit_code == 0, after.output
    assert all(c["ok"] for c in json.loads(after.output)["checks"] if c["required"])
    assert "initialized" in cli("check").output


def test_check_reports_all_engines_but_only_requires_effective_engine(
    cli: Callable[..., Result], git_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(git_repo)
    assert cli("init").exit_code == 0
    monkeypatch.setattr(copilot_installer, "check", lambda: ["Copilot is not signed in"])

    result = cli("check", "--json")

    assert result.exit_code == 0, result.output
    checks = json.loads(result.output)["checks"]
    engine_checks = {c["name"]: c for c in checks if c["name"].startswith("engine ")}
    assert set(engine_checks) == {
        "engine antigravity",
        "engine claude",
        "engine codex",
        "engine copilot",
        "engine cursor",
    }
    assert {name for name, item in engine_checks.items() if item["required"]} == {
        "engine claude"
    }
    assert not engine_checks["engine copilot"]["ok"]
    assert not engine_checks["engine copilot"]["required"]


def test_check_engine_problems(
    cli: Callable[..., Result], git_repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(git_repo)
    cli("init")
    monkeypatch.setattr(installer, "check", lambda: ["Claude Code is not signed in"])
    result = cli("check", "--engine", "claude", "--json")
    assert result.exit_code == 1
    checks = json.loads(result.output)["checks"]
    assert not any(c["name"].startswith("engine ") and c["name"] != "engine claude" for c in checks)
    engine = next(c for c in checks if c["name"] == "engine claude")
    assert engine["detail"] == "Claude Code is not signed in"
    assert engine["fix"] == "see the detail in this row"
    assert cli("check", "--engine", "nope").exit_code == 1


def test_check_outside_a_repo(
    cli: Callable[..., Result], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    result = cli("check", "--json")
    assert result.exit_code == 0  # a repo is only needed to run workflows
    repo = next(c for c in json.loads(result.output)["checks"] if c["name"] == "repository")
    assert not repo["ok"] and "sted repo add" in repo["fix"]
