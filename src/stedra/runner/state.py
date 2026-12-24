"""Run folder (``$STEDRA_HOME/runs/<run_id>/``) and resumable run state.

Files:
  definition.yml   the exact workflow definition the run started with
  inputs.json      resolved inputs
  state.json       status, progress and outputs needed to resume
  log.jsonl        append-only event log (also tailed by the API)
  steps/<exec id>.json                 one record per step execution (totals, hooks, files, actions)
  steps/<exec id>.actions.jsonl        what the step (or hook) did: messages, tool calls, results
  steps/<exec id>.changes.jsonl        files the step (and each of its hooks) changed
  steps/<exec id>.transcript.jsonl     the engine's whole session
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from stedra.core.blobs import BlobStore, LocalBlobStore
from stedra.core.db import utcnow
from stedra.core.models import RunStatus

ALLOWED_TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.CREATED: frozenset(
        {RunStatus.RUNNING, RunStatus.PAUSED, RunStatus.FAILED, RunStatus.ABORTED}
    ),
    RunStatus.RUNNING: frozenset(
        {RunStatus.COMPLETED, RunStatus.PAUSED, RunStatus.FAILED, RunStatus.ABORTED}
    ),
    RunStatus.PAUSED: frozenset({RunStatus.RUNNING, RunStatus.ABORTED}),
    RunStatus.FAILED: frozenset({RunStatus.RUNNING, RunStatus.ABORTED}),
    RunStatus.COMPLETED: frozenset(),
    RunStatus.ABORTED: frozenset(),
}


class TransitionError(Exception):
    pass


def check_transition(current: RunStatus, new: RunStatus) -> None:
    if new not in ALLOWED_TRANSITIONS[current]:
        raise TransitionError(f"a {current.value} run cannot become {new.value}")


def atomic_write(path: Path, text: str) -> None:
    """Write via a temp file + rename so readers never see a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


@dataclass
class CompletedStep:
    exec_id: str
    step_id: str
    status: str
    result: dict[str, Any]  # what `steps.<id>` evaluates to


@dataclass
class RunState:
    """What a run needs to resume. Keys identify step executions (see ``Scope.key``)."""

    status: str = RunStatus.CREATED.value
    current_step_id: str | None = None
    completed: dict[str, CompletedStep] = field(default_factory=dict)
    execs: dict[str, str] = field(default_factory=dict)  # key -> exec id (reused on resume)
    attempts: dict[str, int] = field(default_factory=dict)
    retry_gates: list[str] = field(default_factory=list)
    children: dict[str, str] = field(default_factory=dict)  # key -> child run id
    gate_choices: dict[str, str] = field(default_factory=dict)  # key -> decision given on resume
    # key -> a person's note given on resume, kept until the next engine step receives it
    messages: dict[str, dict[str, Any]] = field(default_factory=dict)
    # notes a person gave a run paused at a questions step ({text, by}), in order: context
    # for its open questions, never an answer (see steps.questions)
    notes: list[dict[str, Any]] = field(default_factory=list)
    # how many of ``notes`` an engine step has been given (the next command step gets the rest)
    notes_given: int = 0
    snapshots: dict[str, str] = field(default_factory=dict)  # exec id -> tree at step start
    workflow_dir: str | None = None
    workflow_source: str | None = None
    workdir: str | None = None  # where the run works (a repo-scoped run has no feature)
    paused_at: str | None = None
    paused_by: str | None = None  # who paused it, when a person did (not a gate); None on resume
    error: str | None = None
    updated_at: str = ""

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        return data

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> RunState:
        completed = {k: CompletedStep(**v) for k, v in data.get("completed", {}).items()}
        allowed = cls.__dataclass_fields__
        current = {key: value for key, value in data.items() if key in allowed}
        return cls(**{**current, "completed": completed})


