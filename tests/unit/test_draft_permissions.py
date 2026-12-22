from pathlib import Path

from stedra.engines.draft_permissions import is_attachment_path_allowed


def test_attachment_reads_are_confined_to_existing_files_and_directories(tmp_path: Path) -> None:
    attachments = tmp_path / "attachments"
    attachments.mkdir()
    notes = attachments / "notes.md"
    notes.write_text("notes")
    outside = tmp_path / "secret.txt"
    outside.write_text("secret")

    assert is_attachment_path_allowed("attachments/notes.md", tmp_path)
    assert is_attachment_path_allowed(str(attachments), tmp_path)
    assert not is_attachment_path_allowed("attachments/missing.md", tmp_path)
    assert not is_attachment_path_allowed("../secret.txt", tmp_path)
    assert not is_attachment_path_allowed(str(outside), tmp_path)


def test_attachment_reads_reject_symlinks_outside_the_root(tmp_path: Path) -> None:
    attachments = tmp_path / "attachments"
    attachments.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("secret")
    (attachments / "escape.txt").symlink_to(outside)

    assert not is_attachment_path_allowed("attachments/escape.txt", tmp_path)
