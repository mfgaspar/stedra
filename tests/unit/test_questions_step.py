"""The workflow ``questions`` step and commits on pause."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from stedra.core.models import Run, RunStatus
from stedra.engines.fake import Script, edit
from stedra.repos import git
from stedra.runner import questionnaire as questions
from stedra.runner.errors import InputError
from stedra.runner.questionnaire import Question
from stedra.tracking import views
from stedra.workflows import loader
from tests.unit.runner_helpers import Env, interaction

QFILE = ".intention/questions.yml"


def _questions(*items: dict[str, object]) -> str:
    return yaml.safe_dump({"questions": list(items)}, sort_keys=False)


GAP = {
    "id": "Q-001",
    "kind": "gap",
    "question": "Which roles?",
    "options": ["3", "2"],
    "recommended": "3",
}
CONFLICT = {"id": "Q-002", "kind": "conflict", "question": "PRD or code?"}
APPROVAL = {
    "id": "Q-003",
    "kind": "approval",
    "question": "Approve the PRD?",
    "options": ["approve", "reject"],
    "free_text": False,
    "approver": "someone-else",
}


def _workflow(env: Env, step: str = "", *, wf_id: str = "ask-q") -> loader.LoadedWorkflow:
    body = f"""
    workflow: {{id: {wf_id}, name: Ask, scope: repo}}
    steps:
      - {{id: draft, prompt: draft}}
      - {{id: ask, type: questions, file: {QFILE}{step}}}
    """
    return env.workflow(body, name=wf_id)


def _script(env: Env, *items: dict[str, object]) -> None:
    env.fake.scripts = {"draft": Script(edit(QFILE, _questions(*items)))}


def _answer(env: Env, run: Run, answers: dict[str, str], by: str = "pat") -> None:
    questions.record(env.worktree(run) / QFILE, answers, by, datetime.now(UTC))


def _output(env: Env, run: Run, step_id: str = "ask") -> dict[str, object]:
    return env.exec_of(run, step_id)[-1].output


async def test_pauses_with_waiting_questions(env: Env) -> None:
    _script(env, GAP, CONFLICT, APPROVAL)
    run = await env.runner().start(env.repo, _workflow(env))
    assert run.status is RunStatus.PAUSED, run.error
    waiting = views.run_detail(env.db, env.home, run.id)["waiting"]
    assert waiting["step_id"] == "ask"
    assert [q["id"] for q in waiting["questions"]] == ["Q-001", "Q-002", "Q-003"]
    assert waiting["questions"][0]["question"] == "Which roles?"
    event = next(e for e in env.events if e["type"] == "questions_waiting")
    assert event["ids"] == ["Q-001", "Q-002", "Q-003"]


async def test_record_and_resume_completes(env: Env) -> None:
    _script(env, GAP, CONFLICT)
    runner = env.runner()
    run = await runner.start(env.repo, _workflow(env))
    _answer(env, run, {"Q-001": "3", "Q-002": "PRD"})
    run = await runner.resume(run.id)
    assert run.status is RunStatus.COMPLETED, run.error
    assert _output(env, run) == {"answered": 0, "pending": 0, "holding": 0}
    assert views.run_detail(env.db, env.home, run.id)["waiting"] is None


async def test_partial_answer_pauses_again(env: Env) -> None:
    _script(env, GAP, CONFLICT)
    runner = env.runner()
    run = await runner.start(env.repo, _workflow(env))
    _answer(env, run, {"Q-001": "3"})
    run = await runner.resume(run.id)
    assert run.status is RunStatus.PAUSED
    waiting = views.run_detail(env.db, env.home, run.id)["waiting"]
    assert [q["id"] for q in waiting["questions"]] == ["Q-002"]
    kept = {q.id: q.answer for q in questions.load(env.worktree(run) / QFILE)}
    assert kept == {"Q-001": "3", "Q-002": None}


async def test_approvals_alone_dont_pause(env: Env) -> None:
    _script(env, {**GAP, "answer": "3"}, APPROVAL)
    run = await env.runner().start(env.repo, _workflow(env))
    assert run.status is RunStatus.COMPLETED, run.error
    assert _output(env, run) == {"answered": 0, "pending": 1, "holding": 0}


async def test_holding_kinds_can_include_approvals(env: Env) -> None:
    _script(env, APPROVAL)
    wf = _workflow(env, ", holding_kinds: [approval]")
    run = await env.runner().start(env.repo, wf)
    assert run.status is RunStatus.PAUSED


async def test_interactive_answers(env: Env) -> None:
    _script(env, GAP, CONFLICT, APPROVAL)
    asked: list[str] = []

    def ask(q: Question) -> str:
        asked.append(q.id)
        return q.recommended or "the PRD"

    runner = env.runner(interaction=interaction(ask_question=ask))
    run = await runner.start(env.repo, _workflow(env))
    assert run.status is RunStatus.COMPLETED, run.error
    assert asked == ["Q-001", "Q-002"]  # the approval belongs to someone else
    assert _output(env, run) == {"answered": 2, "pending": 1, "holding": 0}
    by_id = {q.id: q for q in questions.load(env.worktree(run) / QFILE)}
    assert (by_id["Q-001"].answer, by_id["Q-001"].answered_by) == ("3", "stedra-test")
    assert by_id["Q-002"].answer == "the PRD"
    assert by_id["Q-003"].answer is None


async def test_ask_false_counts(env: Env) -> None:
    _script(env, GAP, CONFLICT, APPROVAL)
    run = await env.runner().start(env.repo, _workflow(env, ", ask: false"))
    assert run.status is RunStatus.COMPLETED, run.error
    assert _output(env, run) == {"answered": 0, "pending": 3, "holding": 2}


async def test_no_file_completes(env: Env) -> None:
    env.fake.scripts = {}
    run = await env.runner().start(env.repo, _workflow(env))
    assert run.status is RunStatus.COMPLETED, run.error
    assert _output(env, run) == {"answered": 0, "pending": 0, "holding": 0}


async def test_other_repo_runs_dont_commit(env: Env) -> None:
    _script(env, GAP)
    run = await env.runner().start(env.repo, _workflow(env))
    assert run.status is RunStatus.PAUSED
    assert git.changed_paths(env.worktree(run), ".intention") != []


def test_repairing_a_split_option_is_bounded(tmp_path: Path) -> None:
    path = tmp_path / "questions.yml"
    entry = {"id": "q", "kind": "gap", "question": "?", "options": ["Yes", "a", "b", "a, c", "No"]}
    path.write_text(yaml.safe_dump({"questions": [{**entry, "recommended": "a, b, a, c"}]}))
    assert questions.load(path)[0].options == ["Yes", "a, b, a, c", "No"]
    path.write_text("questions: []\n" + "#" * questions.MAX_FILE_BYTES)
    with pytest.raises(InputError, match="larger than"):
        questions.load(path)