class RunFiles:
    def __init__(self, directory: Path) -> None:
        self.dir = directory

    @property
    def definition(self) -> Path:
        return self.dir / "definition.yml"

    @property
    def inputs(self) -> Path:
        return self.dir / "inputs.json"

    @property
    def state(self) -> Path:
        return self.dir / "state.json"

    @property
    def review_scores(self) -> Path:
        return self.dir / "review-scores.json"

    @property
    def log(self) -> Path:
        return self.dir / "log.jsonl"

    @property
    def steps_dir(self) -> Path:
        return self.dir / "steps"

    def create(self, definition_text: str, inputs: dict[str, Any]) -> None:
        self.dir.mkdir(parents=True, exist_ok=False)
        self.steps_dir.mkdir()
        atomic_write(self.definition, definition_text)
        self.write_inputs(inputs)
        self.write_state(RunState())
        self.log.touch()

    def write_inputs(self, inputs: dict[str, Any]) -> None:
        atomic_write(self.inputs, json.dumps(inputs, indent=2, default=str))

    def read_inputs(self) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(self.inputs.read_text())
        return data

    def write_state(self, state: RunState) -> None:
        state.updated_at = utcnow().isoformat()
        atomic_write(self.state, json.dumps(state.to_json(), indent=2, default=str))

    def read_state(self) -> RunState:
        return RunState.from_json(json.loads(self.state.read_text()))

    def write_review_scores(self, scores: dict[str, int]) -> None:
        if scores:
            atomic_write(self.review_scores, json.dumps(scores, sort_keys=True))
        else:
            self.review_scores.unlink(missing_ok=True)

    def read_review_scores(self) -> dict[str, int] | None:
        if not self.review_scores.is_file():
            return None
        scores = json.loads(self.review_scores.read_text())
        return scores or None

    def append_event(self, event: dict[str, Any]) -> None:
        line = json.dumps({"ts": utcnow().isoformat(), **event}, default=str)
        with self.log.open("a") as handle:
            handle.write(line + "\n")

    def read_events(self) -> list[dict[str, Any]]:
        if not self.log.exists():
            return []
        lines = self.log.read_text().splitlines()
        return [json.loads(line) for line in lines if line]

    def transcript(self, exec_id: str) -> Path:
        """The engine's whole session for one step or hook execution."""
        return self.steps_dir / f"{exec_id}.transcript.jsonl"

    @property
    def blobs(self) -> BlobStore:
        """Where detail files are kept (the run folder; swap for an object store)."""
        return LocalBlobStore(self.dir)

    def actions_key(self, owner_id: str) -> str:
        """What a step or hook execution (or ``run``) did, one JSON per line."""
        return f"steps/{owner_id}.actions.jsonl"

    def changes_key(self, step_exec_id: str) -> str:
        """Files one step execution changed, hooks included (each line says which hook)."""
        return f"steps/{step_exec_id}.changes.jsonl"

    def append_jsonl(self, key: str, lines: list[dict[str, Any]]) -> None:
        if lines:
            self.blobs.append_lines(key, [json.dumps(x, default=str) for x in lines])

    def read_jsonl(self, key: str) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for raw in self.blobs.read_lines(key):
            try:
                found.append(json.loads(raw))
            except json.JSONDecodeError:
                continue  # a write cut short by a kill
        return found

    def action_count(self) -> int:
        """Actions recorded so far in this run (they are numbered run-wide)."""
        blobs = self.blobs
        keys = [k for k in blobs.list_keys("steps/") if k.endswith(".actions.jsonl")]
        return sum(len(blobs.read_lines(k)) for k in keys)

    def action_owners(self) -> list[str]:
        keys = self.blobs.list_keys("steps/")
        return [
            k.removeprefix("steps/").removesuffix(".actions.jsonl")
            for k in keys
            if k.endswith(".actions.jsonl")
        ]

    def write_step_record(self, exec_id: str, record: dict[str, Any]) -> None:
        atomic_write(self.steps_dir / f"{exec_id}.json", json.dumps(record, indent=2, default=str))
