"""Publish server-wide workflow YAML without changing built-ins or repo copies."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path
from threading import Lock

from stedra.workflows import loader
from stedra.workflows.schema import ID_RE

_write_lock = Lock()


class WorkflowConflict(Exception):
    """The target exists already or its published content has changed."""


class WorkflowWriteError(Exception):
    """The server could not persist a validated workflow."""


def revision(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _root() -> Path:
    root = loader.user_workflows_dir()
    if root.is_symlink():
        raise WorkflowWriteError("The server workflow directory cannot be a symbolic link")
    return root


def _target(workflow_id: str) -> Path:
    if not re.fullmatch(ID_RE, workflow_id):
        raise loader.WorkflowError("workflow.id must use lowercase letters, digits and hyphens")
    target = _root() / workflow_id
    if target.is_symlink():
        raise WorkflowWriteError(f"Workflow {workflow_id!r} cannot be a symbolic link")
    return target


def _write(path: Path, text: str) -> None:
    name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix=".workflow-", dir=path.parent, delete=False
        ) as temp:
            name = temp.name
            temp.write(text.encode("utf-8"))
            temp.flush()
            os.fsync(temp.fileno())
        os.replace(name, path)
    except OSError as exc:
        raise WorkflowWriteError(f"Could not publish workflow {path.parent.name!r}: {exc}") from exc
    finally:
        if name is not None:
            Path(name).unlink(missing_ok=True)


def create(yaml_text: str, based_on: str) -> loader.LoadedWorkflow:
    definition = loader.parse_workflow(yaml_text, "workflow YAML")
    if not re.fullmatch(ID_RE, based_on):
        raise loader.WorkflowError("based_on must be a built-in workflow ID")
    original = loader.resolve(based_on, None)
    if original.source != "builtin":
        raise loader.WorkflowError("Save as requires a built-in workflow")
    if (
        definition.id == original.id
        or definition.workflow.name == original.definition.workflow.name
    ):
        raise loader.WorkflowError(
            "Change both workflow.id and workflow.name to save a built-in copy"
        )
    target = _target(definition.id)
    with _write_lock:
        if target.exists() or (loader.BUILTIN_DIR / definition.id).exists():
            raise WorkflowConflict(
                f"Workflow {definition.id!r} already exists; choose a different ID"
            )
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.mkdir()
            _write(target / "workflow.yml", yaml_text)
        except FileExistsError as exc:
            raise WorkflowConflict(f"Workflow {definition.id!r} already exists") from exc
        except WorkflowWriteError:
            if target.is_dir() and not any(target.iterdir()):
                target.rmdir()
            raise
        except OSError as exc:
            if target.is_dir() and not any(target.iterdir()):
                target.rmdir()
            raise WorkflowWriteError(
                f"Could not create workflow {definition.id!r}: {exc}"
            ) from exc
    return loader.resolve(definition.id, None)


def update(workflow_id: str, yaml_text: str, expected_revision: str) -> loader.LoadedWorkflow:
    definition = loader.parse_workflow(yaml_text, "workflow YAML")
    if definition.id != workflow_id:
        raise loader.WorkflowError(
            "workflow.id must remain unchanged when updating an installed workflow"
        )
    target = _target(workflow_id)
    if target.is_dir() and any((target / name).is_symlink() for name in loader.DEFINITION_NAMES):
        raise WorkflowWriteError(f"Workflow {workflow_id!r} has a symbolic-link definition")
    with _write_lock:
        loaded = loader.resolve(workflow_id, None)
        if loaded.source != "user":
            raise loader.WorkflowError(
                "Built-in workflows cannot be updated; save as a new workflow"
            )
        if revision(loaded.path.read_bytes()) != expected_revision:
            raise WorkflowConflict(
                f"Workflow {workflow_id!r} changed since it was opened; reload before publishing"
            )
        _write(loaded.path, yaml_text)
    return loader.resolve(workflow_id, None)


def remove(workflow_id: str, expected_revision: str) -> None:
    target = _target(workflow_id)
    if (loader.BUILTIN_DIR / workflow_id).is_dir():
        raise loader.WorkflowError("Built-in workflows cannot be deleted")
    if target.is_dir() and any((target / name).is_symlink() for name in loader.DEFINITION_NAMES):
        raise WorkflowWriteError(f"Workflow {workflow_id!r} has a symbolic-link definition")
    with _write_lock:
        loaded = loader.resolve(workflow_id, None)
        if loaded.source != "user":
            raise loader.WorkflowError("Only server-installed workflows can be deleted")
        if revision(loaded.path.read_bytes()) != expected_revision:
            raise WorkflowConflict(
                f"Workflow {workflow_id!r} changed since it was opened; reload before deleting"
            )
        try:
            shutil.rmtree(target)
        except OSError as exc:
            raise WorkflowWriteError(f"Could not delete workflow {workflow_id!r}: {exc}") from exc
