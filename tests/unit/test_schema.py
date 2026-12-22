from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from stedra.workflows.loader import format_validation_error
from stedra.workflows.schema import (
    CommandStep,
    DoWhileStep,
    GateStep,
    InputSpec,
    InputType,
    PromptStep,
    ShellStep,
    WebhookStep,
    Workflow,
    coerce_input,
)


def wf(steps: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return {"workflow": {"id": "demo", "name": "Demo"}, "steps": steps, **extra}


def errors(data: dict[str, Any]) -> str:
    with pytest.raises(ValidationError) as err:
        Workflow.model_validate(data)
    return "\n".join(format_validation_error(err.value))


def test_minimal() -> None:
    w = Workflow.model_validate(wf([{"id": "a", "command": "stedra-plan"}]))
    assert w.id == "demo"
    assert w.workflow.version == "0.0.0"
    assert w.workflow.tracking is True
    assert isinstance(w.steps[0], CommandStep)


def test_type_inference() -> None:
    w = Workflow.model_validate(
        wf(
            [
                {"id": "a", "command": "x"},
                {"id": "b", "prompt": "hi"},
                {"id": "c", "run": "ls"},
                {"id": "d", "type": "gate", "message": "ok?"},
            ]
        )
    )
    kinds = [type(s) for s in w.steps]
    assert kinds == [CommandStep, PromptStep, ShellStep, GateStep]
    gate = w.steps[3]
    assert isinstance(gate, GateStep) and gate.options == ["approve", "reject"]


def test_webhook_step_validates_nested_expressions_and_credentials() -> None:
    w = Workflow.model_validate(
        wf(
            [
                {
                    "id": "notify",
                    "type": "webhook",
                    "url": "https://example.com/hooks/{{ inputs.channel }}",
                    "payload": {"event": "done", "values": [{"count": "{{ inputs.count }}"}]},
                    "token_env": "WEBHOOK_TOKEN",
                }
            ],
            inputs={"channel": {}, "count": {"type": "number"}},
            hooks={"after_notify": {"run": "true"}},
        )
    )
    assert isinstance(w.steps[0], WebhookStep)
    assert w.steps[0].token_env == "WEBHOOK_TOKEN"
    local = Workflow.model_validate(
        wf(
            [
                {
                    "id": "local",
                    "type": "webhook",
                    "url": "http://localhost:8765/hook",
                    "payload": {},
                }
            ]
        )
    )
    assert isinstance(local.steps[0], WebhookStep)


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"url": "http://example.com/hook", "payload": {}}, "HTTPS"),
        ({"url": "https://user:pass@example.com/hook", "payload": {}}, "credentials"),
        ({"url": "https://example.com/hook#fragment", "payload": {}}, "fragment"),
        ({"url": "file:///tmp/hook", "payload": {}}, "URL"),
        ({"url": "https://example.com/hook", "token_env": "BAD-NAME", "payload": {}}, "token_env"),
        ({"url": "https://example.com/hook"}, "payload"),
        (
            {
                "url": "https://example.com/hook",
                "payload": {"items": [{"id": "{{ inputs.missing }}"}]},
            },
            "unknown input 'missing'",
        ),
    ],
)
def test_invalid_webhook_step(fields: dict[str, Any], message: str) -> None:
    assert message in errors(wf([{"id": "notify", "type": "webhook", **fields}]))


