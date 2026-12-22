"""Seeds work items in every status through the HTTP API once the server is up."""

from __future__ import annotations

import shutil
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from demo.base import BILLING, PAYMENTS, TEST_COMMAND
from demo.repos import PLANNING_API_INTEGRATION

SEED_BILLING: list[dict[str, Any]] = [
    # target: completed
    {
        "type": "feature",
        "title": "Prorate plan upgrades mid-cycle",
        "priority": "P1",
        "engine": "claude",
        "target": "completed",
        "spec": "When a customer upgrades their plan mid-cycle, charge the prorated difference "
        "on the next invoice and credit the unused part of the old plan.",
    },
    {
        "type": "bug",
        "title": "Invoice PDF shows the wrong VAT total for EU customers",
        "priority": "P0",
        "target": "completed",
        "spec": "For customers in DE the PDF shows 23% VAT (the PT rate) while the ledger "
        "charges 19%. The PDF must use the customer's country rate.",
    },
    {
        "type": "feature",
        "title": "Webhook signature verification (HMAC-SHA256)",
        "priority": "P2",
        "engine": "copilot",
        "target": "completed",
        "spec": "Verify the Stripe-Signature header on every payment webhook with HMAC-SHA256 "
        "and the endpoint secret; reject events older than 5 minutes.",
    },
    # target: started (slow)
    {
        "type": "feature",
        "title": "Usage-based billing for API calls",
        "priority": "P1",
        "target": "slow",
        "spec": "Meter API calls per customer per day and bill them in tiers (first 10k free, "
        "then 0.2 cents per call) on the monthly invoice. [demo:slow]",
    },
    {
        "type": "bug",
        "title": "Duplicate refund when the Stripe webhook is retried",
        "priority": "P0",
        "engine": "copilot",
        "target": "slow",
        "spec": "A charge.refunded webhook retried by Stripe creates a second credit note. "
        "Refunds must be idempotent by event id. [demo:slow]",
    },
    # target: needs_attention at the gate
    {
        "type": "feature",
        "title": "Multi-currency invoices",
        "priority": "P1",
        "target": "gate",
        "spec": "Invoice customers in their own currency (EUR, USD, GBP) using the daily ECB "
        "rate at invoice finalisation, and show the rate on the invoice. [demo:gate]",
    },
    {
        "type": "feature",
        "title": "Tax exemption certificates for B2B customers",
        "priority": "P2",
        "target": "gate",
        "spec": "Business customers can upload a VAT exemption certificate; once approved, "
        "invoices apply the reverse-charge rule. [demo:gate]",
    },
    {
        "type": "feature",
        "title": "Reconcile subscription webhook invoices",
        "priority": "P1",
        "target": "skills-gate",
        "spec": "Reconcile retried Stripe subscription webhooks against invoices without "
        "double charging; cover idempotency with unittest. [demo:skills]",
    },
    # target: needs_attention after an engine failure
    {
        "type": "feature",
        "title": "Dunning emails for failed payments",
        "priority": "P1",
        "target": "fail",
        "spec": "After a failed renewal payment, email the customer on day 1, 3 and 7, then "
        "suspend the subscription on day 10. [demo:fail]",
    },
    {
        "type": "bug",
        "title": "Credit notes not applied to the next invoice",
        "priority": "P2",
        "target": "fail",
        "spec": "An open credit note is ignored when the next invoice is finalised; its "
        "balance should reduce the invoice total. [demo:fail]",
    },
    # target: stopped
    {
        "type": "feature",
        "title": "Annual plan discounts",
        "priority": "P2",
        "target": "pause",
        "spec": "Offer 2 months free on annual plans; show the saving at checkout and on the "
        "invoice as a separate discount line.",
    },
    {
        "type": "feature",
        "title": "Legacy XML invoice export",
        "priority": "P2",
        "engine": "copilot",
        "target": "abort",
        "abort_reason": "Superseded: finance moved to the PDF and CSV exports, no customer "
        "still uses XML.",
        "spec": "Export finalised invoices as UBL 2.1 XML for the two customers whose ERP "
        "still imports XML.",
    },
    # target: buggy
    {
        "type": "feature",
        "title": "Partial refunds on line items",
        "priority": "P1",
        "target": "buggy",
        "spec": "Support refunding single line items or a part of one, issue a credit note "
        "and keep the audit trail. [demo:unconverged]",
    },
    {
        "type": "bug",
        "title": "Proration rounds down by one cent on 3-day periods",
        "priority": "P0",
        "target": "buggy",
        "spec": "Cancelling after 1 day of a 3-day trial period credits 333 cents instead of "
        "334; finance expects rounding in the customer's favour. [demo:unconverged]",
    },
    # target: pending (manual)
    {
        "type": "feature",
        "title": "Invoice numbering per legal entity",
        "priority": "P2",
        "target": "pending",
        "spec": "Each legal entity (PT, DE, US) gets its own gapless invoice number sequence "
        "with its own prefix, as local tax law requires.",
    },
    {
        "type": "bug",
        "title": "Timezone drift in billing period end dates",
        "priority": "P1",
        "target": "pending",
        "spec": "Billing periods for customers in America/Los_Angeles end one day early "
        "because period ends are computed in UTC.",
    },
]

