"""Loading workflow definitions and resolving them by id.

Resolution order for an id: the repo's ``.stedra/workflows/<id>/``, then the user's
``$STEDRA_HOME/workflows/<id>/``, then built-ins.
A path to a ``.yml`` file or a workflow folder is loaded directly.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import httpx
import yaml
from pydantic import ValidationError

from stedra.core.home import home_root
from stedra.workflows.schema import (
    BUILTIN_TRACKING_HOOKS,
    GateStep,
    Workflow,
    WorkflowCallStep,
)

BUILTIN_DIR = Path(__file__).parent / "builtins"
REPO_WORKFLOWS_DIR = Path(".stedra") / "workflows"
DEFINITION_NAMES = ("workflow.yml", "workflow.yaml")
USER_WORKFLOWS_DIRNAME = "workflows"

Source = Literal["builtin", "user", "repo", "file"]
Scope = Literal["repo", "user"]


def user_workflows_dir() -> Path:
    """The user's workflow folder, shared by every repo: ``$STEDRA_HOME/workflows``."""
    return home_root() / USER_WORKFLOWS_DIRNAME


class WorkflowError(Exception):
    """A workflow cannot be found, loaded or installed."""


@dataclass(frozen=True)
class LoadedWorkflow:
    definition: Workflow
    path: Path  # the YAML file
    source: Source

    @property
    def directory(self) -> Path:
        return self.path.parent

    @property
    def id(self) -> str:
        return self.definition.id


def format_validation_error(err: ValidationError) -> list[str]:
    lines: list[str] = []
    for item in err.errors():
        loc = ".".join(str(p) for p in item["loc"])
        msg = str(item["msg"]).removeprefix("Value error, ")
        for line in msg.splitlines():
            lines.append(f"{loc}: {line}" if loc else line)
    return lines


