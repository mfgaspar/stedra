from __future__ import annotations

import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

from compose.access import integrations
from compose.access.models import RepoIntegration, RepoSettings
from compose.core.db import Database, SqliteDatabase, _statements, format_ts, open_database
from compose.core.home import Home
from compose.core.models import Feature, Repo, Run, RunStatus
from compose.core.store import get, insert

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
    assert db.schema_version() == 30


def test_migrate_is_idempotent(db: Database, home: Home) -> None:
    assert db.migrate() == 30
    again = open_database(home)
    assert again.migrate() == 30
    assert "work_item_import_requests" in _tables(again)
    count = again.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
    assert count == 30
    again.close()


def test_project_backlog_providers_migration_retires_existing_selections(
    tmp_path: Path,
) -> None:
    db = SqliteDatabase(tmp_path / "project-sources.db")
    migrations = db._migrations()
    before_project_sources = [migration for migration in migrations if migration[0] <= 27]
    db._migrations = lambda: before_project_sources  # type: ignore[method-assign]
    assert db.migrate() == 27
    db.execute("INSERT INTO repos (id, name, path, created_at) VALUES ('r', 'r', '/r', 'now')")
    db.execute("INSERT INTO repo_settings (repo_id) VALUES ('r')")

    db._migrations = lambda: migrations  # type: ignore[method-assign]
    assert db.migrate() == 30
    saved = db.execute(
        "SELECT backlog_providers_json FROM repo_settings WHERE repo_id = 'r'"
    ).fetchone()
    assert saved is not None and saved["backlog_providers_json"] == "[]"
    db.close()


def test_project_integrations_migration_and_legacy_allowlist_retirement(
    tmp_path: Path,
) -> None:
    db = SqliteDatabase(tmp_path / "project-integrations.db")
    migrations = db._migrations()
    before_integrations = [migration for migration in migrations if migration[0] <= 28]
    db._migrations = lambda: before_integrations  # type: ignore[method-assign]
    assert db.migrate() == 28
    db.execute("INSERT INTO repos (id, name, path, created_at) VALUES ('r', 'r', '/r', 'now')")
    db.execute(
        "INSERT INTO repo_settings (repo_id, backlog_providers_json) VALUES ('r', '[\"jira\"]')"
    )
    db.execute(
        "INSERT INTO work_items "
        "(id, number, repo_id, type, title, spec, created_by, created_at, updated_at) "
        "VALUES ('CB-1', 1, 'r', 'feature', 'Imported', 'Build it', 'Ana', 'now', 'now')"
    )

    db._migrations = lambda: migrations  # type: ignore[method-assign]
    assert db.migrate() == 30

    columns = {row["name"] for row in db.execute("PRAGMA table_info(repo_integrations)").fetchall()}
    assert {
        "id",
        "repo_id",
        "kind",
        "name",
        "config_json",
        "secret_env",
        "created_at",
        "updated_at",
    } <= columns
    item = db.execute("SELECT source_integration_id FROM work_items WHERE id = 'CB-1'").fetchone()
    assert item is not None and item["source_integration_id"] is None
    legacy_selection = db.execute(
        "SELECT backlog_providers_json FROM repo_settings WHERE repo_id = 'r'"
    ).fetchone()
    assert legacy_selection is not None and legacy_selection["backlog_providers_json"] == "[]"
    assert db.execute("SELECT COUNT(*) FROM repo_integrations").fetchone()[0] == 0
    assert "backlog_providers" not in RepoSettings.model_fields
    db.close()


