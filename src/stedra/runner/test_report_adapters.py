"""Normalize machine-readable reports emitted by supported test frameworks."""

from __future__ import annotations

import json
import os
import shlex
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, TypedDict

from stedra.runner.test_reports import (
    ProcessStatus,
    TestCaseReport,
    TestCaseStatus,
    TestGroup,
    TestReport,
    TestReportStatus,
    is_test_command,
)

FrameworkReportFormat = Literal[
    "junit_xml",
    "trx_xml",
    "go_json",
    "jest_json",
    "mocha_json",
    "playwright_json",
    "unittest_json",
]


class _Case(TypedDict):
    name: str
    status: TestCaseStatus
    detail: str | None


def _failure_detail(element: ET.Element) -> str | None:
    message = element.attrib.get("message", "").strip()
    body = (element.text or "").strip()
    detail = "\n".join(part for part in (message, body) if part)
    return detail or None


def _junit_cases(root: ET.Element) -> list[_Case]:
    cases: list[_Case] = []
    for testcase in root.iter("testcase"):
        name = testcase.attrib.get("name", "").strip()
        if not name:
            continue
        classname = testcase.attrib.get("classname", "").strip()
        case_name = f"{classname}.{name}" if classname else name
        failure = next(
            (child for child in testcase if child.tag in {"failure", "error"}),
            None,
        )
        skipped = next((child for child in testcase if child.tag == "skipped"), None)
        if failure is not None:
            cases.append(
                {"name": case_name, "status": "failed", "detail": _failure_detail(failure)}
            )
        elif skipped is not None:
            cases.append(
                {"name": case_name, "status": "skipped", "detail": _failure_detail(skipped)}
            )
        else:
            cases.append({"name": case_name, "status": "passed", "detail": None})
    return cases


def _go_cases(data: bytes) -> list[_Case]:
    results: dict[str, _Case] = {}
    output: dict[str, list[str]] = {}
    for line in data.splitlines():
        try:
            event = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return []
        if not isinstance(event, dict):
            return []
        test_name = event.get("Test")
        action = event.get("Action")
        if not isinstance(test_name, str) or not isinstance(action, str):
            continue
        if action == "output":
            text = event.get("Output")
            if isinstance(text, str) and text.strip():
                output.setdefault(test_name, []).append(text.strip())
        elif action in {"pass", "fail", "skip"}:
            status_by_action: dict[str, TestCaseStatus] = {
                "pass": "passed",
                "fail": "failed",
                "skip": "skipped",
            }
            status = status_by_action[action]
            results[test_name] = {
                "name": test_name,
                "status": status,
                "detail": None,
            }
    for name, case in results.items():
        if case["status"] == "failed" and output.get(name):
            case["detail"] = "\n".join(output[name])
    return list(results.values())


def _jest_cases(value: object) -> list[_Case]:
    if not isinstance(value, dict) or not isinstance(value.get("testResults"), list):
        return []
    cases: list[_Case] = []
    for suite in value["testResults"]:
        if not isinstance(suite, dict) or not isinstance(suite.get("assertionResults"), list):
            continue
        suite_name = suite.get("name")
        for assertion in suite["assertionResults"]:
            if not isinstance(assertion, dict):
                continue
            full_name = assertion.get("fullName") or assertion.get("title")
            status_value = assertion.get("status")
            if not isinstance(full_name, str) or not isinstance(status_value, str):
                continue
            status_by_value: dict[str, TestCaseStatus] = {
                "passed": "passed",
                "failed": "failed",
                "pending": "skipped",
                "todo": "skipped",
                "disabled": "skipped",
            }
            status = status_by_value.get(status_value.lower())
            if status is None:
                continue
            name = f"{suite_name} :: {full_name}" if isinstance(suite_name, str) else full_name
            messages = assertion.get("failureMessages")
            detail = (
                "\n".join(
                    message.strip()
                    for message in messages
                    if isinstance(message, str) and message.strip()
                )
                if isinstance(messages, list)
                else None
            )
            cases.append({"name": name, "status": status, "detail": detail or None})
    return cases


