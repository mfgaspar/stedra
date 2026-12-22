"""The dashboard: work items per status, spend in a window, and what needs *this* person."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from stedra.access import members
from stedra.access.models import Role
from stedra.access.principal import Principal
from stedra.core import store
from stedra.core.db import Database
from stedra.core.home import Home
from stedra.core.models import Repo, Run
from stedra.grill import store as grill_store
from stedra.tracking import aggregate
from stedra.workitems import service
from stedra.workitems.status import STATUSES


def _may_act(db: Database, p: Principal, repo: Repo, shown: dict[str, Any]) -> bool:
    """Whether ``p`` holds the role the item waits for. An item that waits for nobody in
    particular (a refused start, a failed run) is for anyone who can work on the repo."""
    if p.is_admin:
        return True
    held = members.role_of(db, p.id, repo.id)
    if held is None:
        return False
    waiting = shown["waiting_for"]
    return held.rank >= Role(waiting["role"] if waiting else Role.MEMBER).rank


def summary(
    db: Database,
    home: Home,
    repos: list[Repo],
    *,
    since: datetime | None,
    until: datetime,
    principal: Principal,
) -> dict[str, Any]:
    """Counts per status (zero-filled, split by type), spend in ``[since, until)``
    and the items waiting for ``principal``."""
    counts = {s: {"total": 0, "features": 0, "bugs": 0} for s in (*STATUSES, "archived")}
    attention: list[dict[str, Any]] = []
    spend = 0.0
    for repo in repos:
        spend += aggregate.grand_total(
            db, repo_id=repo.id, since=since, until=until
        ).cost_usd + _grill_spend(db, repo.id, since, until)
        for item in service.items(db, repo.id):
            shown = service.view(db, home, item)
            bucket = counts["archived" if item.archived else shown["status"]]
            bucket["total"] += 1
            bucket["features" if item.type == "feature" else "bugs"] += 1
            if (
                not item.archived
                and shown["status"] in ("needs_attention", "blocked")
                and _may_act(db, principal, repo, shown)
            ):
                attention.append(shown)
    return {"counts": counts, "spend_usd": float(spend), "attention": attention}


def _grill_spend(
    db: Database, repo_id: str, since: datetime | None, until: datetime
) -> float:
    """Cost from completed Grill turns in the requested UTC window."""
    start = (
        since.replace(tzinfo=UTC) if since.tzinfo is None else since.astimezone(UTC)
    ) if since is not None else None
    end = until.replace(tzinfo=UTC) if until.tzinfo is None else until.astimezone(UTC)
    total = 0.0
    for session in grill_store.sessions(db, repo_id):
        for turn in grill_store.turns(db, session.id):
            completed_at = (
                turn.updated_at.replace(tzinfo=UTC)
                if turn.updated_at.tzinfo is None
                else turn.updated_at.astimezone(UTC)
            )
            if (start is not None and completed_at < start) or completed_at >= end:
                continue
            usage = (turn.result or {}).get("usage", {})
            cost = usage.get("cost_usd", 0.0) if isinstance(usage, dict) else 0.0
            if isinstance(cost, (int, float)):
                total += float(cost)
    return round(total, 10)


def spend_breakdown(
    db: Database, repo: Repo, *, since: datetime | None, until: datetime
) -> dict[str, float]:
    """Attribute project spend; Foundation spend is from Grill sessions only."""
    roots = {
        run.id: run
        for run in store.select(db, Run, "repo_id = ? AND parent_run_id IS NULL", (repo.id,))
    }
    work_item_runs = {run_id for item in service.items(db, repo.id) for run_id in item.run_ids}
    breakdown = {
        "intention_foundation_usd": 0.0,
        "work_items_usd": 0.0,
        "other_usd": 0.0,
    }
    breakdown["intention_foundation_usd"] = _grill_spend(db, repo.id, since, until)

    for total in aggregate.totals(db, "run", repo_id=repo.id, since=since, until=until):
        if total.key is None:
            breakdown["other_usd"] += total.cost_usd
            continue
        run = roots.get(total.key)
        if run is None:
            for chapter in aggregate.totals(
                db, "step", run_id=total.key, repo_id=repo.id, since=since, until=until
            ):
                breakdown["other_usd"] += chapter.cost_usd
            continue
        category = "work_items_usd" if run.id in work_item_runs else "other_usd"
        breakdown[category] += total.cost_usd
    return {"spend_usd": sum(breakdown.values()), **breakdown}