def test_webhook_work_item_source_migration_preserves_existing_provenance(
    tmp_path: Path,
) -> None:
    db = SqliteDatabase(tmp_path / "webhook-work-item-source.db")
    migrations = db._migrations()
    before_webhook_source = [migration for migration in migrations if migration[0] <= 29]
    db._migrations = lambda: before_webhook_source  # type: ignore[method-assign]
    assert db.migrate() == 29
    db.execute("INSERT INTO repos (id, name, path, created_at) VALUES ('r', 'r', '/r', 'now')")
    db.execute(
        "INSERT INTO work_items "
        "(id, number, repo_id, type, title, spec, source, source_url, source_integration_id, "
        "created_by, created_at, updated_at) "
        "VALUES ('CB-1', 1, 'r', 'feature', 'Imported', 'Build it', 'rest', "
        "'https://planning.example.test/1', 'old-connection', 'Ana', 'now', 'now')"
    )

    db._migrations = lambda: migrations  # type: ignore[method-assign]
    assert db.migrate() == 30
    db.execute(
        "INSERT INTO work_items "
        "(id, number, repo_id, type, title, spec, source, source_integration_id, created_by, "
        "created_at, updated_at) "
        "VALUES ('CB-2', 2, 'r', 'feature', 'Webhook import', 'Build it', 'webhook', "
        "'connection', 'Ana', 'now', 'now')"
    )

    rows = db.execute(
        "SELECT source, source_url, source_integration_id FROM work_items ORDER BY number"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("rest", "https://planning.example.test/1", "old-connection"),
        ("webhook", None, "connection"),
    ]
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
        secret_env="COMPOSE_INTEGRATION_JIRA_TOKEN",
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


def test_source_url_migration_defaults_existing_work_items_to_null(tmp_path: Path) -> None:
    db = SqliteDatabase(tmp_path / "source-url.db")
    migrations = db._migrations()
    before_source_url = [migration for migration in migrations if migration[0] <= 26]
    db._migrations = lambda: before_source_url  # type: ignore[method-assign]
    assert db.migrate() == 26
    db.execute("INSERT INTO repos (id, name, path, created_at) VALUES ('r', 'r', '/r', 'now')")
    db.execute(
        "INSERT INTO work_items "
        "(id, number, repo_id, type, title, spec, created_by, created_at, updated_at) "
        "VALUES ('CB-1', 1, 'r', 'feature', 'Old item', 'Build it', 'Ana', 'now', 'now')"
    )

    db._migrations = lambda: migrations  # type: ignore[method-assign]
    assert db.migrate() == 30
    row = db.execute("SELECT source_url FROM work_items WHERE id = 'CB-1'").fetchone()
    assert row is not None
    assert row["source_url"] is None
    db.close()


def test_grill_coverage_mode_migration_defaults_existing_sessions_to_optional(
    tmp_path: Path,
) -> None:
    db = SqliteDatabase(tmp_path / "grill-coverage.db")
    migrations = db._migrations()
    before_coverage_mode = [migration for migration in migrations if migration[0] <= 20]
    db._migrations = lambda: before_coverage_mode  # type: ignore[method-assign]
    assert db.migrate() == 20
    db.execute("INSERT INTO repos (id, name, path, created_at) VALUES ('r', 'r', '/r', 'now')")
    db.execute(
        "INSERT INTO grill_sessions "
        "(id, repo_id, status, intention, preset, engine, branch, worktree_path, created_at) "
        "VALUES ('old-grill', 'r', 'active', 'Build a project', 'minimum', 'copilot', "
        "'branch', '/worktree', 'now')"
    )

    db._migrations = lambda: migrations  # type: ignore[method-assign]
    assert db.migrate() == 30
    row = db.execute(
        "SELECT coverage_mode FROM grill_sessions WHERE id = 'old-grill'"
    ).fetchone()
    assert row is not None
    assert row["coverage_mode"] == "optional"
    db.close()


