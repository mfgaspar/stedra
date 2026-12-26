"""The Stedra HTTP API (``sted serve``). (No postponed annotations: FastAPI reads them.)

Runs started here execute as background tasks in the server process, on the same runner
and store as the CLI: a run started by either is visible and resumable from the other.
Gates never block: a run without a decision pauses and waits for
``POST /runs/{id}/gates/{step}`` or ``POST /runs/{id}/resume``.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from stedra import __version__
from stedra.access import audit, settings
from stedra.access.oidc import OidcError, TokenVerifier
from stedra.access.principal import Action, Forbidden, Principal, require
from stedra.api import events as run_events
from stedra.api import (
    gates,
    routes_access,
    routes_audit,
    routes_dashboard,
    routes_grill,
    routes_integrations,
    routes_work_item_draft,
    routes_work_items,
)
from stedra.api.deps import P, S, current_principal, speaker
from stedra.core import locks, store
from stedra.core.config import Config, ConfigError, load_config
from stedra.core.db import Database, open_database, utcnow
from stedra.core.home import Home, ensure_home
from stedra.core.locks import LockHeld
from stedra.core.models import Feature, Repo, Run, RunStatus, StepExec
from stedra.engines.registry import EngineError, EngineRegistry, default_registry
from stedra.grill.coordinator import GrillCoordinator
from stedra.repos import features, git, registry
from stedra.repos.features import FeatureError
from stedra.repos.git import GitError
from stedra.repos.registry import RepoError
from stedra.repos.worktrees import WorktreeError
from stedra.runner.errors import InputError, RunError
from stedra.runner.recovery import recover_stale_runs
from stedra.runner.runner import Runner
from stedra.runner.state import RunFiles, TransitionError
from stedra.tracking import records, views
from stedra.workflows import loader, publish
from stedra.workflows.inputs import build_description_inputs
from stedra.workflows.loader import WorkflowError
from stedra.workflows.schema import Workflow
from stedra.workitems import service as work_items
from stedra.workitems.scheduler import Scheduler, fail_unlaunched_runs
from stedra.workitems.service import REPO_OWNED_INPUTS, WorkItemError

log = logging.getLogger("stedra.api")
RunStatusName = Literal["created", "running", "paused", "completed", "failed", "aborted"]
GroupByName = Literal["step", "run", "feature", "repo", "day", "user"]
SETTLE_SECONDS = 5.0  # how long to wait for a run's task that has paused to return
SETTLE_POLL_SECONDS = 0.02  # how often settle looks again


# ------------------------------------------------------------------ bodies


class AddRepo(BaseModel):
    path: str | None = Field(None, description="Local path of a git checkout.")
    url: str | None = Field(None, description="Git URL to clone into the Stedra home.")
    name: str | None = Field(None, description="Short name (default: from the path or URL).")


class StartRun(BaseModel):
    workflow: str | None = Field(
        None,
        description="Workflow id (repo or built-in), or a file path; default: the configured "
        "default workflow (automated).",
    )
    feature: str | None = Field(None, description="Existing feature (NNN-name); default new.")
    inputs: dict[str, Any] = Field(default_factory=dict)


class ResumeRun(BaseModel):
    inputs: dict[str, Any] = Field(default_factory=dict)
    choice: str | None = Field(None, description="Decision for the gate the run waits at.")
    selected_skills: list[str] | None = None


class GateDecision(BaseModel):
    choice: str
    selected_skills: list[str] | None = None


class AbortRun(BaseModel):
    reason: str | None = Field(
        None, description="Why; required for a work item's run, and shown on the item."
    )


class StartBuild(BaseModel):
    spec: str = Field(min_length=1, description="What to build: the feature, in a sentence.")
    workflow: str | None = Field(
        None, description="Workflow id or file path; default: the configured default workflow."
    )
    feature: str | None = Field(None, description="Existing feature (NNN-name); default new.")
    inputs: dict[str, Any] = Field(default_factory=dict)


class ValidateWorkflow(BaseModel):
    yaml: str


class CreateWorkflow(ValidateWorkflow):
    based_on: str


class UpdateWorkflow(ValidateWorkflow):
    revision: str


# ----------------------------------------------------------------- errors


def _status_for(exc: Exception) -> int:
    message = str(exc)
    if isinstance(exc, publish.WorkflowConflict):
        return 409
    if isinstance(exc, publish.WorkflowWriteError):
        return 500
    if isinstance(exc, views.ViewError) or message.startswith("No "):
        return 404
    if isinstance(exc, LockHeld) or "already has an active run" in message:
        return 409
    if isinstance(exc, InputError | WorkflowError | EngineError):
        return 422
    if isinstance(exc, RunError | TransitionError | WorkItemError):
        return 409
    return 400


EXPECTED: tuple[type[Exception], ...] = (
    views.ViewError,
    RunError,
    TransitionError,
    LockHeld,
    RepoError,
    FeatureError,
    GitError,
    WorktreeError,
    WorkflowError,
    publish.WorkflowConflict,
    publish.WorkflowWriteError,
    EngineError,
    ConfigError,
    WorkItemError,
)


# ------------------------------------------------------------------ state


class Server:
    """What the routes share: the store, the engines and the runs executing here."""

    def __init__(
        self,
        home: Home,
        db: Database,
        engines: EngineRegistry,
        config: Config,
        verifier: TokenVerifier | None = None,
    ):
        self.home = home
        self.db = db
        self.engines = engines
        if not engines.statuses:
            engines.refresh()
        self.config = config
        self.verifier = verifier  # people sign in when set; see stedra.api.deps
        self.tasks: dict[str, asyncio.Task[None]] = {}
        self.grill = GrillCoordinator(self)
        self.scheduler = Scheduler(self)  # started by the app's lifespan

    def runner(self) -> Runner:
        return Runner(self.db, self.home, engines=self.engines, config=self.config)

    async def launch(
        self, runner: Runner, run_id: str, *, repo_lock: locks.Lock | None = None
    ) -> None:
        """Execute a run in the background. Returns once it holds its repo or feature lock."""
        task = asyncio.create_task(
            self._execute(runner, run_id, repo_lock=repo_lock), name=f"run {run_id}"
        )
        self.tasks[run_id] = task
        task.add_done_callback(lambda _: self._forget(run_id, task))
        await asyncio.sleep(0)  # let it take the feature lock before we answer

    def _forget(self, run_id: str, task: asyncio.Task[None]) -> None:
        if self.tasks.get(run_id) is task:  # not a later task for the same run
            del self.tasks[run_id]

    def busy(self, run_id: str) -> bool:
        """Whether a task executing the run here hasn't returned yet."""
        task = self.tasks.get(run_id)
        return task is not None and not task.done()

    async def settle(self, run_id: str) -> None:
        """Wait (briefly) for a task whose run has stopped running, paused or failed, but
        that hasn't returned yet. Stops as soon as the run is running again or another task
        has taken it (the caller then refuses), so it never waits out a turn."""
        task = self.tasks.get(run_id)
        deadline = asyncio.get_running_loop().time() + SETTLE_SECONDS
        while task is not None and not task.done() and self.tasks.get(run_id) is task:
            run = store.get(self.db, Run, run_id)
            if run is None or run.status in (RunStatus.CREATED, RunStatus.RUNNING):
                return
            left = deadline - asyncio.get_running_loop().time()
            if left <= 0:
                return
            await asyncio.wait({task}, timeout=min(SETTLE_POLL_SECONDS, left))

    async def _execute(
        self, runner: Runner, run_id: str, *, repo_lock: locks.Lock | None = None
    ) -> None:
        try:
            await runner.execute(run_id, repo_lock=repo_lock)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # the run could not start; record why
            log.exception("run %s did not start", run_id)
            run = store.get(self.db, Run, run_id)
            if run is not None and run.status is RunStatus.CREATED:
                run.status = RunStatus.FAILED
                run.error = f"could not start: {exc}"
                run.ended_at = utcnow()
                store.update(self.db, run)
        finally:
            if repo_lock is not None:
                repo_lock.release()
            self.scheduler.wake()  # a slot may have freed up

    async def shutdown(self) -> None:
        """Stop the scheduler, then the runs executing here; they are marked failed and can
        be resumed."""
        await self.scheduler.stop()
        await self.grill.shutdown()
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError, Exception):
                await task
        _recover(self.db, self.home)