SEED_AUTO: list[dict[str, Any]] = [
    {
        "type": "feature",
        "title": "Coupon stacking rules",
        "priority": "P2",
        "start_mode": "auto",
        "target": "pending",
        "spec": "Allow at most one percentage coupon plus one fixed-amount coupon per invoice; "
        "apply percentage first.",
    },
    {
        "type": "bug",
        "title": "Webhook retries ignore the Retry-After header",
        "priority": "P1",
        "start_mode": "auto",
        "target": "pending",
        "spec": "Our outgoing webhooks retry immediately on a 429 instead of honouring "
        "Retry-After, so partners rate-limit us further.",
    },
]

SEED_PAYMENTS: list[dict[str, Any]] = [
    {
        "type": "feature",
        "title": "SEPA mandate management",
        "priority": "P1",
        "target": "completed",
        "spec": "Store, list and revoke SEPA direct debit mandates per customer.",
    },
    {
        "type": "bug",
        "title": "3-D Secure challenge times out on Safari",
        "priority": "P0",
        "target": "gate",
        "spec": "The 3DS iframe never posts back on Safari 18, so the charge stays pending. "
        "[demo:gate]",
    },
    {
        "type": "feature",
        "title": "Apple Pay on the checkout page",
        "priority": "P2",
        "target": "pending",
        "spec": "Offer Apple Pay where the browser supports it.",
    },
    {
        "type": "feature",
        "title": "Idempotent payment webhook retries",
        "priority": "P1",
        "target": "skills-gate",
        "spec": "Safely retry payment webhooks without creating duplicate captures. [demo:skills]",
    },
    {
        "type": "feature",
        "title": "Network token provisioning",
        "priority": "P1",
        "target": "blocked",
        "spec": "Provision network tokens through the payment processor. [demo:blocked]",
    },
    {
        "type": "feature",
        "title": "Payment method account updater",
        "priority": "P2",
        "target": "blocked",
        "spec": (
            "Refresh expired card details through the processor account updater. "
            "[demo:blocked]"
        ),
    },
]

GATE_NOTES = {
    "clarify-gate": "Clarifications match what finance asked for.",
    "review-assessment": "Root cause makes sense; go ahead.",
}


