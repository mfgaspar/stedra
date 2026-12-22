"""Helpers for mapping user-facing build descriptions to workflow inputs."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from compose.runner.errors import InputError
from compose.workflows.schema import InputType, Workflow


def build_description_inputs(
    definition: Workflow, description: str, inputs: Mapping[str, Any] | None
) -> dict[str, Any]:
    """Put a build description in the workflow's first required string input."""
    name = next(
        (
            name
            for name, spec in definition.inputs.items()
            if spec.required and spec.type is InputType.STRING
        ),
        None,
    )
    if name is None:
        raise InputError(
            f"Workflow {definition.id} has no required string input to take the description;"
            " use sted run with -i instead"
        )
    given = dict(inputs or {})
    if name in given:
        raise InputError(f"Input {name!r} is the build description; don't also give it as input")
    return {**given, name: description}
