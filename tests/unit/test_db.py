from __future__ import annotations

import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from stedra.access import integrations
from stedra.access.models import RepoIntegration
from stedra.core.db import Database, SqliteDatabase, _statements, format_ts, open_database
from stedra.core.home import Home
from stedra.core.models import Repo, Run
from stedra.core.store import get, insert

EXPECTED_TABLES = {
    "repos",
    "meta",
    "features",
    "runs",
    "step_execs",
    "hook_execs",
    "locks",
    "schema_migrations",
    "users",
    "repo_members",
    "audit",
    "repo_settings",
    "server_settings",
    "work_items",
    "foundation_sessions",
    "session_items",
    "foundation_turns",
    "foundation_run_artifact_cleanup",
    "grill_sessions",
    "grill_turns",
    "grill_events",
    "grill_attachments",
    "work_item_import_requests",
    "repo_integrations",
}


def _tables(db: Database) -> set[str]:
    rows = db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {r[0] for r in rows} - {"sqlite_sequence"}


def test_migrate_creates_schema(db: Database) -> None:
    assert _tables(db) == EXPECTED_TABLES
    assert db.schema_version() == 1
    marker = db.execute(
        "SELECT version, name FROM schema_migrations WHERE version = 0"
    ).fetchone()
    assert marker is not None
    assert marker[0] == 0
    assert marker[1] == "0000_baseline.sql"
    requested_columns = {
        row[1] for row in db.execute("PRAGMA table_info(grill_sessions)").fetchall()
    }
    assert {"requested_engine", "requested_model"} <= requested_columns


def test_migrate_is_idempotent(db: Database, home: Home) -> None:
    assert db.migrate() == 1
    again = open_database(home)
    assert again.migrate() == 1
    assert "work_item_import_requests" in _tables(again)
    count = again.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
    assert count == 2
    again.close()


def test_migrate_allows_incremental_version_after_baseline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = SqliteDatabase(tmp_path / "incremental.db")
    migrations = db._migrations()
    monkeypatch.setattr(
        db,
        "_migrations",
        lambda: [
            *migrations,
            (2, "0002_test.sql", "CREATE TABLE after_baseline (id INTEGER PRIMARY KEY)"),
        ],
    )

    assert db.migrate() == 2
    assert "after_baseline" in _tables(db)
    assert db.schema_version() == 2
    marker = db.execute(
        "SELECT version, name FROM schema_migrations WHERE version = 0"
    ).fetchone()
    assert marker is not None
    assert marker[1] == "0000_baseline.sql"
    db.close()


@pytest.mark.parametrize("version", [1, 30, 31])
def test_migrate_rejects_legacy_schema_without_mutating(tmp_path: Path, version: int) -> None:
    db = SqliteDatabase(tmp_path / f"legacy-{version}.db")
    db.execute("CREATE TABLE preserved (value TEXT NOT NULL)")
    db.execute("INSERT INTO preserved VALUES ('keep')")
    db.schema_version()
    db.execute(
        "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, 'now')",
        (version, f"{version:04d}_old.sql"),
    )

    with pytest.raises(RuntimeError, match="Legacy database schema version"):
        db.migrate()

    assert db.execute("SELECT value FROM preserved").fetchone()[0] == "keep"
    assert db.schema_version() == version
    db.close()


@pytest.mark.parametrize("has_empty_migration_table", [False, True])
def test_migrate_rejects_unversioned_schema_without_mutating(
    tmp_path: Path, has_empty_migration_table: bool
) -> None:
    db = SqliteDatabase(tmp_path / f"unversioned-{has_empty_migration_table}.db")
    db.execute("CREATE TABLE preserved (value TEXT NOT NULL)")
    db.execute("INSERT INTO preserved VALUES ('keep')")
    if has_empty_migration_table:
        db.execute(
            "CREATE TABLE schema_migrations ("
            "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
        )
    tables_before = _tables(db)

    with pytest.raises(RuntimeError, match="unversioned database"):
        db.migrate()

    assert db.execute("SELECT value FROM preserved").fetchone()[0] == "keep"
    assert _tables(db) == tables_before
    db.close()


def test_migrate_rejects_newer_schema_version(tmp_path: Path) -> None:
    db = SqliteDatabase(tmp_path / "newer.db")
    db.schema_version()
    db.execute(
        "INSERT INTO schema_migrations (version, name, applied_at) "
        "VALUES (0, '0000_baseline.sql', 'now')"
    )
    db.execute(
        "INSERT INTO schema_migrations (version, name, applied_at) "
        "VALUES (32, '0032_future.sql', 'now')"
    )

    with pytest.raises(RuntimeError, match="schema version 32.*newer"):
        db.migrate()

    assert db.schema_version() == 32
    db.close()








