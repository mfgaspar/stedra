"""Reading a repo's files for display: from a checkout, or from a commit, safely.

Paths are repo-relative POSIX paths. A path that leaves the checkout (``..``, an absolute
path, a symlink pointing out) or goes into ``.git`` is refused with :class:`FileError`.
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from stedra.repos import git

MAX_TEXT_BYTES = 512 * 1024  # longer files are cut here (``truncated``)
MAX_COUNTED_BYTES = 32 * 1024 * 1024  # lines of a larger new file are not counted
DOCUMENT_FOLDERS = ("docs/", "specs/", ".intention/", ".clarity/", ".stedra/memory/")
DOCUMENT_EXTENSIONS = (
    ".md", ".markdown", ".txt", ".rst", ".adoc", ".pdf", ".docx", ".csv", ".json", ".yaml",
    ".yml", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp",
)  # fmt: skip


def is_document(path: str) -> bool:
    return path.lower().endswith(DOCUMENT_EXTENSIONS) and (
        "/" not in path or path.startswith(DOCUMENT_FOLDERS)
    )


def document_paths(root: Path) -> list[str]:
    """Tracked and unignored document files in a checkout, excluding symlinks."""
    raw = git.run_git(
        root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"
    ).stdout
    return [
        path
        for path in sorted(set(filter(None, raw.split("\0"))))
        if is_document(path) and not (root / path).is_symlink() and (root / path).is_file()
    ]


class FileError(ValueError):
    """The path can't be read (outside the checkout, into .git, or not a file)."""


@dataclass(frozen=True)
class FileContent:
    path: str
    source: str  # where it was read: "worktree", "branch" or "base"
    size: int
    binary: bool
    truncated: bool
    text: str | None

    def json(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "source": self.source,
            "size": self.size,
            "binary": self.binary,
            "truncated": self.truncated,
            "text": self.text,
        }


def clean_path(path: str) -> str:
    """``path`` as a normalized repo-relative POSIX path; FileError if it can't be one."""
    raw = path.strip().replace("\\", "/")
    pure = PurePosixPath(raw)
    if not raw or pure.is_absolute() or any(part in ("..", "") for part in raw.split("/")):
        raise FileError(f"{path!r} isn't a path inside the project")
    if pure.parts[0] == ".git":
        raise FileError(f"{path!r} is inside .git")
    return pure.as_posix()


def count_lines(path: Path) -> int | None:
    """Lines in a regular file; None for a binary, unreadable or special one, a symbolic link
    (it can lead anywhere) and one larger than :data:`MAX_COUNTED_BYTES`."""
    # O_NONBLOCK: opening a FIFO must not wait for a writer
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    lines, last, left = 0, b"\n", MAX_COUNTED_BYTES
    try:
        if path.is_symlink():
            return None
        with open(os.open(path, flags | getattr(os, "O_BINARY", 0)), "rb") as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_COUNTED_BYTES:
                return None
            while left > 0 and (chunk := f.read(min(left, 1024 * 1024))):
                if left == MAX_COUNTED_BYTES and b"\0" in chunk[:8192]:
                    return None
                lines += chunk.count(b"\n")
                last, left = chunk[-1:], left - len(chunk)
    except OSError:
        return None
    return lines + (last != b"\n")


def _decode(data: bytes, *, path: str, source: str, size: int) -> FileContent:
    head = data[:MAX_TEXT_BYTES]
    if b"\0" in head[:8192]:
        return FileContent(path, source, size, binary=True, truncated=False, text=None)
    text = head.decode("utf-8", errors="replace")
    return FileContent(path, source, size, False, size > MAX_TEXT_BYTES, text)


def read_checkout(root: Path, path: str, *, source: str = "worktree") -> FileContent | None:
    """The file at ``path`` in the checkout ``root``, or None when there is no such file."""
    rel = clean_path(path)
    base = root.resolve()
    target = (root / rel).resolve()
    if not target.is_relative_to(base):
        raise FileError(f"{path!r} leaves the project")
    if not target.is_file():
        return None
    size = target.stat().st_size
    with target.open("rb") as f:
        data = f.read(MAX_TEXT_BYTES + 1)
    return _decode(data, path=rel, source=source, size=size)


def read_commit(repo: Path, ref: str, path: str, *, source: str) -> FileContent | None:
    """The file at ``path`` in the commit ``ref``, or None when the commit doesn't have it."""
    rel = clean_path(path)
    spec = f"{ref}:{rel}"
    kind = git.run_git(repo, "cat-file", "-t", spec, check=False)
    if kind.returncode != 0 or kind.stdout.strip() != "blob":
        return None
    size = int(git.git(repo, "cat-file", "-s", spec))
    proc = git.run_git_bytes(repo, "cat-file", "blob", spec, limit=MAX_TEXT_BYTES + 1)
    return _decode(proc, path=rel, source=source, size=size)
