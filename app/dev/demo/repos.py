"""The two demo git repos (billing-engine-v2, payments-api) and the server config."""

from __future__ import annotations

import os
import subprocess
import textwrap
import time
from pathlib import Path

import yaml

from .base import CORS
from .webhook_fixture import DEMO_PLANNING_API_URL

PLANNING_API_INTEGRATION: dict[str, object] = {
    "kind": "webhook",
    "name": "Planning API",
    "config": {
        "url": DEMO_PLANNING_API_URL,
        "items_path": "issues",
        "fields": {
            "source_key": "key",
            "title": "summary",
            "type": "kind",
            "spec": "description",
            "source_url": "html_url",
        },
    },
}

CONSTITUTION = """\
# Billing Engine Constitution

## Core Principles

### I. Money is integer minor units
Never use floats for money. Every amount is an integer number of cents plus a currency.

### II. Idempotent by default
Every external event (webhook, retry, import) is handled exactly once, keyed by its id.

### III. Tests first for money paths
Proration, tax and refunds change only with a failing test first.

### IV. Auditable
Every change to an invoice is written to the audit log.

**Version**: 1.2.0 | **Ratified**: 2026-03-02
"""

BILLING_FILES: list[tuple[str, dict[str, str]]] = [
    (
        "Initial billing engine: money and invoices",
        {
            ".gitignore": "__pycache__/\n*.pyc\n.venv/\n",
            "README.md": textwrap.dedent("""\
                # billing-engine-v2

                The subscription billing engine: invoices, proration, tax and refunds for
                every plan we sell. Amounts are integer cents.

                ## Run the tests

                    python3 -m unittest discover -q

                ## Layout

                - `billing/money.py`: the Money value type
                - `billing/invoice.py`: invoices and line items
                - `billing/proration.py`: mid-cycle plan changes
                - `billing/tax.py`: VAT and sales tax
                - `billing/webhooks.py`: payment provider events
                """),
            "pyproject.toml": textwrap.dedent("""\
                [project]
                name = "billing-engine"
                version = "2.4.0"
                requires-python = ">=3.11"
                """),
            "billing/__init__.py": '"""The billing engine."""\n',
            "billing/money.py": textwrap.dedent('''\
                """Money as integer minor units."""

                from __future__ import annotations

                from dataclasses import dataclass


                @dataclass(frozen=True)
                class Money:
                    cents: int
                    currency: str = "EUR"

                    def __add__(self, other: Money) -> Money:
                        if other.currency != self.currency:
                            raise ValueError("currency mismatch")
                        return Money(self.cents + other.cents, self.currency)
                '''),
            "billing/invoice.py": textwrap.dedent('''\
                """Invoices and their line items."""

                from __future__ import annotations

                from dataclasses import dataclass, field

                from billing.money import Money


                @dataclass
                class Line:
                    description: str
                    amount: Money


                @dataclass
                class Invoice:
                    number: str
                    currency: str = "EUR"
                    lines: list[Line] = field(default_factory=list)
                    final: bool = False

                    def add(self, description: str, cents: int) -> None:
                        if self.final:
                            raise ValueError("invoice is final")
                        self.lines.append(Line(description, Money(cents, self.currency)))

                    def total(self) -> Money:
                        total = Money(0, self.currency)
                        for line in self.lines:
                            total = total + line.amount
                        return total


                def finalise(invoice: Invoice) -> Invoice:
                    invoice.final = True
                    return invoice
                '''),
            "tests/__init__.py": "",
            "tests/test_invoice.py": textwrap.dedent("""\
                import unittest

                from billing.invoice import Invoice, finalise
                from billing.money import Money


                class InvoiceTest(unittest.TestCase):
                    def test_total(self) -> None:
                        inv = Invoice("INV-1")
                        inv.add("Pro plan", 4900)
                        inv.add("Seats x3", 3000)
                        self.assertEqual(inv.total(), Money(7900))

                    def test_final_is_frozen(self) -> None:
                        inv = finalise(Invoice("INV-2"))
                        with self.assertRaises(ValueError):
                            inv.add("late", 1)
                """),
        },
    ),
    (
        "Proration for mid-cycle upgrades",
        {
            "billing/proration.py": textwrap.dedent('''\
                """Prorating a charge over part of a billing period."""

                from __future__ import annotations


                def prorate_cents(amount: int, *, days_used: int, days_in_period: int) -> int:
                    """The share of ``amount`` for ``days_used`` days, rounded half-even."""
                    if days_in_period <= 0:
                        raise ValueError("days_in_period must be positive")
                    return round(amount * days_used / days_in_period)
                '''),
            "tests/test_proration.py": textwrap.dedent("""\
                import unittest

                from billing.proration import prorate_cents


                class ProrationTest(unittest.TestCase):
                    def test_half(self) -> None:
                        self.assertEqual(prorate_cents(3000, days_used=15, days_in_period=30), 1500)

                    def test_rejects_empty_period(self) -> None:
                        with self.assertRaises(ValueError):
                            prorate_cents(100, days_used=1, days_in_period=0)
                """),
        },
    ),
    (
        "Tax: EU VAT and US sales tax rates",
        {
            "billing/tax.py": textwrap.dedent('''\
                """Tax on invoice totals."""

                from __future__ import annotations

                VAT = {"PT": 23, "DE": 19, "FR": 20, "ES": 21}


                def vat_cents(net_cents: int, country: str) -> int:
                    rate = VAT.get(country, 0)
                    return round(net_cents * rate / 100)
                '''),
        },
    ),
    (
        "Webhooks: payment provider events, constitution",
        {
            "billing/webhooks.py": textwrap.dedent('''\
                """Payment provider webhooks, handled once per event id."""

                from __future__ import annotations

                _seen: set[str] = set()


                def handle(event: dict) -> bool:
                    """Process ``event``; False when it was already handled."""
                    if event["id"] in _seen:
                        return False
                    _seen.add(event["id"])
                    return True
                '''),
            ".compose/memory/constitution.md": CONSTITUTION,
        },
    ),
]

