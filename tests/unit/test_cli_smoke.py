from __future__ import annotations

import os
import tomllib
from collections.abc import Callable
from pathlib import Path

from typer.testing import Result

from compose import __version__
from compose.cli.app import app


def test_version(cli: Callable[..., Result]) -> None:
    result = cli("--version")
    assert result.exit_code == 0
    assert result.output.strip() == f"sted {__version__}"


def test_sted_is_the_only_installed_command() -> None:
    project = tomllib.loads((Path(__file__).parents[2] / "pyproject.toml").read_text())

    assert project["project"]["scripts"] == {"sted": "compose.cli.app:main"}
    assert app.info.name == "sted"


def test_no_args_shows_help(cli: Callable[..., Result]) -> None:
    result = cli()
    assert "Usage" in result.output


def test_fixtures_are_isolated(
    compose_home: Path, git_repo: Path, run_git: Callable[..., str]
) -> None:
    assert os.environ["COMPOSE_HOME"] == str(compose_home)
    assert Path.home() / ".compose" != compose_home
    assert run_git(git_repo, "branch", "--show-current") == "main"
    assert run_git(git_repo, "log", "--oneline").count("\n") == 0