class Seeder:
    def __init__(self, base: str) -> None:
        self.base = base
        self.http = httpx.Client(base_url=base, timeout=30)
        self.rows: list[tuple[str, str, str, str, str]] = []
        self.lock = threading.Lock()

    def call(self, method: str, path: str, **kw: Any) -> Any:
        r = self.http.request(method, path, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text}")
        return r.json() if r.content else None

    def wait_up(self) -> None:
        for _ in range(200):
            try:
                if self.http.get("/health").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.05)
        raise RuntimeError("server didn't come up")

    def setup(self, repos: dict[str, Path]) -> None:
        for name, path in repos.items():
            self.call("POST", "/repos", json={"path": str(path), "name": name})
            self.call("PUT", f"/repos/{name}/settings",
                      json={"test_command": TEST_COMMAND, "default_engine": "claude"})  # fmt: skip
        connections = self.call("GET", f"/repos/{BILLING}/integrations")
        planning = next(
            (
                connection
                for connection in connections
                if connection["kind"] == "webhook"
                and connection["name"] == PLANNING_API_INTEGRATION["name"]
            ),
            None,
        )
        if planning is None:
            self.call(
                "POST",
                f"/repos/{BILLING}/integrations",
                json=PLANNING_API_INTEGRATION,
            )
        else:
            self.call(
                "PUT",
                f"/repos/{BILLING}/integrations/{planning['id']}",
                json=PLANNING_API_INTEGRATION,
            )
        for email, role in (("ana.silva@example.com", "tech_lead"),
                            ("rui.costa@example.com", "member")):  # fmt: skip
            self.call("PUT", f"/repos/{BILLING}/members/{email}", json={"role": role})
        self.call("PUT", f"/repos/{PAYMENTS}/members/ana.silva@example.com",
                  json={"role": "superuser"})  # fmt: skip

    def item(self, repo: str, key: str) -> dict[str, Any]:
        found: dict[str, Any] = self.call("GET", f"/repos/{repo}/work-items/{key}")
        return found

    def create(self, repo: str, spec: dict[str, Any]) -> str:
        """Create one item (started unless its target is pending); its key."""
        body = {k: v for k, v in spec.items() if k not in ("target", "abort_reason")}
        body["start"] = spec["target"] != "pending"
        made = self.call("POST", f"/repos/{repo}/work-items", json=body)
        if made.get("start_error"):
            raise RuntimeError(f"{made['key']}: {made['start_error']}")
        return str(made["key"])

    def drive(self, repo: str, key: str, spec: dict[str, Any]) -> None:
        """Take one item to its target state and record where it ended."""
        try:
            got = self._to_target(repo, key, spec)
        except Exception as exc:  # report, keep seeding the rest
            got = f"ERROR {exc}"
        with self.lock:
            self.rows.append((repo, key, spec["type"], spec["title"], got))

    def _to_target(self, repo: str, key: str, spec: dict[str, Any]) -> str:
        target = spec["target"]
        path = f"/repos/{repo}/work-items/{key}"
        if target == "pending":
            return str(self.item(repo, key)["status"])
        if target == "pause":
            self.call("POST", f"{path}/pause")
        if target == "abort":
            time.sleep(1.5)
            self.call("POST", f"{path}/abort", json={"reason": spec["abort_reason"]})
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            item = self.item(repo, key)
            status, waiting = item["status"], item["waiting_for"]
            if waiting and waiting["kind"] == "gate" and target != "gate":
                if (
                    target == "skills-gate"
                    and status == "needs_attention"
                    and waiting["step_id"] == "skills-gate"
                ):
                    return f"{status} at {waiting['step_id']}"
                note = GATE_NOTES.get(waiting["step_id"], "Looks good.")
                self.call("POST", f"{path}/gate", json={"choice": "approve", "note": note})
                continue
            if target == "gate" and status == "needs_attention" and waiting:
                return f"{status} at {waiting['step_id']}"
            if target == "blocked" and status == "blocked":
                return f"{status}: {item['reason']}"
            if target == "slow" and status == "started" and item["current_step"] in (
                "implement", "fix-loop", "fix",
            ):  # fmt: skip
                return f"{status} at {item['current_step']}"
            if target in ("pause", "abort") and status == "stopped":
                return f"{status}: {item['reason']}"
            if target == "fail" and status == "needs_attention" and not waiting:
                return f"{status}: engine failure"
            if target in ("completed", "buggy") and status in ("completed", "buggy"):
                return str(status)
            time.sleep(0.25)
        return f"timeout ({self.item(repo, key)['status']})"

    def remake(self, repos: dict[str, Path], files: tuple[Any, Any], home: Path) -> None:
        """Replace the demo repos of an earlier start: unregister them (with their items and
        runs), delete their clones and worktrees, and make them again."""
        from demo.repos import make_repo

        registered = {r["name"] for r in self.call("GET", "/repos")}
        for (name, path), commits in zip(repos.items(), files, strict=True):
            if name in registered:
                self.call("DELETE", f"/repos/{name}", params={"force": "true"})
            shutil.rmtree(path, ignore_errors=True)
            shutil.rmtree(home / "worktrees" / name, ignore_errors=True)
            make_repo(path, commits)

    def run(
        self,
        repos: dict[str, Path],
        *,
        items: bool = True,
        remake: tuple[Any, Any, Path] | None = None,
        settle: bool = False,
    ) -> None:
        """``settle``: leave nothing running or waiting to start on its own, for a store that
        is served later: the slow (`started`) items stay pending and the `auto` ones are
        manual, so the next start of the server starts no run."""
        started = time.monotonic()
        self.wait_up()
        if remake is not None:
            self.remake(repos, remake[:2], remake[2])
        self.setup(repos)
        if not items:
            print(f"Repos registered, no work items (--no-seed). Ready: {self.base}", flush=True)
            return
        jobs = [(BILLING, s) for s in SEED_BILLING] + [(PAYMENTS, s) for s in SEED_PAYMENTS]
        if settle:
            pend = {"target": "pending"}
            jobs = [(r, {**s, **pend} if s["target"] == "slow" else s) for r, s in jobs]
        threads = []
        for repo, spec in jobs:  # created in order, so keys follow the lists
            key = self.create(repo, spec)
            threads.append(threading.Thread(target=self.drive, args=(repo, key, spec), daemon=True))
            threads[-1].start()
        for t in threads:
            t.join()
        if settle:
            for spec in SEED_AUTO:
                manual = {**spec, "start_mode": "manual"}
                self.drive(BILLING, self.create(BILLING, manual), manual)
        else:
            # auto items last, once the slow runs fill every slot, so they stay pending
            self.call("PUT", "/server/settings", json={"capacity": 2})
            for spec in SEED_AUTO:
                self.drive(BILLING, self.create(BILLING, spec), spec)
        self.summary(time.monotonic() - started)

    def summary(self, seconds: float) -> None:
        print(f"\nSeeded in {seconds:.1f}s:\n")
        print(f"  {'repo':<18} {'key':<6} {'type':<8} {'state':<42} title")
        for repo, key, type_, title, got in sorted(self.rows, key=lambda r: int(r[1][3:])):
            print(f"  {repo:<18} {key:<6} {type_:<8} {got[:42]:<42} {title[:50]}")
        counts = self.call("GET", "/dashboard")["counts"]
        print("\n  dashboard: " + ", ".join(f"{s} {c['total']}" for s, c in counts.items()))
        print(f"\n  Ready: {self.base}\n", flush=True)


def seed_safely(
    base: str,
    repos: dict[str, Path],
    items: bool,
    remake: tuple[Any, Any, Path] | None = None,
    settle: bool = False,
    then: Callable[[bool], None] | None = None,
) -> None:
    """Seed; then ``then(ok)`` (say, stop the server)."""
    ok = False
    try:
        Seeder(base).run(repos, items=items, remake=remake, settle=settle)
        ok = True
    except Exception as exc:  # the server keeps running
        print(f"seeding failed: {exc}", file=sys.stderr, flush=True)
    if then is not None:
        then(ok)
