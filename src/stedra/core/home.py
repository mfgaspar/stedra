"""The Stedra home directory (``$STEDRA_HOME``, default ``~/.stedra``)."""

from __future__ import annotations

import os
import stat
import sys
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

HOME_ENV = "STEDRA_HOME"


def home_root() -> Path:
    """Resolve the Stedra home root without creating it."""
    raw = os.environ.get(HOME_ENV)
    root = Path(raw) if raw else Path.home() / ".stedra"
    return root.expanduser().resolve()


@dataclass(frozen=True)
class Home:
    """Well-known locations inside the Stedra home."""

    root: Path

    @property
    def runs(self) -> Path:
        return self.root / "runs"

    @property
    def repos(self) -> Path:
        return self.root / "repos"

    @property
    def worktrees(self) -> Path:
        return self.root / "worktrees"

    @property
    def db_path(self) -> Path:
        return self.root / "stedra.db"

    @property
    def config_path(self) -> Path:
        return self.root / "config.yml"

    def run_dir(self, run_id: str) -> Path:
        return self.runs / run_id


def ensure_home(root: Path | None = None) -> Home:
    """Return the Stedra home, creating its directories if needed.

    The home holds the database, transcripts and checkouts of every project, so only its owner
    may enter it: that also covers the files inside, whatever their own modes are.
    """
    home = Home(root.expanduser().resolve() if root else home_root())
    for path in (home.root, home.runs, home.repos, home.worktrees):
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        _make_private(path)
    return home


def _make_private(folder: Path) -> None:
    """Take away group's and others' access to a folder made with a looser umask."""
    if sys.platform == "win32":  # a profile folder's ACL is the owner's already
        return
    mode = stat.S_IMODE(folder.stat().st_mode)
    if mode & 0o077:
        with suppress(OSError):  # a mounted volume's root can belong to another user
            folder.chmod(mode & 0o700)
