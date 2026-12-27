"""Exercise a native Stedra release from outside the source tree."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[2]
WINDOWS = sys.platform == "win32"
LOCAL_HTTP = build_opener(ProxyHandler({}))


def cli(args: list[str], cwd: Path, env: dict[str, str]) -> str:
    proc = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, timeout=90)
    if proc.returncode:
        raise RuntimeError(f"{args[0]} {args[1:]} failed:\n{proc.stdout}{proc.stderr}")
    return proc.stdout.strip()


def request(url: str, token: str = "") -> tuple[int, object]:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        with LOCAL_HTTP.open(Request(url, headers=headers), timeout=2) as response:
            return response.status, json.load(response)
    except HTTPError as exc:
        with exc:
            return exc.code, json.load(exc)


@contextmanager
def serving(sted: Path, cwd: Path, env: dict[str, str]) -> Iterator[str]:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    log = cwd / "server.log"
    with log.open("wb") as output:
        proc = subprocess.Popen(
            [str(sted), "serve", "--port", str(port)],
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline and proc.poll() is None:
                try:
                    status, health = request(f"{url}/health")
                    if status == 200 and isinstance(health, dict) and health.get("status") == "ok":
                        break
                except (ConnectionError, TimeoutError, URLError):
                    pass
                time.sleep(0.2)
            else:
                raise RuntimeError(f"Server did not start:\n{log.read_text(errors='replace')}")
            yield url
        finally:
            if proc.poll() is None:
                if WINDOWS:
                    proc.terminate()
                else:
                    proc.send_signal(signal.SIGINT)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=10)


def check_workflow(sted: str, repo: Path, env: dict[str, str]) -> None:
    workflow = repo / "release-smoke.yml"
    workflow.write_text(
        "workflow: {id: release-smoke, name: Release smoke}\n"
        "steps:\n"
        "  - id: verify\n"
        "    type: shell\n"
        "    run: python -m unittest discover\n",
        encoding="utf-8",
    )
    (repo / "test_smoke.py").write_text(
        "import unittest\n\n"
        "class SmokeTest(unittest.TestCase):\n"
        "    def test_release(self):\n"
        "        self.assertTrue(True)\n",
        encoding="utf-8",
    )
    cli(["git", "add", "."], repo, env)
    cli(["git", "commit", "-m", "Exercise bundled workflow"], repo, env)
    run = json.loads(cli([sted, "run", str(workflow), "--detach", "--json"], repo, env))
    run_id = run["id"]
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        detail = json.loads(cli([sted, "status", run_id, "--json"], repo, env))
        if detail["status"] not in ("created", "running"):
            assert detail["status"] == "completed", detail
            db = Path(env["STEDRA_HOME"]) / "stedra.db"
            with closing(sqlite3.connect(db)) as connection:
                row = connection.execute(
                    "SELECT output_json FROM step_execs WHERE run_id = ? AND step_id = 'verify'",
                    (run_id,),
                ).fetchone()
            assert row, detail
            report = json.loads(row[0])["test_reports"][0]
            assert report["evidence_source"] == "framework", report
            assert report["cases"][0]["name"] == "test_smoke.SmokeTest.test_release", report
            return
        time.sleep(0.2)
    process_log = Path(env["STEDRA_HOME"]) / "runs" / run_id / "process.log"
    raise RuntimeError(f"Run {run_id} timed out:\n{process_log.read_text(errors='replace')}")


def smoke(sted: Path, version: str, desktop: Path | None) -> None:
    if not sted.is_file():
        raise FileNotFoundError(sted)
    with tempfile.TemporaryDirectory(prefix="stedra-release-") as directory:
        cwd = Path(directory)
        binary = str(sted)
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.upper().startswith(("STEDRA_", "PYTHON", "VITE_STEDRA_", "STED_", "GIT_"))
        }
        env["STEDRA_HOME"] = str(cwd / "data")
        env.pop("FORCE_COLOR", None)
        env.pop("CLICOLOR_FORCE", None)
        env.update(NO_COLOR="1", TERM="dumb")
        assert cli([binary, "--version"], cwd, env) == f"sted {version}"
        assert "--port" in cli([binary, "serve", "--help"], cwd, env)
        token = secrets.token_urlsafe()
        runtime_env = {
            **env,
            "PATH": str(cwd),
            "STEDRA_API_TOKEN": token,
        }
        with serving(sted, cwd, runtime_env) as url:
            assert request(f"{url}/repos")[0] == 401
            assert request(f"{url}/repos", token) == (200, [])
            status, workflow = request(f"{url}/workflows/automated", token)
            assert status == 200 and isinstance(workflow, dict), workflow
            assert workflow["source"] == "builtin" and workflow["yaml"], workflow
            assert len(workflow["revision"]) == 64, workflow

        repo = cwd / "release-smoke"
        repo.mkdir()
        env["PATH"] = os.pathsep.join((str(Path(sys.executable).parent), env["PATH"]))
        env.update(
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_AUTHOR_NAME="Stedra release smoke",
            GIT_AUTHOR_EMAIL="smoke@example.invalid",
            GIT_COMMITTER_NAME="Stedra release smoke",
            GIT_COMMITTER_EMAIL="smoke@example.invalid",
        )
        cli(["git", "init", "-q", "-b", "main"], repo, env)
        cli(["git", "commit", "--allow-empty", "-m", "Initialize smoke project"], repo, env)
        cli([binary, "repo", "add", str(repo)], cwd, env)
        check_workflow(binary, repo, env)
        with serving(sted, cwd, env) as url:
            status, repos = request(f"{url}/repos")
            assert status == 200 and isinstance(repos, list) and repos[0]["name"] == repo.name
            if desktop:
                node = shutil.which("node")
                if not node:
                    raise RuntimeError("Node is required to drive the desktop smoke test")
                env["STEDRA_USER_DATA"] = str(cwd / "desktop-profile")
                subprocess.run(
                    [node, str(ROOT / "app/scripts/smoke-desktop.mjs"), str(desktop), url],
                    cwd=cwd,
                    env=env,
                    check=True,
                    timeout=90,
                )
    print("Packaged Stedra smoke checks passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("version")
    parser.add_argument("--desktop", type=Path)
    args = parser.parse_args()
    smoke(args.executable.resolve(), args.version, args.desktop and args.desktop.resolve())
