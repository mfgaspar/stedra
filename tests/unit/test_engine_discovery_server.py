from __future__ import annotations

import threading
import time

from fastapi.testclient import TestClient

from stedra.api import app as api
from stedra.api.app import create_app
from stedra.engines.fake import FakeEngine
from stedra.engines.registry import EngineRegistry


class TrackingEngine(FakeEngine):
    def __init__(self) -> None:
        super().__init__(name="fake")
        self.probe_threads: list[int] = []

    def check(self) -> list[str]:
        self.probe_threads.append(threading.get_ident())
        return []


def _wait_for_probes(engine: TrackingEngine, count: int, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if len(engine.probe_threads) >= count:
            return True
        time.sleep(0.01)
    return False


def test_initial_refresh_finishes_before_scheduler_starts_off_event_loop(
    home, stedra_home, monkeypatch
) -> None:
    engine = TrackingEngine()
    engines = EngineRegistry({"fake": engine})
    scheduler_threads: list[int] = []
    refresh_threads: list[int] = []
    refresh = engines.refresh
    start_scheduler = api.Scheduler.start

    def refresh_registry() -> None:
        refresh_threads.append(threading.get_ident())
        refresh()

    def start(scheduler) -> None:
        assert engines.statuses["fake"].ready
        assert len(engine.probe_threads) == 1
        assert scheduler.server.engines is engines
        assert scheduler.server.runner().engines is engines
        scheduler_threads.append(threading.get_ident())
        start_scheduler(scheduler)

    monkeypatch.setattr(engines, "refresh", refresh_registry)
    monkeypatch.setattr(api.Scheduler, "start", start)

    with TestClient(create_app(home, engines=engines)) as client:
        assert client.get("/health").status_code == 200

    assert refresh_threads[0] != scheduler_threads[0]


def test_server_repeats_discovery_at_configured_interval(home, stedra_home) -> None:
    (stedra_home / "config.yml").write_text("agent_discovery:\n  refresh_interval_seconds: 1\n")
    engine = TrackingEngine()

    with TestClient(create_app(home, engines=EngineRegistry({"fake": engine}))):
        assert _wait_for_probes(engine, 2)


def test_server_cancels_discovery_refresh_on_shutdown(home, stedra_home) -> None:
    (stedra_home / "config.yml").write_text("agent_discovery:\n  refresh_interval_seconds: 1\n")
    engine = TrackingEngine()

    with TestClient(create_app(home, engines=EngineRegistry({"fake": engine}))):
        assert _wait_for_probes(engine, 1)

    time.sleep(1.1)
    assert len(engine.probe_threads) == 1


def test_shutdown_waits_for_inflight_discovery_probe(home, stedra_home, monkeypatch) -> None:
    (stedra_home / "config.yml").write_text("agent_discovery:\n  refresh_interval_seconds: 1\n")
    probe_started = threading.Event()
    release_probe = threading.Event()

    class BlockingEngine(TrackingEngine):
        def check(self) -> list[str]:
            self.probe_threads.append(threading.get_ident())
            if len(self.probe_threads) > 1:
                probe_started.set()
                if not release_probe.wait(5):
                    raise TimeoutError("test probe was not released")
            return []

    engine = BlockingEngine()
    shutdown_requested = threading.Event()
    shutdown_initiated = threading.Event()
    shutdown_complete = threading.Event()
    app_stopped = threading.Event()
    errors: list[BaseException] = []
    shutdown = api.Server.shutdown

    async def record_shutdown(server) -> None:
        await shutdown(server)
        shutdown_complete.set()

    monkeypatch.setattr(api.Server, "shutdown", record_shutdown)

    def serve() -> None:
        try:
            with TestClient(create_app(home, engines=EngineRegistry({"fake": engine}))):
                if not shutdown_requested.wait(5):
                    raise TimeoutError("test shutdown was not requested")
                shutdown_initiated.set()
        except BaseException as exc:
            errors.append(exc)
        finally:
            app_stopped.set()

    server_thread = threading.Thread(target=serve)
    server_thread.start()
    try:
        assert _wait_for_probes(engine, 1)
        assert probe_started.wait(3)
        shutdown_requested.set()
        assert shutdown_initiated.wait(3)
        assert not shutdown_complete.wait(0.1)
    finally:
        shutdown_requested.set()
        release_probe.set()
        assert shutdown_complete.wait(3)
        server_thread.join(3)

    assert app_stopped.is_set()
    assert not server_thread.is_alive()
    assert not errors