def test_grill_custom_document_paths_migration_defaults_existing_sessions_to_null(
    tmp_path: Path,
) -> None:
    db = SqliteDatabase(tmp_path / "grill-custom-paths.db")
    migrations = db._migrations()
    before_custom_paths = [migration for migration in migrations if migration[0] <= 21]
    db._migrations = lambda: before_custom_paths  # type: ignore[method-assign]
    assert db.migrate() == 21
    db.execute("INSERT INTO repos (id, name, path, created_at) VALUES ('r', 'r', '/r', 'now')")
    db.execute(
        "INSERT INTO grill_sessions "
        "(id, repo_id, status, intention, preset, coverage_mode, engine, branch, "
        "worktree_path, created_at) "
        "VALUES ('old-grill', 'r', 'active', 'Build a project', 'minimum', 'optional', "
        "'copilot', 'branch', '/worktree', 'now')"
    )

    db._migrations = lambda: migrations  # type: ignore[method-assign]
    assert db.migrate() == 30
    row = db.execute(
        "SELECT custom_document_paths_json FROM grill_sessions WHERE id = 'old-grill'"
    ).fetchone()
    assert row is not None
    assert row["custom_document_paths_json"] is None
    db.close()


def test_migration_keeps_existing_unstarted_items_queued(tmp_path: Path) -> None:
    db = SqliteDatabase(tmp_path / "old.db")
    db.schema_version()
    for version, name, sql in db._migrations():
        if version == 12:
            break
        for statement in _statements(sql):
            db.execute(statement)
        db.execute(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, 'now')",
            (version, name),
        )
    db.execute("INSERT INTO repos (id, name, path, created_at) VALUES ('r', 'r', '/r', 'now')")
    db.execute(
        "INSERT INTO work_items "
        "(id, number, repo_id, type, title, spec, created_by, created_at, updated_at) "
        "VALUES ('CB-1', 1, 'r', 'feature', 'Old item', 'Build it', 'Ana', 'now', 'now')"
    )
    assert db.migrate() == 30
    assert db.execute("SELECT queued FROM work_items WHERE id = 'CB-1'").fetchone()[0] == 1
    db.close()


def test_legacy_foundation_migration_removes_only_root_run_tree(tmp_path: Path) -> None:
    from compose.access import audit

    db = SqliteDatabase(tmp_path / "legacy.db")
    migrations = db._migrations()
    db._migrations = lambda: [m for m in migrations if m[0] <= 17]  # type: ignore[method-assign]
    assert db.migrate() == 17
    db._migrations = lambda: migrations  # type: ignore[method-assign]

    repo = insert(db, Repo(id="repo", name="repo", path="/repo"))
    feature = insert(
        db,
        Feature(
            id="feature",
            repo_id=repo.id,
            number=1,
            slug="feature",
            name="feature",
            branch="feature",
        ),
    )
    root = insert(
        db,
        Run(
            id="foundation-root",
            repo_id=repo.id,
            workflow_id="brainstorming",
            workflow_version="1",
            status=RunStatus.COMPLETED,
        ),
    )
    child = insert(
        db,
        Run(
            id="foundation-child",
            repo_id=repo.id,
            workflow_id="fidelity",
            workflow_version="1",
            status=RunStatus.COMPLETED,
            parent_run_id=root.id,
        ),
    )
    feature_foundation = insert(
        db,
        Run(
            id="feature-foundation",
            repo_id=repo.id,
            feature_id=feature.id,
            workflow_id="fidelity",
            workflow_version="1",
        ),
    )
    feature_run = insert(
        db,
        Run(
            id="feature-run",
            repo_id=repo.id,
            feature_id=feature.id,
            workflow_id="automated",
            workflow_version="1",
        ),
    )
    db.execute(
        "INSERT INTO step_execs (id, run_id, step_id, step_type, status) "
        "VALUES ('foundation-step', ?, 'draft', 'agent', 'completed')",
        (root.id,),
    )
    db.execute(
        "INSERT INTO hook_execs "
        "(id, run_id, event, hook_index, kind, name, status) "
        "VALUES ('foundation-hook', ?, 'before_run', 0, 'command', 'hook', 'completed')",
        (root.id,),
    )

    for session_id in ("linked-empty", "linked-turn", "unrelated-empty"):
        db.execute(
            "INSERT INTO foundation_sessions (id, repo_id, status, created_at) "
            "VALUES (?, ?, 'archived', 'now')",
            (session_id, repo.id),
        )
    for item_id, session_id, run_id in (
        ("legacy-item-empty", "linked-empty", child.id),
        ("legacy-item-turn", "linked-turn", root.id),
    ):
        db.execute(
            "INSERT INTO session_items (id, session_id, seq, kind, at, run_id) "
            "VALUES (?, ?, 1, 'chapter_started', 'now', ?)",
            (item_id, session_id, run_id),
        )
    db.execute(
        "INSERT INTO foundation_turns "
        "(id, session_id, seq, key, status, payload_json, created_at, updated_at) "
        "VALUES ('sdk-turn', 'linked-turn', 1, 'sdk-turn', 'completed', '{}', 'now', 'now')"
    )
    audit.record(
        db,
        actor_id="person",
        actor_name="Person",
        action="legacy_foundation_run",
        repo_id=repo.id,
        run_id=root.id,
    )

    assert db.migrate() == 30

    remaining = {row["id"] for row in db.execute("SELECT id FROM runs")}
    assert remaining == {feature_foundation.id, feature_run.id}
    assert db.execute("SELECT COUNT(*) FROM step_execs").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM hook_execs").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM session_items").fetchone()[0] == 0
    assert {
        row["id"] for row in db.execute("SELECT id FROM foundation_sessions")
    } == {"linked-turn", "unrelated-empty"}
    assert db.execute("SELECT COUNT(*) FROM foundation_turns").fetchone()[0] == 1
    audited = db.execute("SELECT run_id FROM audit WHERE action = 'legacy_foundation_run'")
    assert audited.fetchone()[0] == root.id
    assert {
        row["run_id"] for row in db.execute("SELECT run_id FROM foundation_run_artifact_cleanup")
    } == {root.id, child.id}
    db.close()


