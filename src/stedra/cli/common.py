"""Shared CLI helpers: opening the store, printing, error handling."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from functools import wraps
from typing import Any, ParamSpec, TypeVar

import typer
from rich.console import Console
from typer.core import TyperGroup

from stedra.core.config import ConfigError
from stedra.core.db import Database, open_database
from stedra.core.home import Home, ensure_home
from stedra.core.locks import LockHeld
from stedra.engines.registry import EngineError
from stedra.repos.features import FeatureError
from stedra.repos.git import GitError
from stedra.repos.registry import RepoError
from stedra.repos.worktrees import WorktreeError
from stedra.runner.errors import RunError
from stedra.runner.state import TransitionError
from stedra.tracking.views import ViewError
from stedra.workflows.loader import WorkflowError

console = Console()
err_console = Console(stderr=True)

USER_ERRORS: tuple[type[Exception], ...] = (
    ConfigError,
    EngineError,
    FeatureError,
    GitError,
    LockHeld,
    RepoError,
    RunError,
    TransitionError,
    ViewError,
    WorktreeError,
    WorkflowError,
)

P = ParamSpec("P")
T = TypeVar("T")


def handle_errors(func: Callable[P, T]) -> Callable[P, T]:
    """Turn expected errors into a one-line message and exit code 1."""

    @wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return func(*args, **kwargs)
        except USER_ERRORS as exc:
            err_console.print(f"[red]error:[/red] {exc}", highlight=False, soft_wrap=True)
            raise typer.Exit(1) from exc

    return wrapper


class _SourcesGroup(TyperGroup):
    """A group whose bare form takes sources: an unknown first word routes to ``start``."""

    def parse_args(self, ctx: Any, args: list[str]) -> list[str]:  # typer's own click Context
        if not args or (args[0] not in self.commands and args[0] not in ctx.help_option_names):
            args = ["start", *args]
        return super().parse_args(ctx, args)


@contextmanager
def open_store() -> Iterator[tuple[Home, Database]]:
    home = ensure_home()
    db = open_database(home)
    try:
        yield home, db
    finally:
        db.close()


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def print_json(data: Any) -> None:
    typer.echo(json.dumps(data, indent=2, default=_json_default))
