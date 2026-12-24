"""``sted init`` and ``sted check``."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.table import Table

from stedra import notify
from stedra.cli.common import console, err_console, handle_errors, open_store, print_json
from stedra.core.config import load_config
from stedra.engines.registry import EngineError, EngineRegistry, default_registry
from stedra.repos.setup import check_all, init_repo


def _configured_engine(
    engines: EngineRegistry, requested: str, explicit: str | None
) -> tuple[str, str | None]:
    if explicit is not None:
        return explicit, None
    if requested != "auto":
        engines.get(requested)
    try:
        effective = engines.resolve_engine(requested)
    except EngineError as exc:
        candidates = ("claude", "copilot", "cursor", "codex", "antigravity")
        effective = next((name for name in candidates if name in engines.names()), None)
        if effective is None:
            raise
        return effective, f"{exc}; checking {effective!r}."
    if requested == "auto" or requested == effective:
        return effective, None
    status = engines.statuses.get(requested)
    reason = (
        "; ".join(status.problems)
        if status is not None and status.problems
        else "the engine is not ready"
    )
    return effective, (
        f"Configured engine {requested!r} is unavailable ({reason}); using {effective!r}."
    )


@handle_errors
def init(
    engine: str | None = typer.Option(
        None, "--engine", help="Coding engine to set up (default: the configured one)."
    ),
    path: Path = typer.Option(Path("."), "--path", help="Repository to initialize."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON."),
) -> None:
    """Make a repository ready for stedra: skills, templates, constitution, registration.

    Nothing is committed; commit the listed files if you want them shared.
    """
    with open_store() as (home, db):
        config = load_config(home)
        engines = default_registry()
        if engine is None:
            engines.refresh()
        name, notice = _configured_engine(engines, config.defaults.engine, engine)
        report = init_repo(db, home, path, engines, name)
    if notice:
        err_console.print(f"warning: {notice}", highlight=False)
    files = report.to_commit()
    if as_json:
        print_json(
            {
                "repo": report.repo.model_dump(mode="json"),
                "registered": report.registered,
                "written": files,
            }
        )
        return
    action = "Registered" if report.registered else "Already registered:"
    console.print(f"{action} [bold]{report.repo.name}[/bold] ({report.repo.id}) at {report.root}")
    if files:
        console.print(f"Wrote {len(files)} file(s). To share them with your team, commit:")
        for name in files:
            console.print(f"  {name}", highlight=False)
    else:
        console.print("Everything was already in place.")
    if notify.enabled(config.notifications.enabled):
        console.print(notify.setup_hint(), highlight=False)
    console.print("Next: [bold]sted check[/bold], then try [bold]/stedra-specify[/bold].")


@handle_errors
def check(
    engine: str | None = typer.Option(None, "--engine", help="Engine to check."),
    as_json: bool = typer.Option(False, "--json", help="Print JSON."),
) -> None:
    """Check prerequisites: git, the engine, and the current repository."""
    with open_store() as (home, db):
        config = load_config(home)
        engines = default_registry()
        if engine is None:
            engines.refresh()
        name, notice = _configured_engine(engines, config.defaults.engine, engine)
        items = check_all(db, Path.cwd(), engines, name, all_engines=engine is None)
    if notice:
        err_console.print(f"warning: {notice}", highlight=False)
    failed = [i for i in items if not i.ok and i.required]
    if as_json:
        print_json({"ok": not failed, "checks": [i.to_json() for i in items]})
    else:
        table = Table("check", "status", "detail", "fix")
        for item in items:
            status = (
                "[green]ok[/green]"
                if item.ok
                else ("[red]fail[/red]" if item.required else "[yellow]warn[/yellow]")
            )
            table.add_row(item.name, status, item.detail, item.fix or "")
        console.print(table)
    if failed:
        raise typer.Exit(1)
