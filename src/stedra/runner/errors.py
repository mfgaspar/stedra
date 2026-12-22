"""Exceptions used to drive and report runs."""

from __future__ import annotations


class RunError(Exception):
    """A run cannot be started, resumed or aborted (user-facing)."""


class InputError(RunError):
    """Inputs are missing or invalid."""


class StepFailed(Exception):
    """A step failed and the run must stop (no ``continue_on_error``)."""

    def __init__(self, step_id: str, error: str) -> None:
        super().__init__(f"step {step_id!r} failed: {error}")
        self.step_id = step_id
        self.error = error


class RunPaused(Exception):
    """The run stops here and waits for input (a gate)."""

    def __init__(self, step_id: str, reason: str) -> None:
        super().__init__(reason)
        self.step_id = step_id
        self.reason = reason


class PausedByPerson(RunPaused):
    """A person asked for a pause; the run stops before the step at ``key``."""

    def __init__(self, step_id: str, key: str, by: str) -> None:
        super().__init__(step_id, f"paused by {by}")
        self.key = key
        self.by = by


class RunAborted(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class RunStopped(Exception):
    """A person stopped the step's engine turn: the step fails (the run can be resumed)."""

    def __init__(self, by: str) -> None:
        super().__init__(f"stopped by {by}")
        self.by = by


class LimitExceeded(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(f"limit_exceeded: {message}")


class RunHookFailed(StepFailed):
    """A required ``before_run`` / ``after_run`` hook failed."""

    def __init__(self, error: str) -> None:
        Exception.__init__(self, error)
        self.step_id = "run"
        self.error = error
