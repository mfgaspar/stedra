from __future__ import annotations

from pathlib import Path

import pytest

from stedra.core import foundation_run_cleanup as cleanup
from stedra.core.db import Database
from stedra.core.home import Home


def _manifest(db: Database, *run_ids: str) -> None:
    db.execute(
        "INSERT INTO foundation_run_artifact_cleanup (run_id) VALUES "
        + ", ".join("(?)" for _ in run_ids),
        run_ids,
    )


def test_cleanup_removes_only_purged_run_directories_and_symlinks(
    db: Database, home: Home, tmp_path: Path
) -> None:
    deleted = home.run_dir("run_deleted")
    deleted.mkdir()
    (deleted / "events.jsonl").write_text("{}\n")
    preserved = home.run_dir("run_preserved")
    preserved.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    link = home.run_dir("run_link")
    link.symlink_to(outside, target_is_directory=True)
    _manifest(db, "run_deleted", "run_link")

    cleanup.cleanup_purged_run_artifacts(db, home)
    cleanup.cleanup_purged_run_artifacts(db, home)

    assert not deleted.exists()
    assert preserved.is_dir()
    assert not link.is_symlink()
    assert outside.is_dir()
    assert db.execute("SELECT COUNT(*) FROM foundation_run_artifact_cleanup").fetchone()[0] == 0


def test_cleanup_keeps_failed_manifest_entries_for_retry(
    db: Database, home: Home, monkeypatch: pytest.MonkeyPatch
) -> None:
    completed = home.run_dir("a-completed")
    completed.mkdir()
    retry = home.run_dir("b-retry")
    retry.mkdir()
    _manifest(db, "a-completed", "b-retry")
    real_rmtree = cleanup.shutil.rmtree

    def fail_retry(path: str | Path, *args: object, **kwargs: object) -> None:
        if Path(path).name == "b-retry":
            raise OSError("simulated interruption")
        real_rmtree(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(cleanup.shutil, "rmtree", fail_retry)
        with pytest.raises(OSError, match="simulated interruption"):
            cleanup.cleanup_purged_run_artifacts(db, home)

    assert not completed.exists()
    assert retry.is_dir()
    assert [
        row["run_id"] for row in db.execute("SELECT run_id FROM foundation_run_artifact_cleanup")
    ] == ["b-retry"]

    cleanup.cleanup_purged_run_artifacts(db, home)
    assert not retry.exists()
    assert db.execute("SELECT COUNT(*) FROM foundation_run_artifact_cleanup").fetchone()[0] == 0


def test_cleanup_rejects_path_traversal_without_clearing_manifest(
    db: Database, home: Home, tmp_path: Path
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    _manifest(db, "../outside")

    with pytest.raises(RuntimeError, match="unsafe legacy run artifact ID"):
        cleanup.cleanup_purged_run_artifacts(db, home)

    assert (outside / "keep.txt").read_text() == "keep"
    remaining = db.execute("SELECT run_id FROM foundation_run_artifact_cleanup")
    assert remaining.fetchone()[0] == "../outside"
