"""Serve the real compose API with a scripted fake engine and seeded data.

    uv run python app/dev/demo_server.py [--port PORT] [--home DIR] [--no-seed] [--idle]
                                         [--sample-data] [--real-engines] [--seed-only]

Builds a fresh COMPOSE_HOME (a temp dir unless --home names one), two demo git repos
(``billing-engine-v2`` and ``payments-api``), and serves ``create_app`` with a FakeEngine
registered as ``fake``, ``claude`` and ``copilot``. Once the server is up, a background thread
seeds work items in every status through the HTTP API. No sign-in: every request acts as
``local`` (Admin). See app/dev/README.md.

A marker in a work item's spec steers the fake engine (default: converge and complete):

    [demo:gate]         the seeder leaves it waiting at its review gate
    [demo:skills]       the seeder leaves it at the skills gate with two skill suggestions
    [demo:fail]         the engine fails during implement (or fix, for a bug)
    [demo:unconverged]  open tasks (or failing tests) remain: the run fails at converged-check
    [demo:slow]         implement/fix takes 2-5 minutes (forever with --idle)

With ``--real-engines`` only the two demo repos get the fake engine: any other repo registered
in the home (say the demo kit's todo-lite) runs the real Claude / Copilot engines.
``--seed-only`` makes the two demo repos and their items in ``--home`` (replacing earlier ones;
other repos are kept), leaves no run going and no ``auto`` item, sends no desktop
notifications, and exits: serving that home later starts nothing on its own.

The demo engine provides a short scripted response for Intention Foundation Grill turns, so the
screen and session lifecycle can be exercised without external SDK credentials. Document
authoring requires a real engine; see the README.
"""

from __future__ import annotations

import argparse
import errno
import os
import shutil
import socket
import tempfile
import threading
from pathlib import Path

import demo.base
import uvicorn
from demo.base import BILLING, PAYMENTS
from demo.engine import registry
from demo.repos import BILLING_FILES, PAYMENTS_FILES, make_repo, write_config
from demo.seed import seed_safely
from demo.webhook_fixture import (
    DEMO_PLANNING_API_URL,
    create_fixture_server,
    demo_fixture_request_json,
)

from compose.api.app import create_app
from compose.core.home import HOME_ENV, ensure_home
from compose.workitems.integrations import http as integration_http

DEFAULT_API_PORT = 8765

# ------------------------------------------------------------------------------- main


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--port",
        type=int,
        help=f"API port (default: {DEFAULT_API_PORT}; --seed-only uses an available port)",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--home", type=Path, help="COMPOSE_HOME to use (default: a temp dir)")
    parser.add_argument("--no-seed", action="store_true", help="serve the repos without items")
    parser.add_argument("--idle", action="store_true", help="slow (started) items never finish")
    parser.add_argument(
        "--sample-data",
        action="store_true",
        help="serve sample scores (compose serve --sample-data)",
    )
    parser.add_argument(
        "--real-engines",
        action="store_true",
        help="only the demo repos are scripted; other repos run the real Claude / Copilot",
    )
    parser.add_argument(
        "--seed-only",
        action="store_true",
        help="make the demo repos and items in --home (replacing earlier ones), then exit",
    )
    parser.add_argument(
        "--log-level",
        default="warning",
        help=(
            "Uvicorn log level: critical, error, warning, info, debug, or trace "
            "(default: %(default)s)."
        ),
    )
    args = parser.parse_args()
    demo.base.IDLE = args.idle

    temp = args.home is None
    root = Path(tempfile.mkdtemp(prefix="compose-demo-")) if temp else args.home.resolve()
    fresh = not (root / "config.yml").exists()
    os.environ[HOME_ENV] = str(root)
    home = ensure_home(root)
    repos = {BILLING: root / "demo-repos" / BILLING, PAYMENTS: root / "demo-repos" / PAYMENTS}
    if fresh:
        write_config(root)
        make_repo(repos[BILLING], BILLING_FILES)
        make_repo(repos[PAYMENTS], PAYMENTS_FILES)

    if args.seed_only and temp:
        parser.error("--seed-only needs --home")
    if args.seed_only:
        os.environ["COMPOSE_NOTIFY"] = "0"  # no desktop notification for every seeded run
    port = args.port if args.port is not None else (0 if args.seed_only else DEFAULT_API_PORT)
    refresh = args.seed_only and not fresh
    failed = False
    api_socket = None
    fixture_server = None
    fixture_thread = None
    original_request_json = None
    try:
        if not args.seed_only:
            fixture_server = create_fixture_server()
            fixture_thread = threading.Thread(
                target=fixture_server.serve_forever,
                name="demo-planning-api",
                daemon=True,
            )
            fixture_thread.start()
            original_request_json = integration_http.request_json
            integration_http.request_json = demo_fixture_request_json(
                original_request_json,
                DEMO_PLANNING_API_URL,
                f"http://127.0.0.1:{fixture_server.server_port}",
            )
        try:
            api_socket = socket.create_server((args.host, port))
        except OSError as exc:
            if port != DEFAULT_API_PORT or exc.errno != errno.EADDRINUSE:
                parser.error(f"Cannot start demo API: {exc}")
            print(
                f"Port {DEFAULT_API_PORT} is already in use; selecting an available API port.",
                flush=True,
            )
            try:
                api_socket = socket.create_server((args.host, 0))
            except OSError as fallback_exc:
                parser.error(f"Cannot start demo API on an available port: {fallback_exc}")
        api_port = api_socket.getsockname()[1]
        base = f"http://{args.host}:{api_port}"
        engines = registry(real_engines=args.real_engines, home=root)
        app = create_app(
            home,
            engines=engines,
            sample_data=args.sample_data or None,
        )
        server = uvicorn.Server(
            uvicorn.Config(
                app, host=args.host, port=api_port, log_level=args.log_level,
                timeout_graceful_shutdown=3,
            )
        )  # fmt: skip

        def stop(ok: bool) -> None:  # --seed-only: done seeding
            nonlocal failed
            failed = not ok
            server.should_exit = True

        print(f"compose demo server on {base}  (COMPOSE_HOME={root})", flush=True)
        if fixture_server is not None:
            print(
                "Planning API fixture on "
                f"http://127.0.0.1:{fixture_server.server_port}",
                flush=True,
            )
        print(f"Add {base} as a server in the app (npm run dev); no sign-in needed.", flush=True)
        if fresh or refresh:
            what = "the repos" if args.no_seed else "the repos and work items"
            print(f"Seeding {what} in the background… (Ctrl-C stops)", flush=True)
            seed = threading.Thread(
                target=seed_safely,
                args=(base, repos, not args.no_seed),
                kwargs={
                    "remake": (BILLING_FILES, PAYMENTS_FILES, root) if refresh else None,
                    "settle": args.seed_only,
                    "then": stop if args.seed_only else None,
                },
                daemon=True,
            )
            seed.start()
        else:
            print(f"Serving {root} as it is (already set up). Ctrl-C stops.")
        server.run(sockets=[api_socket])
    except KeyboardInterrupt:
        pass
    finally:
        if api_socket is not None:
            api_socket.close()
        if fixture_server is not None:
            fixture_server.shutdown()
            fixture_server.server_close()
            if fixture_thread is not None:
                fixture_thread.join(timeout=2)
        if original_request_json is not None:
            integration_http.request_json = original_request_json
        if temp:
            shutil.rmtree(root, ignore_errors=True)
        print("stopped")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