def _recover(db: Database, home: Home) -> int:
    """Fail the runs no process executes any more: running ones whose process died, and work
    item runs created but never launched (no task here executes runs yet, or any more)."""
    return len(recover_stale_runs(db, home)) + len(fail_unlaunched_runs(db, home))


async def _refresh_engine_registry(engines: EngineRegistry, interval_seconds: int) -> None:
    """Refresh engine capabilities periodically without blocking the server event loop."""
    while True:
        await asyncio.sleep(interval_seconds)
        worker = asyncio.create_task(asyncio.to_thread(engines.refresh))
        try:
            # Cancelling a to_thread await does not stop its thread; join the probe before
            # allowing lifespan shutdown to close the server and database.
            await asyncio.shield(worker)
        except asyncio.CancelledError:
            with suppress(Exception):
                await worker
            raise
        except Exception:
            log.exception("failed to refresh coding engine capabilities")


def _verifier(config: Config) -> TokenVerifier | None:
    auth = config.auth
    if not auth.issuer:
        return None
    return TokenVerifier(auth.issuer, auth.client_ids, groups_claim=auth.groups_claim)


def _cors_origins(home: Home | None) -> list[str]:
    """``server.cors_origins``, read when the app is built (middleware can't change later)."""
    if home is None:
        return []
    try:
        return load_config(home).server.cors_origins
    except ConfigError:
        return []  # the server refuses to start with it anyway


