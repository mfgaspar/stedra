"""Parse the four scores in a feature's review report."""

from __future__ import annotations

import re

_LABELS = {
    "Code quality score": "code_quality",
    "Overall risk score": "overall_risk",
    "Blast radius score": "blast_radius",
    "Production disruption risk score": "production_disruption",
}


def parse_review_scores(markdown: str) -> dict[str, int]:
    """Return unambiguous 0–100 scores keyed for the run-detail API."""
    found: dict[str, list[int | None]] = {key: [] for key in _LABELS.values()}
    for line in markdown.splitlines():
        for label, key in _LABELS.items():
            match = re.match(
                rf"^\s*(?:[-*+]\s+)?(?:\*\*)?{re.escape(label)}(?:\*\*)?\s*:\s*(.+?)\s*$",
                line,
            )
            if match is None:
                continue
            value = re.match(
                r"^\s*(?:\*\*)?(\d+)(?:\s*/\s*100)?(?:\*\*)?(?=\s|$|[.)—–])",
                match[1],
            )
            score = int(value[1]) if value is not None else None
            found[key].append(score if score is not None and 0 <= score <= 100 else None)

    return {
        key: values[0]
        for key, values in found.items()
        if len(values) == 1 and values[0] is not None
    }
