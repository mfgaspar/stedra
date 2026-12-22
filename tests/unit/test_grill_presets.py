from __future__ import annotations

import pytest

from stedra.grill.presets import Preset, parse_preset, paths


@pytest.mark.parametrize("preset", list(Preset))
def test_preset_paths_match_the_foundation_document_contract(preset: Preset) -> None:
    expected = {
        Preset.LEAN: {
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
        },
        Preset.MINIMUM: {"goal/problem.md", "goal/requirements.md"},
        Preset.SHIPPED_DEFAULTS: {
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
        },
        Preset.ALL: {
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
        },
    }

    assert set(paths(preset)) == expected[preset]
    assert len(paths(preset)) == len(set(paths(preset)))


def test_preset_parser_rejects_unknown_values() -> None:
    with pytest.raises(ValueError, match="Unknown Foundation Grill preset"):
        parse_preset("complete")


def test_minimum_and_all_have_expected_boundaries() -> None:
    assert paths(Preset.MINIMUM) == ("goal/problem.md", "goal/requirements.md")
    assert len(paths(Preset.ALL)) == 21
