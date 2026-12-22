"""Document-path guidance presets for the Foundation Grill."""

from __future__ import annotations

from enum import StrEnum


class Preset(StrEnum):
    LEAN = "lean"
    MINIMUM = "minimum"
    SHIPPED_DEFAULTS = "shipped-defaults"
    ALL = "all"


DOCUMENTS: dict[Preset, tuple[str, ...]] = {
    Preset.LEAN: (
        "goal/problem.md",
        "goal/stakeholders.md",
        "goal/requirements.md",
        "goal/open-questions.md",
        "solution/solution.md",
        "solution/architecture.md",
        "product/prd.md",
        "product/ux-standards.md",
        "data/data-model.md",
        "ops/setup-guide.md",
        "summary.md",
    ),
    Preset.MINIMUM: ("goal/problem.md", "goal/requirements.md"),
    Preset.SHIPPED_DEFAULTS: (
        "goal/problem.md",
        "goal/stakeholders.md",
        "goal/requirements.md",
        "goal/open-questions.md",
        "solution/solution.md",
        "solution/architecture.md",
        "product/prd.md",
        "product/ux-standards.md",
        "contracts/api.md",
        "data/data-model.md",
        "ops/setup-guide.md",
        "engineering/conventions.md",
        "quality/test-strategy.md",
        "engineering/agent-guardrails.md",
        "summary.md",
    ),
    Preset.ALL: (
        "goal/problem.md",
        "goal/stakeholders.md",
        "goal/requirements.md",
        "goal/open-questions.md",
        "goal/glossary.md",
        "solution/solution.md",
        "failures/fmea.md",
        "solution/architecture.md",
        "product/prd.md",
        "product/ux-standards.md",
        "product/ai-behaviour.md",
        "contracts/api.md",
        "contracts/integrations.md",
        "data/data-model.md",
        "ops/setup-guide.md",
        "engineering/conventions.md",
        "quality/test-strategy.md",
        "engineering/security-standards.md",
        "ops/delivery.md",
        "engineering/agent-guardrails.md",
        "summary.md",
    ),
}

LABELS = {
    Preset.LEAN: "Lean",
    Preset.MINIMUM: "Minimum",
    Preset.SHIPPED_DEFAULTS: "Shipped defaults",
    Preset.ALL: "All",
}


def parse_preset(value: str) -> Preset:
    try:
        return Preset(value)
    except ValueError as exc:
        raise ValueError(f"Unknown Foundation Grill preset {value!r}") from exc


def paths(preset: str | Preset) -> tuple[str, ...]:
    return DOCUMENTS[parse_preset(preset) if isinstance(preset, str) else preset]