def test_nested_steps_and_walk() -> None:
    w = Workflow.model_validate(
        wf(
            [
                {
                    "id": "loop",
                    "type": "do-while",
                    "max_iterations": 2,
                    "condition": "{{ steps.t.output.exit_code != 0 }}",
                    "steps": [{"id": "t", "run": "pytest"}],
                },
                {
                    "id": "br",
                    "type": "if",
                    "condition": "true",
                    "then": [{"id": "x", "prompt": "p"}],
                    "else": [{"id": "y", "prompt": "q"}],
                },
                {
                    "id": "sw",
                    "type": "switch",
                    "expression": "{{ 'a' }}",
                    "cases": {"a": [{"id": "ca", "run": "true"}]},
                    "default": [{"id": "cd", "run": "true"}],
                },
                {
                    "id": "fan",
                    "type": "fan-out",
                    "items": "{{ [1] }}",
                    "step": {"id": "each", "run": "echo {{ item }}"},
                },
                {
                    "id": "join",
                    "type": "fan-in",
                    "wait_for": ["fan"],
                    "output": {"n": "{{ fan_in.results | length }}"},
                },
            ]
        )
    )
    assert isinstance(w.steps[0], DoWhileStep)
    assert w.step_ids() == {"loop", "t", "br", "x", "y", "sw", "ca", "cd", "fan", "each", "join"}
    inside = {s.id: f for _, s, f in w.iter_steps()}
    assert inside["each"] is True and inside["t"] is False


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (wf([]), "at least 1 item"),
        (wf([{"id": "a", "command": "x"}, {"id": "a", "command": "y"}]), "duplicate step id 'a'"),
        (wf([{"id": "run", "command": "x"}]), "reserved"),
        (wf([{"id": "a:b", "command": "x"}]), "should match pattern"),
        (wf([{"id": "a", "command": "x", "bogus": 1}]), "Extra inputs are not permitted"),
        (wf([{"id": "a", "type": "nope"}]), "does not match any of the expected tags"),
        (
            wf(
                [
                    {
                        "id": "w",
                        "type": "while",
                        "condition": "true",
                        "steps": [{"id": "x", "run": "a"}],
                    }
                ]
            ),
            "max_iterations",
        ),
        (wf([{"id": "s", "run": "echo {{ x }}", "strict": True}]), "strict shell steps"),
        (
            wf([{"id": "g", "type": "gate", "message": "m", "verdict_input": "v"}]),
            "'v' is not a declared input",
        ),
        (
            wf([{"id": "g", "type": "gate", "message": "m", "options": ["a", "a"]}]),
            "unique",
        ),
        (wf([{"id": "f", "type": "fan-in", "wait_for": ["ghost"]}]), "unknown step 'ghost'"),
        (wf([{"id": "c", "type": "workflow", "workflow": "demo"}]), "cannot call itself"),
        (wf([{"id": "a", "prompt": "{{ inputs.nope }}"}]), "unknown input 'nope'"),
        (wf([{"id": "a", "prompt": "{{ steps.ghost.output }}"}]), "unknown step 'ghost'"),
        (wf([{"id": "a", "prompt": "{{ input.spec }}"}]), "unknown name 'input'"),
        (wf([{"id": "a", "prompt": "{{ item }}"}]), "only available inside a fan-out"),
        (wf([{"id": "a", "prompt": "{{ fan_in.results }}"}]), "only available in a fan-in"),
        (wf([{"id": "a", "prompt": "{{ 1 + 1 }}"}]), "unexpected character"),
        (
            wf([{"id": "a", "command": "x"}], hooks={"after_ghost": {"run": "x"}}),
            "no step with id 'ghost'",
        ),
        (
            wf([{"id": "a", "command": "x"}], hooks={"during_a": {"run": "x"}}),
            "event must be before_<step-id>",
        ),
        (
            wf([{"id": "a", "command": "x"}], hooks={"after_a": {"run": "x", "prompt": "y"}}),
            "exactly one of",
        ),
        (
            wf([{"id": "a", "command": "x"}], hooks={"after_a": {"run": "x", "args": "y"}}),
            "'args' is only valid with 'command'",
        ),
        (
            wf([{"id": "a", "command": "x"}], hooks={"after_a": {"run": "{{ inputs.q }}"}}),
            "unknown input 'q'",
        ),
        (wf([{"id": "a", "command": "x"}], outputs={"o": {"value": "{{ steps.z }}"}}), "'z'"),
        (wf([{"id": "a", "command": "x"}], inputs={"bad name": {}}), "invalid input name"),
        (
            wf([{"id": "a", "command": "x"}], inputs={"n": {"type": "number", "default": "x"}}),
            "is not a number",
        ),
        (
            wf([{"id": "a", "command": "x", "limits": {"max_cost_usd": 0}}]),
            "greater than 0",
        ),
        ({"workflow": {"id": "Bad_Id", "name": "x"}, "steps": [{"id": "a", "run": "x"}]}, "id"),
        ({**wf([{"id": "a", "run": "x"}]), "schema_version": "2.0"}, "schema_version"),
    ],
)
def test_invalid(data: dict[str, Any], message: str) -> None:
    assert message in errors(data)