def test_repo_integration_round_trip_and_delete_preserve_imported_work_item(
    tmp_path: Path,
) -> None:
    db = SqliteDatabase(tmp_path / "repo-integrations.db")
    db.migrate()
    db.execute("INSERT INTO repos (id, name, path, created_at) VALUES ('r', 'r', '/r', 'now')")
    first = RepoIntegration(
        repo_id="r",
        kind="jira",
        name="Engineering",
        config={"project": "ENG"},
        secret_env="STEDRA_INTEGRATION_JIRA_TOKEN",
    )
    second = RepoIntegration(repo_id="r", kind="jira", name="Support", config={"project": "SUP"})
    integrations.save(db, first)
    integrations.save(db, second)
    db.execute(
        "INSERT INTO work_items "
        "(id, number, repo_id, type, title, spec, source, source_integration_id, created_by, "
        "created_at, updated_at) "
        "VALUES ('CB-1', 1, 'r', 'feature', 'Imported', 'Build it', 'jira', ?, 'Ana', "
        "'now', 'now')",
        (first.id,),
    )

    assert first.id.startswith("int_")
    assert integrations.get_for_repo(db, "r", first.id) == first
    assert {item.id for item in integrations.list_for_repo(db, "r")} == {first.id, second.id}
    assert integrations.delete_for_repo(db, "r", first.id)
    imported = db.execute(
        "SELECT source, source_integration_id FROM work_items WHERE id = 'CB-1'"
    ).fetchone()
    assert imported is not None and imported["source"] == "jira"
    assert imported["source_integration_id"] == first.id
    assert integrations.get_for_repo(db, "r", first.id) is None
    db.close()


def test_repo_integration_cascades_when_project_is_deleted(tmp_path: Path) -> None:
    db = SqliteDatabase(tmp_path / "repo-integration-cascade.db")
    db.migrate()
    db.execute("INSERT INTO repos (id, name, path, created_at) VALUES ('r', 'r', '/r', 'now')")
    integration = RepoIntegration(
        repo_id="r",
        kind="github",
        name="Repository",
        config={"repository": "org/project"},
    )
    integrations.save(db, integration)

    db.execute("DELETE FROM repos WHERE id = 'r'")

    assert integrations.list_for_repo(db, "r") == []
    db.close()














def test_run_restored_from_lineage_round_trips(db: Database) -> None:
    insert(db, Repo(id="repo", name="repo", path="/repo"))
    insert(db, Run(id="source", repo_id="repo", workflow_id="brainstorming", workflow_version="1"))
    insert(
        db,
        Run(
            id="continuation",
            repo_id="repo",
            workflow_id="brainstorming",
            workflow_version="1",
            restored_from_run_id="source",
        ),
    )

    restored = get(db, Run, "continuation")

    assert restored is not None
    assert restored.restored_from_run_id == "source"
    assert restored.parent_run_id is None


def test_pragmas(db: Database) -> None:
    assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_transaction_rollback(db: Database) -> None:
    with pytest.raises(RuntimeError), db.transaction() as conn:
        conn.execute(
            "INSERT INTO repos (id, name, path, created_at) VALUES ('r1', 'a', '/a', 'now')"
        )
        raise RuntimeError("boom")
    assert db.execute("SELECT COUNT(*) FROM repos").fetchone()[0] == 0


def test_nested_transaction_savepoint(db: Database) -> None:
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO repos (id, name, path, created_at) VALUES ('r1', 'a', '/a', 'now')"
        )
        with pytest.raises(RuntimeError), db.transaction() as inner:
            inner.execute(
                "INSERT INTO repos (id, name, path, created_at) VALUES ('r2', 'b', '/b', 'now')"
            )
            raise RuntimeError("inner")
    ids = [r[0] for r in db.execute("SELECT id FROM repos").fetchall()]
    assert ids == ["r1"]


def test_statements_split_on_semicolons_and_skip_comments() -> None:
    script = "-- header; with semicolon\nCREATE TABLE t (a INT); -- trailing\nDROP TABLE t;\n"
    assert _statements(script) == ["CREATE TABLE t (a INT)", "DROP TABLE t"]


def test_timestamps_have_one_fixed_form() -> None:
    assert format_ts(datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)) == "2026-01-02T03:04:05.000000Z"
    later = datetime(2026, 1, 2, 3, 4, 5, 1, tzinfo=UTC)
    assert format_ts(datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)) < format_ts(later)


def test_unknown_backend_is_refused(home: Home, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STEDRA_DATABASE_URL", "nosuchdb://x")
    with pytest.raises(RuntimeError, match="Unknown database backend"):
        open_database(home)


_WRITER = """
import sys
from pathlib import Path
from stedra.core.db import SqliteDatabase
db = SqliteDatabase(Path(sys.argv[1]))
db.migrate()
tag = sys.argv[2]
for i in range(150):
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO repos (id, name, path, created_at) VALUES (?, ?, ?, 'now')",
            (f"{tag}{i}", f"{tag}{i}", f"/{tag}/{i}"),
        )
"""


def test_concurrent_writers_from_two_processes(home: Home, tmp_path: Path) -> None:
    script = tmp_path / "writer.py"
    script.write_text(_WRITER)
    procs = [
        subprocess.Popen(
            [sys.executable, str(script), str(home.db_path), tag], stderr=subprocess.PIPE
        )
        for tag in ("a", "b")
    ]
    for proc in procs:
        _, err = proc.communicate(timeout=120)
        assert proc.returncode == 0, err.decode()
    db = SqliteDatabase(home.db_path)
    assert db.execute("SELECT COUNT(*) FROM repos").fetchone()[0] == 300
    db.close()
