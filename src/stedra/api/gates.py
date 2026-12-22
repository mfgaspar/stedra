"""Answering the gate a run waits at, shared by ``/runs/{id}/gates`` and a work item's gate."""

from typing import TYPE_CHECKING

from fastapi import HTTPException

from stedra.core.models import Run
from stedra.tracking import views

if TYPE_CHECKING:
    from stedra.api.app import Server


def selection_inputs(
    server: "Server", run: Run, step_id: str, choice: str, selected_skills: list[str] | None
) -> dict[str, str]:
    """Validate an explicit interactive selection before changing the run."""
    if step_id != "skills-gate":
        if selected_skills is not None:
            raise HTTPException(422, "selected_skills is only valid for the skills gate")
        return {}
    if choice != "install":
        if selected_skills is not None:
            raise HTTPException(422, "selected_skills requires the install choice")
        return {}
    candidates = {skill["package"] for skill in views.suggested_skills(server.db, run.id)}
    if not selected_skills or len(selected_skills) != len(set(selected_skills)):
        raise HTTPException(422, "Select at least one distinct skill to install")
    if not set(selected_skills) <= candidates:
        raise HTTPException(422, "Selected skills must be eligible suggestions for this run")
    return {"approved_skills": "\n".join(selected_skills)}


async def decide(
    server: "Server", run: Run, choice: str, step_id: str | None = None,
    selected_skills: list[str] | None = None,
) -> str:
    """Check ``run`` waits at a gate (the one named by ``step_id``, when given) that offers
    ``choice``, then resume it with that choice. Returns the gate's step id.

    First waits for the task that paused the run to return, so a second task never starts
    for a run whose first one is still finishing; nothing awaits between the checks and
    the launch."""
    await server.settle(run.id)
    run = views.get_run(server.db, run.id)
    waiting = views.waiting_gate(server.home, run)
    if waiting is None or views.waiting_questions(server.home, run) is not None:
        raise HTTPException(409, f"Run {run.id} is not waiting at a gate")
    if step_id is not None and waiting["step_id"] != step_id:
        raise HTTPException(409, f"Run {run.id} waits at gate {waiting['step_id']!r}")
    options = waiting.get("options")
    if options and choice not in options:
        raise HTTPException(422, f"choice must be one of {', '.join(options)}")
    inputs = selection_inputs(server, run, str(waiting["step_id"]), choice, selected_skills)
    runner = server.runner()
    runner.prepare_resume(run.id, inputs, choice=choice)
    await server.launch(runner, run.id)
    return str(waiting["step_id"])
