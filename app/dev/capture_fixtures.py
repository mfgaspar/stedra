"""Save real API responses from a running demo server as JSON fixtures for the app's tests.

    uv run python app/dev/demo_server.py --idle --sample-data   # in one terminal, wait for "Ready"
    uv run python app/dev/capture_fixtures.py --url URL_PRINTED_BY_DEMO_SERVER [--out DIR]

Writes app/dev/fixtures/*.json (and sse-sample.txt, the first lines of a live event stream).
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import httpx

REPO = "billing-engine-v2"
STATUSES = ("pending", "started", "stopped", "needs_attention", "completed", "buggy")
SSE_LINES = 30
PLACEHOLDER = "/home/demo/.stedra"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", required=True, help="URL printed by the running demo server")
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "fixtures")
    args = parser.parse_args()
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    http = httpx.Client(base_url=args.url, timeout=30)

    def get(path: str, **params: Any) -> Any:
        r = http.get(path, params=params or None)  # empty params would drop the path's query
        r.raise_for_status()
        return r.json()

    # the demo's temp STEDRA_HOME shows up in paths; fixtures get a stable placeholder
    demo_root = str(Path(get("/repos")[0]["path"]).parents[1])
    roots = sorted({demo_root, demo_root.removeprefix("/private")}, key=len, reverse=True)

    def scrub(text: str) -> str:
        for root in roots:
            text = text.replace(root, PLACEHOLDER)
        return text

    def save(name: str, data: Any) -> None:
        text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        (out / name).write_text(scrub(text))
        print(f"  {name}")

    print(f"Capturing from {args.url} into {out}")
    for name, path in {
        "server.json": "/server",
        "me.json": "/me",
        "health.json": "/health",
        "repos.json": "/repos",
        "dashboard.json": "/dashboard",
        "repo-dashboard.json": f"/repos/{REPO}/dashboard",
        "work-items.json": f"/repos/{REPO}/work-items",
        "backlog-jira.json": f"/repos/{REPO}/backlog?provider=jira",
        "workflows.json": f"/repos/{REPO}/workflows",
        "workflow-automated.json": f"/repos/{REPO}/workflows/automated",
        "settings-server.json": "/server/settings",
        "settings-repo.json": f"/repos/{REPO}/settings",
        "members.json": f"/repos/{REPO}/members",
        "users.json": "/users",
        "audit.json": "/audit?limit=50",
        "grill.json": f"/repos/{REPO}/grill",
        "grill-presets.json": f"/repos/{REPO}/grill/presets",
        "costs.json": f"/costs?repo={REPO}&group_by=step",
    }.items():
        save(name, get(path))

    items: list[dict[str, Any]] = get(f"/repos/{REPO}/work-items")
    by_status: dict[str, list[dict[str, Any]]] = {s: [] for s in STATUSES}
    for item in items:
        by_status[item["status"]].append(item)
    for status, found in by_status.items():
        if not found:
            print(f"  (no {status} item: skipped work-item-{status}.json)")
            continue
        save(f"work-item-{status}.json", get(f"/repos/{REPO}/work-items/{found[-1]['key']}"))

    completed = next((i for i in reversed(by_status["completed"]) if i["type"] == "feature"), None)
    if completed:
        run = completed["run_id"]
        save("run-completed.json", get(f"/runs/{run}"))
        save("events-completed.json", get(f"/runs/{run}/events", limit=500))
        save("trace-completed.json", get(f"/runs/{run}/trace"))
        save("changes-completed.json", get(f"/runs/{run}/changes"))
    gated = next(
        (i for i in by_status["needs_attention"] if (i["waiting_for"] or {}).get("kind") == "gate"),
        None,
    )
    if gated:
        save("run-gate.json", get(f"/runs/{gated['run_id']}"))

    if by_status["started"]:
        run = by_status["started"][0]["run_id"]
        lines: list[str] = []
        deadline = time.monotonic() + 20
        with http.stream("GET", f"/runs/{run}/events", params={"stream": "true"}) as stream:
            for line in stream.iter_lines():
                lines.append(line)
                if len(lines) >= SSE_LINES or time.monotonic() > deadline:
                    break
        (out / "sse-sample.txt").write_text(scrub("\n".join(lines) + "\n"))
        print("  sse-sample.txt")
    print("Done.")


if __name__ == "__main__":
    main()
