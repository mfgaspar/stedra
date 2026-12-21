"""Sample data standing in for integrations that don't exist yet.

Every payload says so: backlogs carry ``"sample": true`` and scores ``"placeholder": true``.
Nothing here talks to Jira, Azure DevOps or GitHub. The server serves them only with sample
data on (``compose serve --sample-data``); otherwise :func:`not_connected`.
"""

from __future__ import annotations

import random
from typing import Any, Literal

Provider = Literal["jira", "azure_devops", "github"]
PROVIDERS: tuple[Provider, ...] = ("jira", "azure_devops", "github")


def _item(key: str, title: str, type_: str, engine: str, spec: str) -> dict[str, str]:
    workflow = "automated" if type_ == "feature" else "bugfix"
    return {
        "source_key": key, "title": title, "type": type_, "workflow": workflow,
        "engine": engine, "spec": spec,
    }  # fmt: skip


_BACKLOGS: dict[str, list[dict[str, str]]] = {
    "jira": [
        _item(
            "ENG-101",
            "Password reset by email",
            "feature",
            "claude",
            "Users can request a reset link by email; the link expires after one hour.",
        ),
        _item(
            "ENG-102",
            "Export orders to CSV",
            "feature",
            "auto",
            """On the Orders page, let a signed-in user download every order matching the current
search and status filters as a UTF-8 CSV. Include matching orders across every page, not only
the page currently visible. Include order ID, customer name, status, created date, currency,
subtotal, tax, and total. Escape commas, quotes, and line breaks using CSV rules. If no orders
match, download a header-only CSV. Only include orders the signed-in user can access, and keep
the visible list and filters unchanged.

Acceptance criteria:
- Current search and status filters determine the exported rows; pagination does not limit them.
- The CSV contains all listed fields and correctly escapes special characters.
- No matching orders still downloads a header-only CSV.""",
        ),
        _item(
            "ENG-103",
            "Crash when the cart is empty",
            "bug",
            "claude",
            "Opening checkout with an empty cart throws a 500; it should redirect to the cart.",
        ),
        _item(
            "ENG-104",
            "Dark mode for the dashboard",
            "feature",
            "copilot",
            "Follow the system colour scheme and remember a manual choice.",
        ),
        _item(
            "ENG-105",
            "Duplicate emails on retry",
            "bug",
            "auto",
            "A failed payment webhook that is retried sends the receipt email twice.",
        ),
    ],
    "azure_devops": [
        _item(
            "AB#2041",
            "Search suggestions",
            "feature",
            "claude",
            "Suggest product names while typing in the search box, after two characters.",
        ),
        _item(
            "AB#2042",
            "Rate limit the login endpoint",
            "feature",
            "auto",
            "Allow five failed logins per minute per address, then answer 429.",
        ),
        _item(
            "AB#2043",
            "Wrong total with two coupons",
            "bug",
            "claude",
            "Applying a percentage and a fixed coupon gives a negative total.",
        ),
        _item(
            "AB#2044",
            "Pagination skips a page",
            "bug",
            "copilot",
            "Page 3 of the product list repeats the last item of page 2.",
        ),
    ],
    "github": [
        _item(
            "#318",
            "Webhook delivery log",
            "feature",
            "claude",
            "Keep the last 100 webhook deliveries and show status and response time.",
        ),
        _item(
            "#321",
            "Timezone off by one in reports",
            "bug",
            "auto",
            "Daily reports use UTC days; they should use the account's timezone.",
        ),
        _item(
            "#325",
            "Bulk archive projects",
            "feature",
            "copilot",
            "Select several projects in the list and archive them in one action.",
        ),
        _item(
            "#330",
            "Crash on emoji in titles",
            "bug",
            "claude",
            "Saving a title with an emoji fails on the legacy database collation.",
        ),
        _item(
            "#334",
            "API token scopes",
            "feature",
            "auto",
            "Let people create tokens limited to read-only or read-write.",
        ),
        _item(
            "#337",
            "Flaky upload test",
            "bug",
            "auto",
            "tests/test_upload.py fails about one run in ten on the build server.",
        ),
    ],
}


def backlog(provider: Provider, repo_name: str) -> dict[str, Any]:
    """A fixed, pretend backlog for ``provider``."""
    return {
        "provider": provider,
        "connected": False,  # nothing is connected yet; ``sample`` says the items are made up
        "board": f"{repo_name.upper()}-ENG",
        "sample": True,
        "items": [dict(i) for i in _BACKLOGS[provider]],
    }


def not_connected(provider: Provider, repo_name: str) -> dict[str, Any]:
    """The backlog without sample data: no integration is connected, so no items."""
    return {
        "provider": provider,
        "connected": False,
        "board": f"{repo_name.upper()}-ENG",
        "sample": False,
        "items": [],
    }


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
