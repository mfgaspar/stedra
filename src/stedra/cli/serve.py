"""``sted serve``: the HTTP API."""

from __future__ import annotations

import typer

from stedra.cli.common import err_console, handle_errors, open_store
from stedra.core import procs
from stedra.core.config import load_config

LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


@handle_errors
def serve(
    host: str | None = typer.Option(None, "--host", help="Address to bind (default: config)."),
    port: int | None = typer.Option(None, "--port", help="Port (default: config, 8765)."),
    log_level: str = typer.Option(
        "info",
        "--log-level",
        help="Uvicorn log level: critical, error, warning, info, debug, or trace.",
    ),
    sample_data: bool = typer.Option(
        False,
        "--sample-data",
        help="Serve sample quality scores (default: config server.sample_data).",
    ),
) -> None:
    """Serve the Stedra API (OpenAPI document at /openapi.json, docs at /docs)."""
    import uvicorn

    from stedra.api.app import create_app

    with open_store() as (home, _):
        config = load_config(home)
    bind = host or config.server.host
    if bind not in LOCAL_HOSTS and not config.server.token:
        err_console.print(
            f"[yellow]warning:[/yellow] serving on {bind} without a token; anyone who can"
            " reach it can start runs. Set server.token in config.yml or STEDRA_API_TOKEN.",
            highlight=False,
        )
    procs.hide_from_children()
    uvicorn.run(
        create_app(home, sample_data=sample_data or None),
        host=bind,
        port=port or config.server.port,
        log_level=log_level,
    )
