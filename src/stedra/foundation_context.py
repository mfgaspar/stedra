"""Committed Foundation documents supplied to ordinary feature and bug work."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from stedra.repos import files, git

MANIFEST = Path(__file__).parent / "assets" / "templates" / "intention" / "manifest.yml"
PURPOSES = frozenset({"specify", "clarify", "plan", "tasks", "implement", "analyze"})
MAX_DOCUMENT_CHARS = 16_000
MAX_CONTEXT_CHARS = 1_000_000  # of all the documents read at once
MAX_DECISIONS = 200
_TOKEN = re.compile(r"[a-z0-9]+")
_GENERIC = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "change",
        "changes",
        "for",
        "feature",
        "has",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "project",
        "the",
        "this",
        "to",
        "when",
        "you",
    }
)
_ADR_PATH = re.compile(r"^decisions/ADR-\d+[^/]*\.md$")


class FoundationTooLarge(ValueError):
    """The documents asked for are too many or too long to read at once."""


@dataclass(frozen=True)
class FoundationDocument:
    path: str
    summary: str
    read_when: str
    content: str


def _manifest() -> dict[str, Any]:
    value = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not isinstance(value.get("documents"), dict):
        raise ValueError(f"{MANIFEST} has no documents mapping")
    return value


def _terms(text: str) -> set[str]:
    return {term for term in _TOKEN.findall(text.lower()) if term not in _GENERIC}


def _condition_matches(read_when: str, context: str) -> bool:
    return bool(_terms(read_when) & _terms(context))


def _include(metadata: dict[str, Any], purpose: str, context: str) -> bool:
    read_at = metadata.get("read_at", [])
    if not isinstance(read_at, list):
        return False
    if purpose in read_at:
        return True
    read_when = str(metadata.get("read_when") or "")
    return bool(read_when and context and _condition_matches(read_when, context))


def _read_document(
    root: Path, ref: str, relative: str, metadata: dict[str, Any]
) -> FoundationDocument | None:
    content = files.read_commit(root, ref, f".intention/{relative}", source="default_branch")
    if content is None or content.binary or content.text is None:
        return None
    text = content.text
    if len(text) > MAX_DOCUMENT_CHARS:
        text = (
            text[:MAX_DOCUMENT_CHARS]
            + "\n\n[Excerpt truncated; request the complete committed document before "
            "relying on omitted content.]"
        )
    return FoundationDocument(
        path=relative,
        summary=str(metadata.get("summary") or ""),
        read_when=str(metadata.get("read_when") or ""),
        content=text,
    )


INDEX = "index.md"
_INDEX_METADATA = {
    "summary": "Every Foundation document with a summary and when to read it.",
    "read_when": "always",
}


def read_foundation_context(
    repo_root: Path,
    purpose: str,
    context: str = "",
    *,
    documents_wanted: list[str] | None = None,
    everything: bool = False,
) -> list[FoundationDocument]:
    """Read Foundation documents from the committed default branch only.

    When the Foundation has an ``index.md`` (the default), return just that index plus any
    ``documents_wanted``: the agent picks what else to read from the index. Without an index,
    or with ``everything``, return the documents the manifest selects for the purpose.
    """
    if purpose not in PURPOSES:
        raise ValueError(f"Unknown Foundation context purpose {purpose!r}")
    root = git.toplevel(repo_root)
    ref = git.default_branch(root)
    if not everything:
        index = _read_document(root, ref, INDEX, _INDEX_METADATA)
        if index is not None:
            found = [index]
            for wanted in dict.fromkeys(documents_wanted or []):
                try:
                    clean = files.clean_path(f".intention/{wanted}").removeprefix(".intention/")
                except files.FileError:
                    continue
                extra = _read_document(root, ref, clean, {}) if clean != INDEX else None
                if extra is not None:
                    found.append(extra)
            return found
    elif documents_wanted:
        raise ValueError("--document cannot be combined with --all")
    manifest = _manifest()
    documents: dict[str, dict[str, Any]] = manifest["documents"]
    selected: dict[str, dict[str, Any]] = {}
    for path, entry in documents.items():
        if not isinstance(entry, dict):
            continue
        metadata = entry.get("memory")
        if isinstance(metadata, dict) and _include(metadata, purpose, context):
            selected[path] = metadata

    memory = manifest.get("memory")
    if isinstance(memory, dict):
        ideas = memory.get("feature_ideas")
        if isinstance(ideas, dict) and _include(ideas, purpose, context):
            selected["feature-ideas.md"] = ideas
        adr = memory.get("adr")
        if isinstance(adr, dict) and _include(adr, purpose, context):
            tree = git.run_git(
                root, "ls-tree", "-r", "--name-only", ref, "--", ".intention/decisions"
            )
            decisions = [
                relative
                for path in tree.stdout.splitlines()
                if _ADR_PATH.fullmatch(relative := path.removeprefix(".intention/"))
            ]
            if len(decisions) > MAX_DECISIONS:
                raise FoundationTooLarge(
                    f"The Foundation has {len(decisions)} decision records; at most"
                    f" {MAX_DECISIONS} can be read at once. Name the ones needed with --document"
                )
            selected.update(dict.fromkeys(decisions, adr))

    found = []
    total = 0
    for relative, metadata in selected.items():
        try:
            clean = files.clean_path(f".intention/{relative}").removeprefix(".intention/")
        except files.FileError:
            continue
        document = _read_document(root, ref, clean, metadata)
        if document is not None:
            found.append(document)
            total += len(document.content)
            if total > MAX_CONTEXT_CHARS:
                raise FoundationTooLarge(
                    f"The selected Foundation documents exceed {MAX_CONTEXT_CHARS} characters."
                    " Name the ones needed with --document"
                )
    return sorted(found, key=lambda document: document.path)