PAYMENTS_FILES: list[tuple[str, dict[str, str]]] = [
    (
        "Payments API skeleton",
        {
            ".gitignore": "__pycache__/\n",
            "README.md": "# payments-api\n\nCard and SEPA payments for the billing engine.\n",
            "payments/__init__.py": "",
            "payments/api.py": textwrap.dedent('''\
                """The payments API."""


                def charge(amount_cents: int, method: str) -> dict:
                    if amount_cents <= 0:
                        raise ValueError("amount must be positive")
                    return {"status": "succeeded", "amount": amount_cents, "method": method}
                '''),
            "tests/__init__.py": "",
            "tests/test_api.py": textwrap.dedent("""\
                import unittest

                from payments.api import charge


                class ChargeTest(unittest.TestCase):
                    def test_charge(self) -> None:
                        self.assertEqual(charge(500, "card")["status"], "succeeded")
                """),
        },
    ),
    (
        "SEPA direct debit method",
        {".compose/memory/constitution.md": CONSTITUTION.replace("Billing Engine", "Payments")},
    ),
]


def _git(root: Path, *args: str, when: str | None = None) -> None:
    env = {**os.environ}
    if when:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = when
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, env=env)


def make_repo(root: Path, commits: list[tuple[str, dict[str, str]]]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.name", "Demo Developer")
    _git(root, "config", "user.email", "dev@example.com")
    base = time.time() - 30 * 86400
    for i, (message, files) in enumerate(commits):
        for rel, content in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", message, when=f"@{int(base + i * 5 * 86400)} +0000")
    return root


def write_config(home: Path) -> None:
    config = {
        "defaults": {"engine": "fake"},
        "server": {
            "name": "compose demo",
            "cors_origins": CORS,
        },
        "notifications": {"enabled": False},
    }
    (home / "config.yml").write_text(yaml.safe_dump(config, sort_keys=False))