def test_hooks_normalized_to_lists() -> None:
    w = Workflow.model_validate(
        wf(
            [{"id": "impl", "command": "x"}],
            hooks={
                "after_impl": {"run": "npm test"},
                "before_step": [{"command": "stedra-checklist", "args": "a"}, {"prompt": "p"}],
                "after_run": {"run": "echo done"},
            },
        )
    )
    assert [h.kind for h in w.hooks["before_step"]] == ["command", "prompt"]
    assert w.hooks["after_impl"][0].priority == 10
    assert w.hooks["after_impl"][0].label == "npm test"


def test_numeric_schema_version_accepted() -> None:
    data = {**wf([{"id": "a", "run": "x"}]), "schema_version": 1.0}
    assert Workflow.model_validate(data).schema_version == "1.0"


@pytest.mark.parametrize(
    ("spec", "raw", "expected"),
    [
        (InputSpec(type=InputType.BOOLEAN), "yes", True),
        (InputSpec(type=InputType.BOOLEAN), "0", False),
        (InputSpec(type=InputType.BOOLEAN), False, False),
        (InputSpec(type=InputType.NUMBER), "42", 42),
        (InputSpec(type=InputType.NUMBER), "2.5", 2.5),
        (InputSpec(type=InputType.STRING), 7, "7"),
        (InputSpec(enum=["a", "b"]), "a", "a"),
    ],
)
def test_coerce_input(spec: InputSpec, raw: Any, expected: Any) -> None:
    assert coerce_input(spec, raw) == expected


@pytest.mark.parametrize(
    ("spec", "raw", "message"),
    [
        (InputSpec(type=InputType.BOOLEAN), "maybe", "not a boolean"),
        (InputSpec(type=InputType.NUMBER), "x", "not a number"),
        (InputSpec(type=InputType.NUMBER), True, "not a number"),
        (InputSpec(enum=["a", "b"]), "c", "not one of: a, b"),
    ],
)
def test_coerce_input_errors(spec: InputSpec, raw: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        coerce_input(spec, raw)


# --------------------------------------------------------------------- stages

STEPS = [{"id": "a", "run": "ls"}, {"id": "b", "run": "ls"}, {"id": "c", "run": "ls"}]


def test_stages_are_optional() -> None:
    assert Workflow.model_validate(wf(STEPS)).stages is None


def test_stages_group_top_level_steps() -> None:
    w = Workflow.model_validate(
        wf(STEPS, stages=[{"name": "first", "steps": ["a", "b"]}, {"name": "last", "steps": ["c"]}])
    )
    assert w.stages is not None
    assert [(s.name, s.steps) for s in w.stages] == [("first", ["a", "b"]), ("last", ["c"])]
    # not every step needs a stage
    assert Workflow.model_validate(wf(STEPS, stages=[{"name": "x", "steps": ["b"]}])).stages


def test_stage_errors() -> None:
    nested = [{"id": "loop", "type": "while", "condition": "true", "max_iterations": 1,
               "steps": [{"id": "inner", "run": "ls"}]}]  # fmt: skip
    assert "'inner' is not a top-level step" in errors(
        wf(nested, stages=[{"name": "s", "steps": ["inner"]}])
    )
    assert "'zzz' is not a top-level step" in errors(
        wf(STEPS, stages=[{"name": "s", "steps": ["zzz"]}])
    )
    two = [{"name": "s", "steps": ["a"]}, {"name": "t", "steps": ["a"]}]
    assert "'a' is already in stage 's'" in errors(wf(STEPS, stages=two))
    same = [{"name": "s", "steps": ["a"]}, {"name": "s", "steps": ["b"]}]
    assert "duplicate stage name 's'" in errors(wf(STEPS, stages=same))
    assert "at least one stage" in errors(wf(STEPS, stages=[]))
    errors(wf(STEPS, stages=[{"name": "", "steps": ["a"]}]))
    errors(wf(STEPS, stages=[{"name": "s", "steps": []}]))
    errors(wf(STEPS, stages=[{"name": "s", "steps": ["a"], "extra": 1}]))
