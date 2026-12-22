"""Path checks shared by the read-only work-item drafting SDK adapters."""

from pathlib import Path


def is_attachment_path_allowed(path: str, cwd: Path) -> bool:
    """Return whether an existing path resolves inside this draft's attachments directory."""
    attachment_root = cwd / "attachments"
    try:
        if attachment_root.is_symlink():
            return False
        root = attachment_root.resolve(strict=True)
        if not root.is_dir():
            return False
        candidate = Path(path)
        if not candidate.is_absolute():
            candidate = cwd / candidate
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, RuntimeError, ValueError):
        return False
    return resolved.is_file() or resolved.is_dir()
