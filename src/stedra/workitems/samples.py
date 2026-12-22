"""Sample test results for completed work items in demo mode."""

from __future__ import annotations

import random
from typing import Any


def scores(item_id: str) -> dict[str, Any]:
    """Sample test counts for a completed item, stable for the same id."""
    rng = random.Random(item_id)
    tests: dict[str, Any] = {"placeholder": True}
    for kind, top in (("unit", 400), ("integration", 80), ("e2e", 30), ("security_lint", 40)):
        total = rng.randint(max(top // 4, 1), top)
        tests[kind] = {"passed": total, "total": total}
    return {
        "placeholder": True,
        "tests": tests,
    }