def _mocha_cases(value: object) -> list[_Case]:
    if not isinstance(value, dict) or not isinstance(value.get("tests"), list):
        return []
    cases: list[_Case] = []
    for test in value["tests"]:
        if not isinstance(test, dict):
            continue
        name = test.get("fullTitle") or test.get("title")
        if not isinstance(name, str):
            continue
        pending = test.get("pending") is True or test.get("state") == "pending"
        status: TestCaseStatus = (
            "skipped" if pending else "passed" if test.get("state") == "passed" else "failed"
        )
        error = test.get("err")
        detail = None
        if isinstance(error, dict):
            message = error.get("message")
            stack = error.get("stack")
            detail = "\n".join(
                value.strip()
                for value in (message, stack)
                if isinstance(value, str) and value.strip()
            ) or None
        cases.append({"name": name, "status": status, "detail": detail})
    return cases


def _playwright_cases(value: object) -> list[_Case]:
    if not isinstance(value, dict) or not isinstance(value.get("suites"), list):
        return []
    cases: list[_Case] = []

    def visit(suites: list[object], parents: tuple[str, ...] = ()) -> None:
        for suite in suites:
            if not isinstance(suite, dict):
                continue
            title = suite.get("title")
            path = parents + ((title,) if isinstance(title, str) and title else ())
            specs = suite.get("specs")
            if isinstance(specs, list):
                for spec in specs:
                    if not isinstance(spec, dict):
                        continue
                    spec_title = spec.get("title")
                    if not isinstance(spec_title, str):
                        continue
                    location = spec.get("file")
                    name = "::".join(part for part in (*path, spec_title) if part)
                    if isinstance(location, str) and location:
                        name = f"{location}::{name}"
                    tests = spec.get("tests")
                    results = [
                        result
                        for test in tests if isinstance(test, dict)
                        for result in test.get("results", []) if isinstance(result, dict)
                    ] if isinstance(tests, list) else []
                    statuses = [result.get("status") for result in results]
                    failed = any(
                        state in {"failed", "timedOut", "interrupted"} for state in statuses
                    )
                    skipped = bool(statuses) and all(state == "skipped" for state in statuses)
                    detail = "\n".join(
                        error.get("message", "").strip()
                        for result in results
                        for error in result.get("errors", [])
                        if isinstance(error, dict)
                        and isinstance(error.get("message"), str)
                        and error["message"].strip()
                    ) or None
                    cases.append(
                        {
                            "name": name,
                            "status": "failed" if failed else "skipped" if skipped else "passed",
                            "detail": detail,
                        }
                    )
            child_suites = suite.get("suites")
            if isinstance(child_suites, list):
                visit(child_suites, path)

    visit(value["suites"])
    return cases


def _trx_cases(data: bytes) -> list[_Case]:
    root = ET.fromstring(data)
    cases: list[_Case] = []
    for result in root.iter():
        if result.tag.rsplit("}", maxsplit=1)[-1] != "UnitTestResult":
            continue
        name = result.attrib.get("testName", "").strip()
        outcome = result.attrib.get("outcome", "").lower()
        if not name:
            continue
        status: TestCaseStatus = (
            "passed"
            if outcome == "passed"
            else "skipped"
            if outcome in {"notexecuted", "inconclusive", "aborted"}
            else "failed"
        )
        error_info = next(
            (
                element
                for element in result.iter()
                if element.tag.rsplit("}", maxsplit=1)[-1] == "ErrorInfo"
            ),
            None,
        )
        detail = None
        if error_info is not None:
            detail = "\n".join(
                (element.text or "").strip()
                for element in error_info
                if element.text and element.text.strip()
            ) or None
        cases.append({"name": name, "status": status, "detail": detail})
    return cases


def _unittest_cases(value: object) -> list[_Case]:
    if not isinstance(value, dict) or not isinstance(value.get("tests"), list):
        return []
    cases: list[_Case] = []
    for test in value["tests"]:
        if not isinstance(test, dict):
            continue
        name = test.get("name")
        status_value = test.get("status")
        if not isinstance(name, str) or not isinstance(status_value, str):
            continue
        status_by_value: dict[str, TestCaseStatus] = {
            "passed": "passed",
            "failed": "failed",
            "error": "failed",
            "skipped": "skipped",
            "expected_failure": "skipped",
            "unexpected_success": "failed",
        }
        status = status_by_value.get(status_value.lower())
        if status is None:
            continue
        detail = test.get("detail")
        cases.append(
            {
                "name": name,
                "status": status,
                "detail": detail if isinstance(detail, str) and detail.strip() else None,
            }
        )
    return cases


