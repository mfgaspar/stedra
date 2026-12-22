from __future__ import annotations

from pathlib import Path

import pytest

from stedra.core.db import Database
from stedra.core.home import Home
from stedra.core.models import Repo
from stedra.grill import documents, store
from stedra.grill.models import GrillSession
from stedra.repos import git, registry


def _repo(db: Database, home: Home, git_repo: Path) -> Repo:
    return registry.add_repo(db, home, str(git_repo))


def _session(db: Database, home: Home, repo: Repo, git_repo: Path) -> GrillSession:
    session_id = "grill_document_test"
    branch = f"intention-foundation/{session_id}"
    worktree = home.worktrees / repo.name / "grill" / session_id
    git.create_branch(git_repo, branch, "main")
    git.worktree_add(git_repo, worktree, branch)
    return store.create_session(
        db,
        repo,
        session_id=session_id,
        by="Root",
        intention="Build a project",
        preset="minimum",
        engine="copilot",
        model="test",
        branch=branch,
        worktree_path=str(worktree),
    )


def test_documents_read_committed_default_branch_when_no_session_exists(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = _repo(db, home, git_repo)
    target = git_repo / ".intention" / "goal" / "problem.md"
    target.parent.mkdir(parents=True)
    target.write_text("# Committed problem\n")
    git.git(git_repo, "add", ".intention/goal/problem.md")
    git.git(git_repo, "commit", "-m", "add foundation document")

    listed = documents.list_documents(home, repo)
    content = documents.read_document(home, repo, ".intention/goal/problem.md")

    assert listed["source"] == "default_branch"
    assert [item["path"] for item in listed["documents"]] == [".intention/goal/problem.md"]
    assert content is not None
    assert content.text == "# Committed problem\n"


def test_documents_refresh_from_the_session_worktree(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = _repo(db, home, git_repo)
    session = _session(db, home, repo, git_repo)
    target = Path(session.worktree_path) / ".intention" / "goal" / "requirements.md"
    target.parent.mkdir(parents=True)
    target.write_text("# Live requirements\n")

    listed = documents.list_documents(home, repo, session)
    content = documents.read_document(home, repo, ".intention/goal/requirements.md", session)

    assert listed["source"] == "worktree"
    assert [item["path"] for item in listed["documents"]] == [".intention/goal/requirements.md"]
    assert content is not None
    assert content.text == "# Live requirements\n"


@pytest.mark.parametrize(
    "path", ["goal/problem.md", ".intention/../outside.md", "/.intention/a.md"]
)
def test_documents_reject_paths_outside_intention(
    db: Database, home: Home, git_repo: Path, path: str
) -> None:
    repo = _repo(db, home, git_repo)
    with pytest.raises(ValueError):
        documents.read_document(home, repo, path)


def test_migrate_foundation_documents_moves_legacy_tree(tmp_path: Path) -> None:
    legacy = tmp_path / ".fidelity"
    document = legacy / "goal" / "problem.md"
    document.parent.mkdir(parents=True)
    document.write_text("# Existing intention\n")

    documents.migrate_foundation_documents(tmp_path)

    assert not legacy.exists()
    assert (tmp_path / ".intention/goal/problem.md").read_text() == "# Existing intention\n"


def test_migrate_foundation_documents_rejects_conflict_without_overwriting(
    tmp_path: Path,
) -> None:
    legacy = tmp_path / ".fidelity"
    canonical = tmp_path / ".intention"
    legacy.mkdir()
    canonical.mkdir()
    (legacy / "old.md").write_text("legacy")
    (canonical / "new.md").write_text("canonical")

    with pytest.raises(documents.GrillDocumentError, match="Both .fidelity and .intention"):
        documents.migrate_foundation_documents(tmp_path)

    assert (legacy / "old.md").read_text() == "legacy"
    assert (canonical / "new.md").read_text() == "canonical"


@pytest.mark.parametrize("legacy_name", [".fidelity", ".intention"])
def test_migrate_foundation_documents_rejects_symlinked_roots(
    tmp_path: Path, legacy_name: str
) -> None:
    target = tmp_path / "target"
    target.mkdir()
    (tmp_path / legacy_name).symlink_to(target, target_is_directory=True)

    with pytest.raises(documents.GrillDocumentError, match="symbolic links"):
        documents.migrate_foundation_documents(tmp_path)

    assert target.is_dir()


def test_migrate_foundation_documents_rejects_symlinked_entries(
    tmp_path: Path,
) -> None:
    legacy = tmp_path / ".fidelity"
    legacy.mkdir()
    (legacy / "linked.md").symlink_to(tmp_path / "outside.md")

    with pytest.raises(documents.GrillDocumentError, match="symbolic links"):
        documents.migrate_foundation_documents(tmp_path)

    assert legacy.is_dir()
    assert not (tmp_path / ".intention").exists()


@pytest.mark.parametrize("name", [".fidelity", ".intention"])
def test_migrate_foundation_documents_rejects_non_directories(tmp_path: Path, name: str) -> None:
    (tmp_path / name).write_text("not a directory")

    with pytest.raises(documents.GrillDocumentError, match="must be a directory"):
        documents.migrate_foundation_documents(tmp_path)

    assert (tmp_path / name).read_text() == "not a directory"


def test_recover_migrates_existing_session_worktrees(
    db: Database, home: Home, git_repo: Path
) -> None:
    repo = _repo(db, home, git_repo)
    session_id = "grill_legacy"
    branch = f"intention-foundation/{session_id}"
    worktree = home.worktrees / repo.name / "grill" / session_id
    git.create_branch(git_repo, branch, "main")
    git.worktree_add(git_repo, worktree, branch)
    legacy_file = worktree / ".fidelity" / "goal" / "problem.md"
    legacy_file.parent.mkdir(parents=True)
    legacy_file.write_text("# Existing document\n")
    store.create_session(
        db,
        repo,
        session_id=session_id,
        by="Root",
        intention="Build a project",
        preset="minimum",
        engine="fake",
        model="test",
        branch=branch,
        worktree_path=str(worktree),
    )
    from stedra.api.app import Server
    from stedra.core.config import Config, DefaultsConfig
    from stedra.engines.fake import FakeEngine
    from stedra.engines.registry import EngineRegistry
    from stedra.grill.coordinator import GrillCoordinator

    coordinator = GrillCoordinator(
        Server(
            home,
            db,
            EngineRegistry({"fake": FakeEngine()}),
            Config(defaults=DefaultsConfig(engine="fake")),
        )
    )

    coordinator.recover()

    assert not legacy_file.exists()
    assert (worktree / ".intention/goal/problem.md").read_text() == "# Existing document\n"


def test_worktree_documents_report_line_changes_against_main(
    db: Database, home: Home, git_repo: Path
) -> None:
    kept = git_repo / ".intention" / "goal" / "problem.md"
    kept.parent.mkdir(parents=True)
    kept.write_text("one\ntwo\nthree\n")
    git.git(git_repo, "add", ".intention")
    git.git(git_repo, "commit", "-m", "add document")
    repo = _repo(db, home, git_repo)
    session = _session(db, home, repo, git_repo)
    worktree = Path(session.worktree_path)
    (worktree / ".intention/goal/problem.md").write_text("one\nTWO\nthree\nfour\n")
    (worktree / ".intention/goal/glossary.md").write_text("a\nb\n")

    listed = {d["path"]: d for d in documents.list_documents(home, repo, session)["documents"]}

    assert listed[".intention/goal/problem.md"]["change"] == {
        "added": 2,
        "removed": 1,
        "new": False,
    }
    assert listed[".intention/goal/glossary.md"]["change"] == {
        "added": 2,
        "removed": 0,
        "new": True,
    }