def create_app(
    home: Home | None = None,
    *,
    engines: Callable[[], EngineRegistry] | EngineRegistry | None = None,
    verifier: TokenVerifier | None = None,
    sample_data: bool | None = None,
) -> FastAPI:
    """Build the API. ``engines`` replaces the default engine registry (tests); ``verifier``
    replaces the token verifier built from ``auth.issuer`` (tests); ``sample_data``, when
    given, replaces ``server.sample_data`` (``sted serve --sample-data``)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        resolved_home = home or ensure_home()
        db = open_database(resolved_home)
        registry_ = engines() if callable(engines) else engines or default_registry()
        config = load_config(resolved_home)
        if sample_data is not None:
            config.server.sample_data = sample_data
        await asyncio.to_thread(registry_.refresh)
        server = Server(resolved_home, db, registry_, config, verifier or _verifier(config))
        recovered = _recover(db, resolved_home)
        if recovered:
            log.warning("marked %d interrupted run(s) failed", recovered)
        grill_interrupted = server.grill.recover()
        if grill_interrupted:
            log.warning(
                "%d interrupted Intention Foundation Grill turn(s) need reconciliation",
                grill_interrupted,
            )
        app.state.server = server
        server.scheduler.start()
        discovery_task = asyncio.create_task(
            _refresh_engine_registry(registry_, config.agent_discovery.refresh_interval_seconds),
            name="engine-discovery-refresh",
        )
        from stedra.grill import store as grill_store

        for known in store.select(db, Repo):
            grill_session = grill_store.active_session(db, known.id)
            if (
                grill_session is not None
                and grill_store.next_queued_turn(db, grill_session.id) is not None
            ):
                await server.grill.launch(known, grill_session)
        try:
            yield
        finally:
            discovery_task.cancel()
            with suppress(asyncio.CancelledError):
                await discovery_task
            await server.shutdown()
            db.close()

    app = FastAPI(
        title="Stedra",
        version=__version__,
        description="Spec-driven development workflows with traceability and cost tracking.",
        lifespan=lifespan,
    )

    async def expected_errors(request: Request, exc: Exception) -> JSONResponse:
        body: dict[str, Any] = {"detail": str(exc)}
        return JSONResponse(body, status_code=_status_for(exc))

    for error in EXPECTED:
        app.add_exception_handler(error, expected_errors)

    async def forbidden(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=403)

    async def refused_token(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": f"invalid token: {exc}"}, status_code=401)

    app.add_exception_handler(Forbidden, forbidden)
    app.add_exception_handler(OidcError, refused_token)

    origins = _cors_origins(home)
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["*"],
            allow_headers=["*"],
            # the audit CSV's next page and file name, read by web clients
            expose_headers=["X-Next-Before", "Content-Disposition"],
        )

    auth = [Depends(current_principal)]  # read routes: anyone signed in
    app.include_router(routes_access.router)
    app.include_router(routes_work_items.router)
    app.include_router(routes_work_item_draft.router)
    app.include_router(routes_dashboard.router)
    app.include_router(routes_integrations.router)
    app.include_router(routes_grill.router)
    app.include_router(routes_audit.router)

    def done(
        server: Server,
        p: Principal,
        action: str,
        repo: Repo | None = None,
        run_id: str | None = None,
        **detail: Any,
    ) -> None:
        """The audit row for a change made through the API (on a work item's run, the
        item's too)."""
        item = work_items.for_run(server.db, run_id) if run_id is not None else None
        audit.record(
            server.db,
            actor_id=p.id,
            actor_name=p.name,
            action=action,
            repo_id=repo.id if repo is not None else None,
            work_item_id=item.id if item is not None else None,
            run_id=run_id,
            detail=detail,
        )

    def owned_inputs(
        server: Server, p: Principal, repo: Repo | None, inputs: dict[str, Any]
    ) -> None:
        """Inputs a repo's settings own (its test command, the tools an agent may use) need
        the role that changes those settings."""
        if REPO_OWNED_INPUTS & set(inputs):
            require(server.db, p, Action.REPO_SETTINGS, repo)

    def gate_answers(
        server: Server,
        p: Principal,
        repo: Repo | None,
        definition: Workflow,
        inputs: dict[str, Any],
    ) -> None:
        """An input that answers a gate in advance is that gate's decision, so it needs the
        role that decides gates."""
        given = {name for name, value in inputs.items() if value not in (None, "")}
        if given & loader.gate_inputs(definition, Path(repo.path) if repo else None):
            require(server.db, p, Action.APPROVE, repo)

    def run_repo(server: Server, run_id: str) -> tuple[Run, Repo | None]:
        """The run (404 when unknown) and the repo it belongs to."""
        run = views.get_run(server.db, run_id)
        return run, store.get(server.db, Repo, run.repo_id)

    # ------------------------------------------------------------ health

    @app.get("/health", tags=["server"])
    def health(server: S) -> dict[str, Any]:
        """Liveness, version and how many runs execute in this server."""
        return {"status": "ok", "version": __version__, "active_runs": sorted(server.tasks)}

    # ------------------------------------------------------------- repos

    def repo_json(repo: Any) -> dict[str, Any]:
        data: dict[str, Any] = repo.model_dump(mode="json")
        return data

    @app.get("/repos", tags=["repos"], dependencies=auth)
    def list_repos(server: S) -> list[dict[str, Any]]:
        return [repo_json(r) for r in registry.list_repos(server.db)]

    @app.post("/repos", tags=["repos"], dependencies=auth, status_code=201)
    def add_repo(body: AddRepo, server: S, p: P) -> dict[str, Any]:
        """Register a local checkout (``path``) or clone a git ``url``. Admin."""
        require(server.db, p, Action.ADMIN, None)
        if bool(body.path) == bool(body.url):
            raise HTTPException(422, "give exactly one of path or url")
        source = body.url if body.url else str(body.path)
        if body.url and not registry.is_url(body.url):
            raise HTTPException(422, f"{body.url!r} is not a git URL")
        added = registry.add_repo(server.db, server.home, source, name=body.name)
        done(server, p, "add_repo", added, source=source)
        return repo_json(added)

    @app.get("/repos/{repo}", tags=["repos"], dependencies=auth)
    def get_repo(repo: str, server: S) -> dict[str, Any]:
        return repo_json(registry.get_repo(server.db, repo))

    @app.delete("/repos/{repo}", tags=["repos"], dependencies=auth)
    def remove_repo(
        repo: str, server: S, p: P, force: bool = False, delete_clone: bool = False
    ) -> dict[str, Any]:
        """Unregister a repo (``force`` when it has run history). Admin."""
        require(server.db, p, Action.ADMIN, None)
        removed = registry.remove_repo(
            server.db, server.home, repo, force=force, delete_clone=delete_clone
        )
        done(server, p, "remove_repo", removed, name=removed.name, delete_clone=delete_clone)
        return {"removed": removed.name}

    # --------------------------------------------------------- workflows

    def workflow_list(root: Path | None) -> list[dict[str, Any]]:
        out = []
        for item in loader.list_workflows(root):
            meta = item.workflow.definition.workflow if item.workflow else None
            work_item = (
                item.workflow is not None
                and not item.shadowed
                and work_items.is_work_item_workflow(item.workflow.definition)
            )
            out.append(
                {
                    "id": item.id,
                    "source": item.source,
                    "shadowed": item.shadowed,
                    "name": meta.name if meta else None,
                    "version": meta.version if meta else None,
                    "description": meta.description if meta else None,
                    "error": item.error,
                    "work_item": work_item,
                    "scope": meta.scope if meta else None,
                }
            )
        return out

    def loaded_workflow_json(loaded: loader.LoadedWorkflow) -> dict[str, Any]:
        content = loaded.path.read_bytes()
        return {
            "id": loaded.id,
            "source": loaded.source,
            "definition": loaded.definition.model_dump(mode="json", by_alias=True),
            "effective_hooks": loader.effective_hooks(loaded.definition),
            "yaml": content.decode("utf-8"),
            "revision": publish.revision(content),
        }

    def workflow_detail(workflow_id: str, root: Path | None) -> dict[str, Any]:
        if "/" in workflow_id or workflow_id.startswith("."):
            raise HTTPException(422, "use a workflow id")
        return loaded_workflow_json(loader.resolve(workflow_id, root))

    @app.post("/workflows/validate", tags=["workflows"], dependencies=auth)
    def validate_server_workflow(body: ValidateWorkflow, server: S, p: P) -> dict[str, Any]:
        require(server.db, p, Action.ADMIN, None)
        definition = loader.parse_workflow(body.yaml, "workflow YAML")
        return {
            "definition": definition.model_dump(mode="json", by_alias=True),
            "effective_hooks": loader.effective_hooks(definition),
        }

    @app.post("/workflows", tags=["workflows"], dependencies=auth, status_code=201)
    def create_server_workflow(body: CreateWorkflow, server: S, p: P) -> dict[str, Any]:
        require(server.db, p, Action.ADMIN, None)
        loaded = publish.create(body.yaml, body.based_on)
        done(server, p, "publish_workflow", workflow_id=loaded.id, source="builtin_copy")
        return loaded_workflow_json(loaded)

    @app.put("/workflows/{workflow_id}", tags=["workflows"], dependencies=auth)
    def update_server_workflow(
        workflow_id: str, body: UpdateWorkflow, server: S, p: P
    ) -> dict[str, Any]:
        require(server.db, p, Action.ADMIN, None)
        loaded = publish.update(workflow_id, body.yaml, body.revision)
        done(server, p, "publish_workflow", workflow_id=loaded.id, source="user")
        return loaded_workflow_json(loaded)

    @app.delete("/workflows/{workflow_id}", tags=["workflows"], dependencies=auth)
    def delete_server_workflow(
        workflow_id: str, server: S, p: P, revision: str = Query(...)
    ) -> dict[str, str]:
        require(server.db, p, Action.ADMIN, None)
        if (loader.BUILTIN_DIR / workflow_id).is_dir():
            raise HTTPException(422, "Built-in workflows cannot be deleted")
        if workflow_id == server.config.defaults.workflow:
            raise HTTPException(409, "Change the server's default workflow before deleting it")
        for repo in registry.list_repos(server.db):
            chosen = settings.repo_settings(server.db, repo.id)
            if workflow_id in (chosen.feature_workflow, chosen.bug_workflow):
                raise HTTPException(
                    409,
                    f"Change the Feature or Bug workflow in project {repo.name!r} "
                    "before deleting it",
                )
        publish.remove(workflow_id, revision)
        done(server, p, "delete_workflow", workflow_id=workflow_id)
        return {"removed": workflow_id}

    @app.get("/workflows", tags=["workflows"], dependencies=auth)
    def list_server_workflows(server: S) -> list[dict[str, Any]]:
        """The server's workflows, shared by every project: built-in and installed in
        ``$STEDRA_HOME/workflows``. ``work_item``: whether a work item can run it."""
        return workflow_list(None)

    @app.get("/workflows/{workflow_id}", tags=["workflows"], dependencies=auth)
    def get_server_workflow(workflow_id: str, server: S) -> dict[str, Any]:
        """A server workflow's definition, with the hooks that will run (built-ins included)."""
        return workflow_detail(workflow_id, None)

    @app.get("/repos/{repo}/workflows", tags=["workflows"], dependencies=auth)
    def list_workflows(repo: str, server: S) -> list[dict[str, Any]]:
        """Every workflow the repo can run: the server's plus the repo's own
        (``.stedra/workflows``, which shadow a server one with the same id); ``work_item``:
        whether a work item can run it (it takes a spec and isn't a ``-retry`` workflow).
        A shadowed one never runs, so it isn't."""
        return workflow_list(Path(registry.get_repo(server.db, repo).path))

    @app.get("/repos/{repo}/workflows/{workflow_id}", tags=["workflows"], dependencies=auth)
    def get_workflow(repo: str, workflow_id: str, server: S) -> dict[str, Any]:
        """A workflow's definition, with the hooks that will run (built-ins included)."""
        return workflow_detail(workflow_id, Path(registry.get_repo(server.db, repo).path))

    # ---------------------------------------------------------- features

    @app.get("/repos/{repo}/features", tags=["features"], dependencies=auth)
    def list_features(repo: str, server: S) -> list[dict[str, Any]]:
        """Features from the repo's branches and specs folders, with their run counts."""
        found = registry.get_repo(server.db, repo)
        counts = dict(
            server.db.execute(
                "SELECT f.name, COUNT(r.id) FROM features f"
                " LEFT JOIN runs r ON r.feature_id = f.id AND r.parent_run_id IS NULL"
                " WHERE f.repo_id = ? GROUP BY f.name",
                (found.id,),
            ).fetchall()
        )
        names = {f.name: f for f in features.list_features(Path(found.path))}
        out = []
        for name in sorted(set(names) | set(counts)):
            summary = names.get(name)
            out.append(
                {
                    "name": name,
                    "has_branch": bool(summary and summary.has_branch),
                    "has_specs_folder": bool(summary and summary.has_dir),
                    "runs": counts.get(name, 0),
                }
            )
        return out

    @app.get("/repos/{repo}/features/{feature}", tags=["features"], dependencies=auth)
    def get_feature(repo: str, feature: str, server: S) -> dict[str, Any]:
        """A feature's paths, which spec files exist, its worktree, runs and totals."""
        found = registry.get_repo(server.db, repo)
        root = Path(found.path)
        paths = features.feature_paths(root, feature)
        rows = store.select(server.db, Feature, "repo_id = ? AND name = ?", (found.id, feature))
        record = rows[0] if rows else None
        if record is None and not git.branch_exists(root, feature):
            raise views.ViewError(f"No feature {feature!r} in repo {found.name!r}")
        worktree = Path(record.worktree_path) if record and record.worktree_path else None
        base = worktree if worktree and worktree.exists() else root
        files_dir = base / paths.feature_dir.relative_to(root)
        return {
            **paths.to_json(),
            "branch_exists": git.branch_exists(root, feature),
            "worktree": str(worktree) if worktree else None,
            "files": {
                name: (files_dir / f"{name}.md").exists() for name in ("spec", "plan", "tasks")
            },
            "runs": (
                views.list_runs(server.db, repo=found, feature=record, limit=1000) if record else []
            ),
            "totals": (
                views.cost(server.db, "feature", repo=found, feature=record)["total"]
                if record
                else None
            ),
        }

    # -------------------------------------------------------------- runs

    async def started(
        server: Server, runner: Runner, run_id: str, *, repo_lock: locks.Lock | None = None
    ) -> dict[str, Any]:
        """Launch a created run and include any non-blocking guidance in its brief."""
        warnings = runner.last_warnings
        await server.launch(runner, run_id, repo_lock=repo_lock)
        current = views.get_run(server.db, run_id)
        return {
            **views.run_brief(server.db, current, server.home),
            "run_id": run_id,
            "warnings": warnings,
        }

    @app.post("/repos/{repo}/runs", tags=["runs"], dependencies=auth, status_code=202)
    async def start_run(repo: str, body: StartRun, server: S, p: P) -> dict[str, Any]:
        """Create a run and start it in the background. 409 when the feature or repo is busy;
        includes non-blocking ``warnings`` in the response when present."""
        found = registry.get_repo(server.db, repo)
        require(server.db, p, Action.WORK, found)
        owned_inputs(server, p, found, body.inputs)
        requested = body.workflow or server.config.defaults.workflow
        workflow = loader.resolve(requested, Path(found.path))
        gate_answers(server, p, found, workflow.definition, body.inputs)
        runner = server.runner()
        run = runner.create_run(
            found, workflow, body.inputs, feature=body.feature, started_by=speaker(p, None)
        )
        done(server, p, "start_run", found, run.id, workflow=run.workflow_id)
        return await started(server, runner, run.id)

    @app.post("/repos/{repo}/builds", tags=["runs"], dependencies=auth, status_code=202)
    async def start_build(repo: str, body: StartBuild, server: S, p: P) -> dict[str, Any]:
        """Build a feature with ``spec`` as the default workflow's initial input."""
        found = registry.get_repo(server.db, repo)
        require(server.db, p, Action.WORK, found)
        owned_inputs(server, p, found, body.inputs)
        runner = server.runner()
        requested = body.workflow or server.config.defaults.workflow
        loaded = loader.resolve(requested, Path(found.path))
        inputs = build_description_inputs(loaded.definition, body.spec, body.inputs)
        gate_answers(server, p, found, loaded.definition, inputs)
        run = runner.create_run(
            found, loaded, inputs, feature=body.feature, started_by=speaker(p, None)
        )
        done(server, p, "start_build", found, run.id, workflow=run.workflow_id)
        return await started(server, runner, run.id)

    @app.get("/runs", tags=["runs"], dependencies=auth)
    def list_runs(
        server: S,
        repo: str | None = None,
        feature: str | None = None,
        status: RunStatusName | None = None,
        since: datetime | None = None,
        limit: Annotated[int, Query(ge=1, le=1000)] = 50,
    ) -> list[dict[str, Any]]:
        """Root runs, newest first. ``feature`` needs ``repo``."""
        found = registry.get_repo(server.db, repo) if repo else None
        feat = None
        if feature is not None:
            if found is None:
                raise HTTPException(422, "feature needs repo")
            feat = views.find_feature(server.db, found, feature)
        return views.list_runs(
            server.db,
            repo=found,
            feature=feat,
            status=RunStatus(status) if status else None,
            since=since,
            limit=limit,
        )

    @app.get("/runs/{run_id}", tags=["runs"], dependencies=auth)
    def get_run(run_id: str, server: S) -> dict[str, Any]:
        """Status, current step, the gate it waits at, every step and totals."""
        return views.run_detail(server.db, server.home, run_id)

    @app.get("/runs/{run_id}/steps/{exec_id}", tags=["runs"], dependencies=auth)
    def get_step(run_id: str, exec_id: str, server: S) -> dict[str, Any]:
        """One step execution: totals, hooks (with their own cost and files), files,
        actions."""
        row = store.get(server.db, StepExec, exec_id)
        if row is None or row.run_id not in views.run_tree(server.db, run_id):
            raise views.ViewError(f"No step execution {exec_id!r} in run {run_id}")
        return records.step_record(server.db, RunFiles(server.home.run_dir(row.run_id)), row)

    @app.get("/runs/{run_id}/trace", tags=["runs"], dependencies=auth)
    def get_trace(run_id: str, server: S, step: str | None = None) -> dict[str, Any]:
        """Every action per step, hooks nested."""
        return views.trace(server.db, server.home, run_id, step)

    @app.get("/runs/{run_id}/changes", tags=["runs"], dependencies=auth)
    def get_changes(run_id: str, server: S, step: str | None = None) -> dict[str, Any]:
        """Files and lines changed per step."""
        return views.changes(server.db, server.home, run_id, step)

    @app.get("/runs/{run_id}/events", tags=["runs"], dependencies=auth, response_model=None)
    def get_events(
        run_id: str,
        request: Request,
        server: S,
        after: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=5000)] = 500,
        stream: bool = False,
        last_event_id: Annotated[str | None, Header()] = None,
    ) -> dict[str, Any] | StreamingResponse:
        """The run's event log. Paged by ``after`` (the last ``seq`` seen); with
        ``stream=true`` a Server-Sent Events stream that ends when the run stops."""
        views.get_run(server.db, run_id)
        log_path = server.home.run_dir(run_id) / "log.jsonl"
        if stream:
            start = int(last_event_id) if last_event_id and last_event_id.isdigit() else after
            return StreamingResponse(
                run_events.stream(
                    server.db, run_id, log_path, start, disconnected=request.is_disconnected
                ),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )
        page = run_events.read(log_path, after, limit)
        return {"run_id": run_id, "events": page, "next": page[-1]["seq"] if page else after}

    @app.post("/runs/{run_id}/resume", tags=["runs"], dependencies=auth, status_code=202)
    async def resume_run(run_id: str, body: ResumeRun, server: S, p: P) -> dict[str, Any]:
        """Continue a paused or failed run, with new inputs or a gate decision (a decision
        needs the Tech lead role, as at ``/gates``)."""
        _, found = run_repo(server, run_id)
        require(server.db, p, Action.WORK if body.choice is None else Action.APPROVE, found)
        owned_inputs(server, p, found, body.inputs)
        if body.inputs:
            definition = RunFiles(server.home.run_dir(run_id)).definition
            gate_answers(
                server,
                p,
                found,
                loader.parse_workflow(definition.read_text(), str(definition)),
                body.inputs,
            )
        inputs = body.inputs
        item = work_items.for_run(server.db, run_id)
        if item is not None:  # a work item's runs take these from the repo's settings
            inputs = work_items.resume_inputs(server.db, item, inputs)
        await server.settle(run_id)  # the task that paused or failed it may not have returned
        if body.choice is not None or body.selected_skills is not None:
            current = views.get_run(server.db, run_id)
            waiting = views.waiting_gate(server.home, current)
            if waiting is not None:
                inputs = {
                    **inputs,
                    **gates.selection_inputs(
                        server,
                        current,
                        str(waiting["step_id"]),
                        body.choice or "",
                        body.selected_skills,
                    ),
                }
            elif body.selected_skills is not None:
                raise HTTPException(422, "selected_skills requires a waiting skills gate")
        runner = server.runner()
        runner.prepare_resume(run_id, inputs, choice=body.choice)
        await server.launch(runner, run_id)
        done(server, p, "resume_run", found, run_id, choice=body.choice)
        return views.run_brief(server.db, views.get_run(server.db, run_id), server.home)

    @app.post("/runs/{run_id}/gates/{step_id}", tags=["runs"], dependencies=auth, status_code=202)
    async def decide_gate(
        run_id: str, step_id: str, body: GateDecision, server: S, p: P
    ) -> dict[str, Any]:
        """Answer the gate the run waits at and resume it. Tech lead."""
        run, found = run_repo(server, run_id)
        require(server.db, p, Action.APPROVE, found)
        await gates.decide(server, run, body.choice, step_id, body.selected_skills)
        details: dict[str, Any] = {"step_id": step_id, "choice": body.choice}
        if body.selected_skills is not None:
            details["selected_skills"] = body.selected_skills
        done(server, p, "decide_gate", found, run_id, **details)
        return views.run_brief(server.db, views.get_run(server.db, run_id), server.home)

    @app.post("/runs/{run_id}/abort", tags=["runs"], dependencies=auth)
    async def abort_run(
        run_id: str, server: S, p: P, body: AbortRun | None = None
    ) -> dict[str, Any]:
        """Abort a run; a running one stops at its next engine event. A work item's run
        needs a `reason` (422 without one), shown on the item with who aborted it."""
        _, found = run_repo(server, run_id)
        require(server.db, p, Action.WORK, found)
        reason = (body.reason or "").strip() if body is not None else ""
        item = work_items.for_run(server.db, run_id)
        if item is not None and not reason:
            raise HTTPException(422, "Aborting a work item's run needs a reason")
        if item is not None and item.latest_run_id == run_id:
            work_items.abort(server, item, speaker(p, None) or p.name, reason)
        else:
            server.runner().request_abort(run_id)
        done(server, p, "abort_run", found, run_id, **({"reason": reason} if reason else {}))
        return views.run_brief(server.db, views.get_run(server.db, run_id), server.home)

    # ------------------------------------------------------------- costs

    @app.get("/costs", tags=["costs"], dependencies=auth)
    def get_costs(
        server: S,
        repo: str | None = None,
        feature: str | None = None,
        run: str | None = None,
        group_by: GroupByName = "run",
        from_: Annotated[datetime | None, Query(alias="from")] = None,
        to: datetime | None = None,
    ) -> dict[str, Any]:
        """Cost, tokens and changes grouped by step, run, feature, repo, day or user."""
        found = registry.get_repo(server.db, repo) if repo else None
        feat = None
        if feature is not None:
            if found is None:
                raise HTTPException(422, "feature needs repo")
            feat = views.find_feature(server.db, found, feature)
        return views.cost(
            server.db, group_by, repo=found, feature=feat, run_id=run, since=from_, until=to
        )

    return app