def parse_workflow(text: str, origin: str) -> Workflow:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise WorkflowError(f"{origin}: invalid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise WorkflowError(f"{origin}: a workflow must be a YAML mapping")
    try:
        return Workflow.model_validate(data)
    except ValidationError as exc:
        details = "\n".join(f"  {line}" for line in format_validation_error(exc))
        raise WorkflowError(f"{origin}: invalid workflow:\n{details}") from exc


def definition_file(path: Path) -> Path:
    """The YAML file for a workflow folder or file path."""
    if path.is_dir():
        for name in DEFINITION_NAMES:
            if (path / name).is_file():
                return path / name
        raise WorkflowError(f"{path} has no workflow.yml")
    if path.is_file():
        return path
    raise WorkflowError(f"{path} does not exist")


def load_path(path: Path, source: Source = "file") -> LoadedWorkflow:
    file = definition_file(path.expanduser().resolve())
    definition = parse_workflow(file.read_text(), str(file))
    return LoadedWorkflow(definition, file, source)


def _looks_like_path(ref: str) -> bool:
    return "/" in ref or ref.endswith((".yml", ".yaml")) or ref.startswith(".")


def _candidates(repo_root: Path | None) -> list[tuple[Path, Source]]:
    dirs: list[tuple[Path, Source]] = []
    if repo_root is not None:
        dirs.append((repo_root / REPO_WORKFLOWS_DIR, "repo"))
    dirs.append((user_workflows_dir(), "user"))
    dirs.append((BUILTIN_DIR, "builtin"))
    return dirs


def resolve(ref: str, repo_root: Path | None) -> LoadedWorkflow:
    """Load a workflow by id (repo first, then user, then built-in) or by path."""
    if _looks_like_path(ref):
        return load_path(Path(ref))
    found = find(ref, repo_root)
    if found is None:
        raise WorkflowError(f"No workflow {ref!r} (see `sted workflow list`)")
    return found


_INPUT_REFERENCE = re.compile(r"\binputs\s*(?:\.\s*|\[\s*['\"])([A-Za-z_][\w-]*)")


def gate_inputs(
    definition: Workflow, repo_root: Path | None, _seen: frozenset[str] = frozenset()
) -> set[str]:
    """Inputs of a workflow that answer a gate before it is asked: its own gates'
    ``verdict_input`` and what it passes on to those of the workflows it calls."""
    found: set[str] = set()
    for _, step, _ in definition.iter_steps():
        if isinstance(step, GateStep) and step.verdict_input:
            found.add(step.verdict_input)
        elif isinstance(step, WorkflowCallStep):
            called: set[str] | None = None  # which one is known only at run time
            if "{{" not in step.workflow:
                if step.workflow in _seen:
                    continue
                try:
                    child = resolve(step.workflow, repo_root).definition
                except WorkflowError:
                    continue  # the step fails when it runs
                called = gate_inputs(child, repo_root, _seen | {definition.id})
            for name, value in step.input.items():
                if called is None or name in called:
                    found.update(_INPUT_REFERENCE.findall(str(value)))
    return found


def find(workflow_id: str, repo_root: Path | None) -> LoadedWorkflow | None:
    """Load a workflow by id like :func:`resolve`; ``None`` when no source has it (one that
    exists but doesn't load still raises)."""
    for base, source in _candidates(repo_root):
        folder = base / workflow_id
        if folder.is_dir():
            loaded = load_path(folder, source)
            if loaded.id != workflow_id:
                raise WorkflowError(
                    f"{loaded.path}: workflow.id is {loaded.id!r} but its folder is {workflow_id!r}"
                )
            return loaded
    return None


@dataclass(frozen=True)
class WorkflowListing:
    workflow: LoadedWorkflow | None
    id: str
    source: Source
    shadowed: bool
    error: str | None = None


def list_workflows(repo_root: Path | None) -> list[WorkflowListing]:
    """All workflows; an earlier source shadows a later one with the same id."""
    seen: set[str] = set()
    out: list[WorkflowListing] = []
    for base, source in _candidates(repo_root):
        if not base.is_dir():
            continue
        for folder in sorted(p for p in base.iterdir() if p.is_dir()):
            if not any((folder / n).is_file() for n in DEFINITION_NAMES):
                continue
            shadowed = folder.name in seen
            seen.add(folder.name)
            try:
                loaded = load_path(folder, source)
                out.append(WorkflowListing(loaded, folder.name, source, shadowed))
            except WorkflowError as exc:
                out.append(WorkflowListing(None, folder.name, source, shadowed, str(exc)))
    return out


def install_dir(scope: Scope, repo_root: Path | None) -> Path:
    """Where ``sted workflow add`` installs for a scope."""
    if scope == "user":
        return user_workflows_dir()
    if repo_root is None:
        raise WorkflowError("Run this inside a git repo, or pass --user")
    return repo_root / REPO_WORKFLOWS_DIR


def add_workflow(
    repo_root: Path | None, source: str, *, force: bool = False, scope: Scope = "repo"
) -> LoadedWorkflow:
    """Install a workflow (folder, file or URL of a YAML file) into the repo or user folder."""
    target_root = install_dir(scope, repo_root)
    if source.startswith(("http://", "https://")):
        try:
            response = httpx.get(source, follow_redirects=True, timeout=30)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise WorkflowError(f"Cannot download {source}: {exc}") from exc
        definition = parse_workflow(response.text, source)
        target = target_root / definition.id
        _prepare_target(target, force)
        target.mkdir(parents=True)
        (target / "workflow.yml").write_text(response.text)
    else:
        loaded = load_path(Path(source))
        target = target_root / loaded.id
        if target.resolve() == loaded.directory.resolve():
            raise WorkflowError(f"{source} is already installed")
        _prepare_target(target, force)
        if loaded.path.name in DEFINITION_NAMES and Path(source).expanduser().is_dir():
            shutil.copytree(loaded.directory, target)
        else:
            target.mkdir(parents=True)
            shutil.copy2(loaded.path, target / "workflow.yml")
    return load_path(target, scope)


def _prepare_target(target: Path, force: bool) -> None:
    if target.exists():
        if not force:
            raise WorkflowError(f"Workflow {target.name!r} is already installed; pass --force")
        shutil.rmtree(target)


def remove_workflow(repo_root: Path | None, workflow_id: str, *, scope: Scope = "repo") -> Path:
    base = install_dir(scope, repo_root)
    target = base / workflow_id
    if not target.is_dir():
        if (BUILTIN_DIR / workflow_id).is_dir():
            raise WorkflowError(f"{workflow_id!r} is built in and cannot be removed")
        raise WorkflowError(f"No installed workflow {workflow_id!r} in {base}")
    shutil.rmtree(target)
    return target


def effective_hooks(definition: Workflow) -> list[dict[str, Any]]:
    """Hooks that run, built-in tracking hooks included, as JSON-ready dicts."""
    hooks: list[dict[str, Any]] = []
    if definition.workflow.tracking:
        for b in BUILTIN_TRACKING_HOOKS:
            hooks.append(
                {
                    "event": b.event,
                    "name": b.name,
                    "builtin": True,
                    "position": b.position,
                    "description": b.description,
                }
            )
    for event, specs in definition.hooks.items():
        for spec in specs:
            hooks.append(
                {
                    "event": event,
                    "name": spec.label,
                    "builtin": False,
                    "kind": spec.kind,
                    "priority": spec.priority,
                    "optional": spec.optional,
                    "condition": spec.condition,
                }
            )
    return hooks
