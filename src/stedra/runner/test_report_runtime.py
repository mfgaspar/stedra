"""Runtime hooks that record framework test results without parsing console output."""

from __future__ import annotations

import json
import os
import traceback
import unittest
import uuid
from pathlib import Path
from typing import Any


def _write_report(framework: str, tests: list[dict[str, str | None]]) -> None:
    directory = os.environ.get("STEDRA_TEST_REPORT_DIR")
    if not directory:
        return
    Path(directory).mkdir(parents=True, exist_ok=True)
    path = Path(directory) / f"{framework}-{os.getpid()}-{uuid.uuid4().hex}.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps({"framework": framework, "tests": tests}),
        encoding="utf-8",
    )
    temporary.replace(path)


class _RecordingTestResult(unittest.TextTestResult):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.reported_tests: dict[str, dict[str, str | None]] = {}

    def startTest(self, test: unittest.case.TestCase) -> None:
        super().startTest(test)
        self.reported_tests[test.id()] = {
            "name": test.id(),
            "status": "passed",
            "detail": None,
        }

    def addFailure(self, test: unittest.case.TestCase, err: tuple[Any, ...]) -> None:
        super().addFailure(test, err)
        self._record_failure(test, err)

    def addError(self, test: unittest.case.TestCase, err: tuple[Any, ...]) -> None:
        super().addError(test, err)
        self._record_failure(test, err)

    def addSkip(self, test: unittest.case.TestCase, reason: str) -> None:
        super().addSkip(test, reason)
        self.reported_tests[test.id()] = {
            "name": test.id(),
            "status": "skipped",
            "detail": reason,
        }

    def addExpectedFailure(
        self, test: unittest.case.TestCase, err: tuple[Any, ...]
    ) -> None:
        super().addExpectedFailure(test, err)
        self.reported_tests[test.id()] = {
            "name": test.id(),
            "status": "skipped",
            "detail": None,
        }

    def addUnexpectedSuccess(self, test: unittest.case.TestCase) -> None:
        super().addUnexpectedSuccess(test)
        self.reported_tests[test.id()] = {
            "name": test.id(),
            "status": "failed",
            "detail": "Unexpected success",
        }

    def stopTestRun(self) -> None:
        super().stopTestRun()
        _write_report("unittest", list(self.reported_tests.values()))

    def _record_failure(self, test: unittest.case.TestCase, err: tuple[Any, ...]) -> None:
        detail = "".join(traceback.format_exception(*err)).strip()
        self.reported_tests[test.id()] = {
            "name": test.id(),
            "status": "failed",
            "detail": detail[-8000:] or None,
        }


class _RecordingTestRunner(unittest.TextTestRunner):
    resultclass = _RecordingTestResult


def install_unittest_reporter() -> None:
    """Install a TestResult observer in the child process used for a run."""
    from unittest import main as unittest_main
    from unittest import runner as unittest_runner

    runner_attribute = "TextTestRunner"
    setattr(unittest, runner_attribute, _RecordingTestRunner)
    setattr(unittest_runner, runner_attribute, _RecordingTestRunner)
    setattr(unittest_main, runner_attribute, _RecordingTestRunner)


class _PytestReporter:
    def __init__(self) -> None:
        self.cases: dict[str, dict[str, str | None]] = {}

    def pytest_runtest_logreport(self, report: Any) -> None:
        if report.when not in {"call", "setup", "teardown"}:
            return
        if report.when != "call" and report.passed:
            return
        status = "failed" if report.failed else "skipped" if report.skipped else "passed"
        current = self.cases.get(report.nodeid)
        if current and current["status"] == "failed":
            return
        detail = report.longreprtext.strip() if report.failed else None
        self.cases[report.nodeid] = {
            "name": report.nodeid,
            "status": status,
            "detail": detail[-8000:] if detail else None,
        }

    def pytest_sessionfinish(self, session: Any, exitstatus: int) -> None:
        _write_report("pytest", list(self.cases.values()))


_pytest_reporter = _PytestReporter()


def pytest_configure(config: Any) -> None:
    """Pytest plugin entry point, loaded through ``PYTEST_PLUGINS``."""
    config.pluginmanager.register(_pytest_reporter, "stedra-test-evidence")


def pytest_unconfigure(config: Any) -> None:
    config.pluginmanager.unregister(_pytest_reporter)
