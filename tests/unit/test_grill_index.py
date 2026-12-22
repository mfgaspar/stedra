from __future__ import annotations

from pathlib import Path

from stedra.grill.index import refresh_index


def _doc(root: Path, name: str, text: str) -> None:
    path = root / ".intention" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_index_lists_documents_with_their_front_matter_and_keeps_the_overview(
    tmp_path: Path,
) -> None:
    _doc(
        tmp_path, "summary.md", "---\nstatus: draft\n---\n# Title\n\nA billing engine for shops.\n"
    )
    _doc(
        tmp_path,
        "goal/problem.md",
        "---\nstatus: settled\nsummary: Invoices are late.\n"
        "read_when: any billing change\n---\n# P\n",
    )
    _doc(tmp_path, "decisions/ADR-001-db.md", "# ADR\n\nUse Postgres | always.\n")

    assert refresh_index(tmp_path) is True
    text = (tmp_path / ".intention/index.md").read_text()
    assert "A billing engine for shops." in text  # overview from summary.md
    assert "| `goal/problem.md` | Invoices are late. | any billing change |" in text
    assert "`summary.md`" in text and "*(draft)*" in text
    assert "Use Postgres \\| always." in text and "ADR-001" in text
    assert "`index.md`" not in text.split("## Documents")[1]

    assert refresh_index(tmp_path) is False  # nothing changed
    (tmp_path / ".intention/index.md").write_text(
        text.replace("A billing engine for shops.", "My own overview.")
    )
    _doc(tmp_path, "goal/glossary.md", "# G\n\nTerms.\n")
    assert refresh_index(tmp_path) is True
    again = (tmp_path / ".intention/index.md").read_text()
    assert "My own overview." in again and "`goal/glossary.md`" in again


def test_no_index_without_an_intention_folder(tmp_path: Path) -> None:
    assert refresh_index(tmp_path) is False
    assert not (tmp_path / ".intention").exists()