def test_fidelity_migration_renames_stored_workflow_and_chat(tmp_path: Path) -> None:
    db = SqliteDatabase(tmp_path / "previous.db")
    packaged = db._migrations()
    db._migrations = lambda: packaged[:16]  # type: ignore[method-assign]
    assert db.migrate() == 16
    db.execute("INSERT INTO repos (id, name, path, created_at) VALUES ('r', 'r', '/r', 'now')")
    insert(db, Run(id="old", repo_id="r", workflow_id="consolidation", workflow_version="1"))
    db.execute(
        "INSERT INTO foundation_sessions (id, repo_id, status, created_at) "
        "VALUES ('s', 'r', 'active', 'now')"
    )
    db.execute(
        "INSERT INTO session_items (id, session_id, seq, kind, at, payload_json) "
        "VALUES ('chapter', 's', 1, 'chapter_started', 'now', "
        """'{"phase":"fidelity_consolidation"}')"""
    )
    db.execute(
        "INSERT INTO foundation_turns "
        "(id, session_id, seq, key, status, payload_json, created_at, updated_at) "
        "VALUES ('turn', 's', 1, 'k', 'completed', "
        """'{"phase":"fidelity_consolidation","skill":"foundation-chat-consolidate"}',"""
        " 'now', 'now')"
    )
    db._migrations = lambda: packaged  # type: ignore[method-assign]
    assert db.migrate() == 30
    assert db.execute("SELECT 1 FROM runs WHERE id = 'old'").fetchone() is None
    assert (
        db.execute(
            "SELECT json_extract(payload_json, '$.phase') FROM session_items WHERE id = 'chapter'"
        ).fetchone()[0]
        == "fidelity"
    )
    assert (
        db.execute(
            "SELECT json_extract(payload_json, '$.skill') FROM foundation_turns WHERE id = 'turn'"
        ).fetchone()[0]
        == "foundation-chat-fidelity"
    )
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
    monkeypatch.setenv("COMPOSE_DATABASE_URL", "nosuchdb://x")
    with pytest.raises(RuntimeError, match="Unknown database backend"):
        open_database(home)


_WRITER = """
import sys
from pathlib import Path
from compose.core.db import SqliteDatabase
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