def _parse(data: bytes, format: FrameworkReportFormat) -> tuple[list[_Case], str | None]:
    try:
        if format == "junit_xml":
            root = ET.fromstring(data)
            cases = _junit_cases(root)
            suite_name = root.attrib.get("name")
            return cases, suite_name
        if format == "trx_xml":
            return _trx_cases(data), "Test results"
        if format == "go_json":
            return _go_cases(data), None
        value = json.loads(data)
        if format == "jest_json":
            return _jest_cases(value), None
        if format == "mocha_json":
            return _mocha_cases(value), None
        if format == "playwright_json":
            return _playwright_cases(value), None
        return _unittest_cases(value), None
    except (ET.ParseError, json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return [], None


def _counts(cases: list[_Case]) -> tuple[int, int, int]:
    return (
        sum(case["status"] == "passed" for case in cases),
        sum(case["status"] == "failed" for case in cases),
        sum(case["status"] == "skipped" for case in cases),
    )


def _status(cases: list[_Case], process_status: ProcessStatus) -> tuple[TestReportStatus, bool]:
    failed_case = any(case["status"] == "failed" for case in cases)
    process_failed = process_status == "failed"
    inconsistent = bool(cases) and process_status != "unknown" and failed_case != process_failed
    if failed_case or process_failed:
        return "failed", inconsistent
    if process_status == "passed" or cases:
        return "passed", inconsistent
    return "unknown", inconsistent


def normalize_framework_report(
    data: bytes,
    *,
    format: FrameworkReportFormat,
    report_id: str,
    run_id: str,
    step_id: str,
    framework: str,
    reporter: str,
    process_status: ProcessStatus,
    group: TestGroup = "unit",
) -> TestReport:
    """Validate and normalize a framework report artifact without reading process output."""
    cases, suite_name = _parse(data, format)
    state: Literal["generated", "invalid"] = "generated" if cases or suite_name else "invalid"
    passed, failed, skipped = _counts(cases)
    status, inconsistent = _status(cases, process_status)
    total = len(cases) if state == "generated" else None
    summary = (
        f"{total} tests: {passed} passed, {failed} failed, {skipped} skipped"
        if total is not None
        else None
    )
    if state == "invalid":
        status = "unknown"
        inconsistent = False
    report_group: TestGroup = (
        "e2e" if framework in {"playwright", "cypress"} else group
    )
    return {
        "id": report_id,
        "schema_version": 2,
        "run_id": run_id,
        "step_id": step_id,
        "evidence_source": "framework" if state == "generated" else "unavailable",
        "report_state": state,
        "framework": framework if state == "generated" else None,
        "reporter": reporter if state == "generated" else None,
        "group": report_group,
        "suite": suite_name or framework,
        "status": status,
        "process_status": process_status,
        "inconsistent": inconsistent,
        "total": total,
        "passed": passed if total is not None else None,
        "failed": failed if total is not None else None,
        "skipped": skipped if total is not None else None,
        "summary": summary,
        "cases": [TestCaseReport(**case) for case in cases] if state == "generated" else [],
    }


def unavailable_test_report(
    *,
    report_id: str,
    run_id: str,
    step_id: str,
    process_status: ProcessStatus,
    report_state: Literal["unsupported", "invalid", "interrupted"] = "unsupported",
    framework: str | None = None,
    group: TestGroup = "unit",
) -> TestReport:
    """Represent a recognized test invocation whose framework report is unavailable."""
    return {
        "id": report_id,
        "schema_version": 2,
        "run_id": run_id,
        "step_id": step_id,
        "evidence_source": "unavailable",
        "report_state": report_state,
        "framework": framework,
        "reporter": None,
        "group": group,
        "suite": framework or "Test report",
        "status": "unknown",
        "process_status": process_status,
        "inconsistent": False,
        "total": None,
        "passed": None,
        "failed": None,
        "skipped": None,
        "summary": {
            "unsupported": "No supported framework report was produced.",
            "invalid": "The framework report could not be validated.",
            "interrupted": "Test execution ended before a report was completed.",
        }[report_state],
        "cases": [],
    }


def _framework(command: str) -> str | None:
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        return None
    if not tokens:
        return None
    if tokens[0] in {"uv", "poetry", "pipenv"} and len(tokens) > 2 and tokens[1] == "run":
        tokens = tokens[2:]
    if not tokens:
        return None
    executable = tokens[0].rsplit("/", maxsplit=1)[-1].lower()
    if executable in {"python", "python3", "python3.11", "python3.12"}:
        if len(tokens) >= 3 and tokens[1:3] == ["-m", "unittest"]:
            return "unittest"
        if len(tokens) >= 3 and tokens[1:3] == ["-m", "pytest"]:
            return "pytest"
    aliases = {
        "go": "go",
        "cargo": "cargo",
        "pytest": "pytest",
        "unittest": "unittest",
        "jest": "jest",
        "vitest": "vitest",
        "mocha": "mocha",
        "playwright": "playwright",
        "cypress": "cypress",
        "dotnet": ".NET",
        "mvn": "Maven",
        "gradle": "Gradle",
        "nosetests": "nose",
        "nosetests3": "nose",
        "tox": "tox",
    }
    if executable in aliases:
        return aliases[executable]
    if executable in {"npm", "pnpm", "yarn", "bun"} and len(tokens) > 1:
        return "JavaScript test runner"
    if executable in {"npx", "bunx"}:
        for candidate in ("vitest", "jest", "mocha", "playwright", "cypress"):
            if candidate in tokens:
                return candidate
    return None


@dataclass
class TestReportSession:
    report_dir: Path
    env: dict[str, str]
    command: str | None
    framework: str | None
    observed_frameworks: list[str | None] = field(default_factory=list)

    def observe_command(self, command: str) -> None:
        if is_test_command(command):
            self.observed_frameworks.append(_framework(command))

    def collect(
        self,
        run_id: str,
        step_id: str,
        process_status: ProcessStatus,
    ) -> list[TestReport]:
        reports: list[TestReport] = []
        attempted_frameworks: set[str] = set()
        group_source = " ".join(
            [
                step_id,
                self.command or "",
                *(framework or "" for framework in self.observed_frameworks),
                self.framework or "",
            ]
        ).lower()
        group: TestGroup = (
            "e2e"
            if any(name in group_source for name in ("playwright", "cypress", "e2e"))
            else "integration"
            if "integration" in group_source
            else "unit"
        )
        for path in sorted(self.report_dir.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in {".json", ".jsonl", ".xml", ".trx"}:
                continue
            framework_hint = _framework_hint(path, self.framework)
            try:
                data = path.read_bytes()
            except OSError:
                if framework_hint:
                    attempted_frameworks.add(framework_hint)
                reports.append(
                    unavailable_test_report(
                        report_id=path.stem,
                        run_id=run_id,
                        step_id=step_id,
                        process_status=process_status,
                        report_state="invalid",
                        framework=framework_hint,
                        group=group,
                    )
                )
                continue
            try:
                report_format, framework, reporter = _artifact_format(path, data)
            except (ValueError, UnicodeDecodeError):
                if framework_hint:
                    attempted_frameworks.add(framework_hint)
                reports.append(
                    unavailable_test_report(
                        report_id=path.stem,
                        run_id=run_id,
                        step_id=step_id,
                        process_status=process_status,
                        report_state="invalid",
                        framework=framework_hint,
                        group=group,
                    )
                )
                continue
            attempted_frameworks.add(framework)
            reports.append(
                normalize_framework_report(
                    data,
                    format=report_format,
                    report_id=path.stem,
                    run_id=run_id,
                    step_id=step_id,
                    framework=framework,
                    reporter=reporter,
                    process_status=process_status,
                    group=group,
                )
            )
        expected_frameworks = list(self.observed_frameworks)
        if self.command and is_test_command(self.command):
            expected_frameworks.append(self.framework)
        for index, expected_framework in enumerate(expected_frameworks):
            javascript_frameworks = {"jest", "vitest", "mocha", "playwright", "cypress"}
            python_frameworks = {"pytest", "unittest", "nose"}
            framework_match = expected_framework in attempted_frameworks
            if expected_framework == "JavaScript test runner":
                framework_match = bool(attempted_frameworks & javascript_frameworks)
            elif expected_framework == "tox":
                framework_match = bool(attempted_frameworks & python_frameworks)
            if framework_match or (expected_framework is None and attempted_frameworks):
                continue
            reports.append(
                unavailable_test_report(
                    report_id=f"{step_id}:unavailable:{index}",
                    run_id=run_id,
                    step_id=step_id,
                    process_status=process_status,
                    framework=expected_framework,
                    group=group,
                )
            )
        return reports


def _framework_hint(path: Path, fallback: str | None = None) -> str | None:
    if path.suffix.lower() == ".trx":
        return ".NET"
    for parent in path.parents:
        if parent.name in {"maven", "gradle"}:
            return parent.name.capitalize()
    name = path.stem.split("-", maxsplit=1)[0].lower()
    aliases = {
        "dotnet": ".NET",
        "mvn": "Maven",
        "gradle": "Gradle",
        "nosetests": "nose",
        "nosetests3": "nose",
    }
    return aliases.get(name, name if name in {
        "go",
        "jest",
        "vitest",
        "mocha",
        "playwright",
        "cypress",
        "pytest",
        "unittest",
        "nose",
    } else fallback)


def _artifact_format(
    path: Path, data: bytes
) -> tuple[FrameworkReportFormat, str, str]:
    if path.suffix.lower() == ".trx":
        return "trx_xml", ".NET", "trx"
    if path.suffix.lower() == ".xml":
        framework = (
            path.parent.name.capitalize()
            if path.parent.name in {"maven", "gradle"}
            else path.stem.split("-", maxsplit=1)[0]
        )
        return "junit_xml", framework, "junit-xml"
    framework_hint = path.stem.split("-", maxsplit=1)[0]
    if framework_hint == "go":
        return "go_json", "go", "go-test-json"
    if framework_hint == "mocha" and path.suffix.lower() == ".jsonl":
        return "mocha_json", "mocha", "json"
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError("Report root must be an object")
    framework_value = value.get("framework")
    framework = (
        framework_value
        if isinstance(framework_value, str)
        else path.stem.split("-", maxsplit=1)[0]
    )
    if framework == "go":
        return "go_json", framework, "go-test-json"
    if framework in {"jest", "vitest"}:
        return "jest_json", framework, "json"
    if framework in {"mocha", "cypress"}:
        return "mocha_json", framework, "json"
    if framework == "playwright":
        return "playwright_json", framework, "json"
    if framework in {"unittest", "pytest"}:
        return "unittest_json", framework, "test-result"
    raise ValueError(f"Unsupported report framework: {framework}")


def create_test_report_session(
    command: str | None,
    *,
    report_dir: Path,
    env: Mapping[str, str],
) -> TestReportSession | None:
    """Prepare an isolated report directory and Python framework hooks for a run step."""
    framework = _framework(command) if command else None
    if command and not is_test_command(command):
        return None
    report_dir.mkdir(parents=True, exist_ok=True)
    support_dir = report_dir / "python-support"
    support_dir.mkdir(exist_ok=True)
    support_dir.joinpath("sitecustomize.py").write_text(
        "from stedra.runner.test_report_runtime import install_unittest_reporter\n"
        "install_unittest_reporter()\n",
        encoding="utf-8",
    )
    source_root = str(Path(__file__).resolve().parents[2])
    python_path = [str(support_dir), source_root]
    if env.get("PYTHONPATH"):
        python_path.append(env["PYTHONPATH"])
    plugin_name = "stedra.runner.test_report_runtime"
    plugins = [
        plugin.strip()
        for plugin in env.get("PYTEST_PLUGINS", "").split(",")
        if plugin.strip()
    ]
    if plugin_name not in plugins:
        plugins.append(plugin_name)
    wrapper_dir = report_dir / "bin"
    wrapper_dir.mkdir(exist_ok=True)
    wrapper = wrapper_dir / "stedra-test-report-wrapper"
    wrapper.write_text(
        "#!/usr/bin/env python3\n"
        "from stedra.runner.test_report_wrapper import main\n"
        "raise SystemExit(main())\n",
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    wrapper_names = (
        "go",
        "dotnet",
        "mvn",
        "gradle",
        "nosetests",
        "nosetests3",
        "jest",
        "vitest",
        "mocha",
        "playwright",
        "cypress",
        "npm",
        "pnpm",
        "yarn",
        "bun",
        "npx",
        "bunx",
    )
    if os.name != "nt":
        for name in wrapper_names:
            (wrapper_dir / name).symlink_to(wrapper.name)
    path_entries = [str(wrapper_dir)]
    if env.get("PATH"):
        path_entries.append(env["PATH"])
    child_env = {
        "STEDRA_TEST_REPORT_DIR": str(report_dir),
        "PYTHONPATH": os.pathsep.join(python_path),
        "PATH": os.pathsep.join(path_entries),
        "PYTEST_PLUGINS": ",".join(plugins),
    }
    return TestReportSession(report_dir, child_env, command, framework)
