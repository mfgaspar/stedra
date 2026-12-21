from __future__ import annotations

from pathlib import Path
from typing import Literal

import pytest

from compose.core.models import RunStatus
from compose.engines.fake import Script
from compose.repos import git, pull_requests
from compose.runner.steps import pull_request
from compose.workitems import service
from tests.unit.runner_helpers import Env

WORKFLOW = """
workflow: {id: pull-request-test, name: Pull Request Test}
inputs:
  spec: {type: string, required: true}
steps:
  - id: change
    run: "printf 'change\\n' > changed.txt"
  - id: pr-description
    command: compose-pr
  - id: pull-request
    type: pull-request
    title: "{{ context.feature.name }}"
    body: "{{ steps.pr-description.output.text }}"
stages:
  - name: Pull Request
    steps: [pr-description, pull-request]
"""


def _set_publisher(
    monkeypatch: pytest.MonkeyPatch, result: pull_requests.PullRequestResult
) -> None:
    monkeypatch.setattr(
        pull_request.pull_requests, "publish_github_pull_request", lambda *args: result
    )


async def test_pull_request_commits_before_publishing_and_skips_local_merge(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    env.fake.default = Script(final_text="## Changes\nThe feature is implemented.")
    observed: dict[str, str] = {}

    def publish(
        worktree: Path, branch: str, base: str, title: str, body: str
    ) -> pull_requests.PullRequestResult:
        observed["commit"] = git.git(worktree, "show", "HEAD:changed.txt")
        observed["branch"] = branch
        observed["base"] = base
        observed["title"] = title
        observed["body"] = body
        return pull_requests.PullRequestResult(
            "opened", url="https://github.com/example/project/pull/42"
        )

    monkeypatch.setattr(pull_request.pull_requests, "publish_github_pull_request", publish)

    run = await env.runner().start(env.repo, env.workflow(WORKFLOW), {"spec": "Feature"})

    assert run.status is RunStatus.COMPLETED, run.error
    assert observed == {
        "commit": "change",
        "branch": "001-feature",
        "base": "main",
        "title": "001-feature",
        "body": "## Changes\nThe feature is implemented.",
    }
    assert not any(event["type"] == "feature_merged" for event in env.events)
    (execution,) = env.exec_of(run, "pull-request")
    assert execution.output == {
        "state": "opened",
        "url": "https://github.com/example/project/pull/42",
    }


async def test_imported_pull_request_includes_source_key_and_url(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    item = service.create(
        env.db,
        env.repo,
        by="Ana",
        type="feature",
        title="Imported feature",
        spec="Implement it",
        source="jira",
        source_key="ENG-142",
        source_url="https://jira.example.test/browse/ENG-142",
    )
    monkeypatch.setattr(pull_request, "_work_item_for_run", lambda _: item)
    observed: dict[str, str] = {}

    def publish(
        worktree: Path, branch: str, base: str, title: str, body: str
    ) -> pull_requests.PullRequestResult:
        observed["body"] = body
        return pull_requests.PullRequestResult("opened", url="https://github.com/example/project/pull/42")

    monkeypatch.setattr(pull_request.pull_requests, "publish_github_pull_request", publish)
    env.fake.default = Script(final_text="## Changes\nImplemented.")

    run = await env.runner().start(env.repo, env.workflow(WORKFLOW), {"spec": "Feature"})

    assert run.status is RunStatus.COMPLETED, run.error
    assert observed["body"] == (
        "## Changes\nImplemented.\n\n"
        "Source issue: [ENG-142](https://jira.example.test/browse/ENG-142)"
    )


async def test_imported_pull_request_without_url_uses_escaped_key_only(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    item = service.create(
        env.db,
        env.repo,
        by="Ana",
        type="feature",
        title="Imported feature",
        spec="Implement it",
        source="rest",
        source_key="ENG-143\n# Injected",
    )
    monkeypatch.setattr(pull_request, "_work_item_for_run", lambda _: item)
    observed: dict[str, str] = {}

    def publish(
        worktree: Path, branch: str, base: str, title: str, body: str
    ) -> pull_requests.PullRequestResult:
        observed["body"] = body
        return pull_requests.PullRequestResult("opened", url="https://github.com/example/project/pull/42")

    monkeypatch.setattr(pull_request.pull_requests, "publish_github_pull_request", publish)
    env.fake.default = Script(final_text="## Changes\nImplemented.")

    run = await env.runner().start(env.repo, env.workflow(WORKFLOW), {"spec": "Feature"})

    assert run.status is RunStatus.COMPLETED, run.error
    assert observed["body"] == "## Changes\nImplemented.\n\nSource issue: ENG-143 \\# Injected"


async def test_manual_pull_request_does_not_get_a_source_reference(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    item = service.create(
        env.db,
        env.repo,
        by="Ana",
        type="feature",
        title="Manual feature",
        spec="Implement it",
        source_key="MAN-1",
    )
    monkeypatch.setattr(pull_request, "_work_item_for_run", lambda _: item)
    observed: dict[str, str] = {}

    def publish(
        worktree: Path, branch: str, base: str, title: str, body: str
    ) -> pull_requests.PullRequestResult:
        observed["body"] = body
        return pull_requests.PullRequestResult("opened", url="https://github.com/example/project/pull/42")

    monkeypatch.setattr(pull_request.pull_requests, "publish_github_pull_request", publish)
    env.fake.default = Script(final_text="## Changes\nImplemented.")

    run = await env.runner().start(env.repo, env.workflow(WORKFLOW), {"spec": "Feature"})

    assert run.status is RunStatus.COMPLETED, run.error
    assert observed["body"] == "## Changes\nImplemented."


@pytest.mark.parametrize("state", ["opened", "existing"])
async def test_active_pull_request_suppresses_local_merge(
    env: Env, monkeypatch: pytest.MonkeyPatch, state: Literal["opened", "existing"]
) -> None:
    _set_publisher(
        monkeypatch,
        pull_requests.PullRequestResult(state, url="https://github.com/example/project/pull/42"),
    )

    run = await env.runner().start(env.repo, env.workflow(WORKFLOW), {"spec": "Feature"})

    assert run.status is RunStatus.COMPLETED, run.error
    assert not any(event["type"] == "feature_merged" for event in env.events)


async def test_skipped_pull_request_keeps_local_merge(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_publisher(
        monkeypatch,
        pull_requests.PullRequestResult("skipped", reason="No origin remote is configured."),
    )

    run = await env.runner().start(env.repo, env.workflow(WORKFLOW), {"spec": "Feature"})

    assert run.status is RunStatus.COMPLETED, run.error
    assert any(event["type"] == "feature_merged" for event in env.events)
    (execution,) = env.exec_of(run, "pull-request")
    assert execution.output == {
        "state": "skipped",
        "reason": "No origin remote is configured.",
    }


async def test_open_tasks_skip_publication(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    def should_not_publish(*args: object) -> pull_requests.PullRequestResult:
        raise AssertionError("an incomplete feature must not be published")

    monkeypatch.setattr(
        pull_request.pull_requests, "publish_github_pull_request", should_not_publish
    )
    workflow = env.workflow(
        """
        workflow: {id: pull-request-test, name: Pull Request Test}
        inputs:
          spec: {type: string, required: true}
        steps:
          - id: incomplete
            run: |
              mkdir -p "specs/{{ context.feature.name }}"
              printf '%s\\n' '- [ ] unfinished work' > "specs/{{ context.feature.name }}/tasks.md"
          - id: pull-request
            type: pull-request
            title: Example
            body: Details
        """
    )

    run = await env.runner().start(env.repo, workflow, {"spec": "Feature"})

    assert run.status is RunStatus.COMPLETED, run.error
    (execution,) = env.exec_of(run, "pull-request")
    assert execution.output == {
        "state": "skipped",
        "reason": "Open tasks remain in the feature checklist.",
    }


async def test_feature_workflow_without_checklist_skips_publication(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    def should_not_publish(*args: object) -> pull_requests.PullRequestResult:
        raise AssertionError("a feature workflow without a checklist is incomplete")

    monkeypatch.setattr(
        pull_request.pull_requests, "publish_github_pull_request", should_not_publish
    )
    workflow = env.workflow(
        """
        workflow: {id: full-cycle, name: Full Cycle}
        inputs:
          spec: {type: string, required: true}
        steps:
          - id: pull-request
            type: pull-request
            title: Example
            body: Details
        """
    )

    run = await env.runner().start(env.repo, workflow, {"spec": "Feature"})

    assert run.status is RunStatus.COMPLETED, run.error
    (execution,) = env.exec_of(run, "pull-request")
    assert execution.output == {
        "state": "skipped",
        "reason": "The feature task checklist is missing.",
    }


async def test_empty_rendered_body_fails_without_commit(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    def should_not_publish(*args: object) -> pull_requests.PullRequestResult:
        raise AssertionError("an empty PR body must not publish")

    monkeypatch.setattr(
        pull_request.pull_requests, "publish_github_pull_request", should_not_publish
    )
    workflow = env.workflow(
        """
        workflow: {id: no-body-test, name: No Body}
        inputs:
          spec: {type: string, required: true}
          body: {type: string, default: ""}
        steps:
          - id: pull-request
            type: pull-request
            title: Example
            body: "{{ inputs.body }}"
        """
    )

    run = await env.runner().start(env.repo, workflow, {"spec": "Feature"})

    assert run.status is RunStatus.FAILED
    assert "Pull request title and body must not be empty." in (run.error or "")
    (execution,) = env.exec_of(run, "pull-request")
    assert execution.output == {}
    assert execution.error == "Pull request title and body must not be empty."


async def test_pull_request_failure_fails_run_without_local_merge(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    env.fake.default = Script(final_text="## Changes\nThe feature is implemented.")

    def fail(*args: object) -> pull_requests.PullRequestResult:
        raise pull_requests.PullRequestError("Could not push feature branch")

    monkeypatch.setattr(pull_request.pull_requests, "publish_github_pull_request", fail)

    run = await env.runner().start(env.repo, env.workflow(WORKFLOW), {"spec": "Feature"})

    assert run.status is RunStatus.FAILED
    assert "Could not push feature branch" in (run.error or "")
    assert not any(event["type"] == "feature_merged" for event in env.events)
    (execution,) = env.exec_of(run, "pull-request")
    assert execution.output == {}
    assert execution.error == "Could not push feature branch"


async def test_repo_scoped_pull_request_step_skips_without_feature(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    def should_not_publish(*args: object) -> pull_requests.PullRequestResult:
        raise AssertionError("repo-scoped runs must not attempt PR publication")

    monkeypatch.setattr(
        pull_request.pull_requests, "publish_github_pull_request", should_not_publish
    )
    workflow = env.workflow(
        """
        workflow: {id: repo-pr-test, name: Repo PR Test, scope: repo}
        steps:
          - id: pull-request
            type: pull-request
            title: Example
            body: Details
        """
    )

    run = await env.runner().start(env.repo, workflow)

    assert run.status is RunStatus.COMPLETED, run.error
    (execution,) = env.exec_of(run, "pull-request")
    assert execution.output == {
        "state": "skipped",
        "reason": "This workflow run has no feature branch.",
    }
