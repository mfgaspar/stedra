from __future__ import annotations

from pathlib import Path

from stedra.foundation_context import read_foundation_context


def test_read_foundation_context_reads_committed_intention_documents(
    git_repo: Path, run_git
) -> None:
    document = git_repo / ".intention" / "goal" / "problem.md"
    document.parent.mkdir(parents=True)
    document.write_text("# Problem\nThe service is unreliable.\n")
    run_git(git_repo, "add", ".intention/goal/problem.md")
    run_git(git_repo, "commit", "-m", "add intention document")

    documents = read_foundation_context(git_repo, "specify")

    assert [(item.path, item.content) for item in documents] == [
        ("goal/problem.md", "# Problem\nThe service is unreliable.\n")
    ]


def _commit(git_repo: Path, run_git, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = git_repo / ".intention" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    run_git(git_repo, "add", ".intention")
    run_git(git_repo, "commit", "-m", "add intention documents")


def test_the_index_replaces_the_documents_and_others_are_read_on_request(
    git_repo: Path, run_git
) -> None:
    _commit(
        git_repo,
        run_git,
        {"index.md": "# Index\n", "goal/problem.md": "# Problem\n", "goal/glossary.md": "# G\n"},
    )

    assert [d.path for d in read_foundation_context(git_repo, "specify")] == ["index.md"]
    asked = read_foundation_context(
        git_repo, "plan", documents_wanted=["goal/problem.md", "../secret", "missing.md"]
    )
    assert [d.path for d in asked] == ["index.md", "goal/problem.md"]
    everything = read_foundation_context(git_repo, "specify", everything=True)
    assert "index.md" not in [d.path for d in everything]
