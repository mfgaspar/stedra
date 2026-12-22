"""Remove artifact directories for Foundation runs purged by the schema migration."""

from __future__ import annotations

import re
import shutil

from stedra.core.db import Database
from stedra.core.home import Home

_RUN_ID = re.compile(r"[A-Za-z0-9_-]+\Z")


def cleanup_purged_run_artifacts(db: Database, home: Home) -> None:
    """Delete each purged run's direct artifact directory and then its manifest row.

    The manifest stays durable until each deletion succeeds, so startup can safely retry after
    an interrupted cleanup.
    """
    runs_root = home.runs.resolve()
    rows = db.execute(
        "SELECT run_id FROM foundation_run_artifact_cleanup ORDER BY run_id"
    )
    for row in rows:
        run_id = row["run_id"]
        if not isinstance(run_id, str) or not _RUN_ID.fullmatch(run_id):
            raise RuntimeError(f"Refusing unsafe legacy run artifact ID: {run_id!r}")

        target = home.run_dir(run_id)
        if target.parent.resolve() != runs_root:
            raise RuntimeError(f"Refusing run artifact outside configured runs directory: {target}")
        if target.is_symlink():
            target.unlink()
        elif target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()

        with db.transaction():
            db.execute(
                "DELETE FROM foundation_run_artifact_cleanup WHERE run_id = ?",
                (run_id,),
            )
