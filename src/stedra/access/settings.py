"""Server-wide settings (capacity, the work item counter) and per-repo settings."""

from __future__ import annotations

import json
from typing import Any

from stedra.access.models import RepoSettings
from stedra.core import store
from stedra.core.config import Config
from stedra.core.db import Database

DEFAULT_CAPACITY = 3
MIN_CAPACITY, MAX_CAPACITY = 1, 50


def _get(db: Database, key: str, default: Any) -> Any:
    row = db.execute("SELECT value FROM server_settings WHERE key = ?", (key,)).fetchone()
    return default if row is None else json.loads(row["value"])


def _put(db: Database, key: str, value: Any) -> None:
    db.execute(
        "INSERT INTO server_settings (key, value) VALUES (?, ?) "
        "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value)),
    )


def get_capacity(db: Database, config: Config) -> int:
    """The capacity an Admin set, else ``server.capacity`` from the config, else 3."""
    configured = config.server.capacity
    return int(_get(db, "capacity", DEFAULT_CAPACITY if configured is None else configured))


def set_capacity(db: Database, n: int) -> None:
    if isinstance(n, bool) or not isinstance(n, int) or not MIN_CAPACITY <= n <= MAX_CAPACITY:
        raise ValueError(f"capacity must be a whole number from {MIN_CAPACITY} to {MAX_CAPACITY}")
    _put(db, "capacity", n)


def next_item_number(db: Database) -> int:
    """The next work item number (CB-<n>); one sequence per server, starting at 1."""
    with db.transaction():
        n = int(_get(db, "item_counter", 0)) + 1
        _put(db, "item_counter", n)
    return n


def repo_settings(db: Database, repo_id: str) -> RepoSettings:
    return store.get(db, RepoSettings, repo_id) or RepoSettings(repo_id=repo_id)


def save_repo_settings(db: Database, s: RepoSettings) -> None:
    if store.get(db, RepoSettings, s.repo_id) is None:
        store.insert(db, s)
    else:
        store.update(db, s)
