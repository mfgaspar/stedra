"""Normalize recorded test output into durable, display-safe evidence."""

from __future__ import annotations

import re
import shlex
from typing import Literal, TypedDict

TestCaseStatus = Literal["passed", "failed", "skipped"]
TestReportStatus = Literal["passed", "failed", "unknown"]
TestGroup = Literal["unit", "integration", "e2e", "security_lint"]
ProcessStatus = Literal["passed", "failed", "unknown"]


class TestCaseReport(TypedDict):
    name: str
    status: TestCaseStatus
    detail: str | None


class TestReport(TypedDict):
    id: str
    schema_version: int
    run_id: str | None
    step_id: str
    evidence_source: Literal["framework", "output_derived", "unavailable"]
    report_state: Literal["generated", "unsupported", "invalid", "interrupted"]
    framework: str | None
    reporter: str | None
    group: TestGroup
    suite: str
    status: TestReportStatus
    process_status: ProcessStatus
    inconsistent: bool
    total: int | None
    passed: int | None
    failed: int | None
    skipped: int | None
    summary: str | None
    cases: list[TestCaseReport]


_CASE_PATTERNS = (
    re.compile(r"^\s*(.+?)\s+\(([^)]+)\)\s+\.\.\.\s+(ok|FAIL|ERROR|skipped)\b", re.I),
    re.compile(
        r"^\s*(.+?::\S+)\s+(PASSED|FAILED|SKIPPED|XFAIL|XPASS|ERROR)\b", re.I
    ),
    re.compile(r"^\s*FAILED\s+(.+?::\S+)(?:\s+-|$)", re.I),
    re.compile(r"^\s*---\s+(PASS|FAIL|SKIP):\s+(\S+)", re.I),
    re.compile(r"^\s*test\s+(.+?)\s+\.\.\.\s+(ok|FAILED|ignored)\b", re.I),
    re.compile(r"^\s*(✓|✔|✗|×)\s+(.+?)(?:\s+\(\d+(?:\.\d+)?\s*(?:ms|s)\))?\s*$", re.U),
)
_SUMMARY_LINE = re.compile(
    r"^(?:Ran \d+ tests?\b|\d+ (?:passed|failed|skipped)\b|"
    r"Tests?:\s|Test Files\s|test result:)",
    re.I,
)
_UNITTEST_TOTAL = re.compile(r"\bRan\s+(\d+)\s+tests?\b", re.I)
_COUNT = re.compile(r"\b(\d+)\s+(passed|failed|skipped|ignored)\b", re.I)
_SECURITY_LINT = {
    "eslint",
    "stylelint",
    "ruff",
    "flake8",
    "mypy",
    "pyright",
    "bandit",
    "semgrep",
    "trivy",
    "gosec",
    "golangci-lint",
}
_TEST_RUNNERS = {
    "pytest",
    "vitest",
    "jest",
    "mocha",
    "playwright",
    "cypress",
    "tox",
    "nosetests",
    "nosetests3",
}
_LAUNCHERS = {"uv", "poetry", "pipenv"}
_SEPARATORS = {"&&", "||", ";", "|"}


def _command_segments(command: str) -> list[list[str]]:
    segments: list[list[str]] = []
    for line in command.splitlines() or [command]:
        lexer = shlex.shlex(line, posix=True, punctuation_chars=";&|")
        lexer.whitespace_split = True
        lexer.commenters = ""
        try:
            tokens = list(lexer)
        except ValueError:
            continue
        current: list[str] = []
        for token in tokens:
            if token in _SEPARATORS:
                if current:
                    segments.append(current)
                    current = []
            else:
                current.append(token)
        if current:
            segments.append(current)
    return segments


def _strip_environment(tokens: list[str]) -> list[str]:
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "env":
            index += 1
            continue
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", token):
            index += 1
            continue
        break
    return tokens[index:]


def _is_test_command(command: str) -> bool:
    for original in _command_segments(command):
        tokens = _strip_environment(original)
        if not tokens:
            continue
        if tokens[0] == "cd":
            continue
        if tokens[0] in _LAUNCHERS and len(tokens) > 2 and tokens[1] == "run":
            tokens = tokens[2:]

        executable = tokens[0].rsplit("/", maxsplit=1)[-1].lower()
        if executable in _TEST_RUNNERS or executable == "unittest":
            return True
        if (
            executable in {"go", "cargo", "dotnet", "mvn", "gradle", "make"}
            and len(tokens) > 1
            and tokens[1].lower() == "test"
        ):
            return True
        if executable.startswith("python") and len(tokens) > 2:
            if tokens[1] == "-m" and tokens[2] in {"unittest", "pytest"}:
                return True
            if tokens[1].lower().startswith("test") and tokens[1].endswith(".py"):
                return True
        if executable in {"npm", "pnpm", "yarn", "bun"} and len(tokens) > 1:
            args = tokens[1:]
            if args[0] in {"test", "test:unit", "test:integration", "test:e2e"}:
                return True
            if len(args) > 1 and args[0] == "run" and args[1].startswith("test"):
                return True
            if len(args) > 1 and args[0] == "audit":
                continue
        if executable == "make" and len(tokens) > 1 and tokens[1].startswith("test"):
            return True
        if executable in {"npx", "bunx"}:
            package_index = 1
            while package_index < len(tokens) and tokens[package_index].startswith("-"):
                package_index += 1
                if package_index < len(tokens) and tokens[package_index - 1] in {"-p", "--package"}:
                    package_index += 1
            if package_index < len(tokens) and tokens[package_index].lower() in _TEST_RUNNERS:
                return True
    return False


def _is_security_lint_command(command: str) -> bool:
    for original in _command_segments(command):
        tokens = _strip_environment(original)
        if not tokens:
            continue
        if tokens[0] in _LAUNCHERS and len(tokens) > 2 and tokens[1] == "run":
            tokens = tokens[2:]
        executable = tokens[0].rsplit("/", maxsplit=1)[-1].lower()
        if executable in _SECURITY_LINT:
            return True
        if executable in {"npm", "pnpm", "yarn", "bun"} and len(tokens) > 1:
            args = tokens[1:]
            if args[0] == "audit":
                return True
            if len(args) > 1 and args[0] == "run" and args[1].startswith("lint"):
                return True
        if executable == "cargo" and len(tokens) > 1 and tokens[1] == "audit":
            return True
    return False


def _case_status(value: str) -> TestCaseStatus | None:
    state = value.lower()
    if state in {"ok", "passed", "pass", "xpass"}:
        return "passed"
    if state in {"fail", "failed", "error"}:
        return "failed"
    if state in {"skip", "skipped", "ignored", "xfail", "xfailed"}:
        return "skipped"
    return None


def _parse_cases(output: str) -> list[tuple[str, TestCaseStatus]]:
    cases: dict[str, TestCaseStatus] = {}
    for line in output.splitlines():
        for index, pattern in enumerate(_CASE_PATTERNS):
            match = pattern.match(line)
            if not match:
                continue
            if index == 0:
                name, module, state = match.groups()
                case_name = f"{name} ({module})"
            elif index == 1:
                case_name, state = match.groups()
            elif index == 2:
                case_name, state = match.group(1), "failed"
            elif index == 3:
                state, case_name = match.groups()
            elif index == 4:
                case_name, state = match.groups()
            else:
                marker, case_name = match.groups()
                state = "failed" if marker in {"✗", "×"} else "passed"
            status = _case_status(state)
            if status:
                cases[case_name] = status
            break
    return list(cases.items())


def _failure_details(output: str) -> dict[str, str]:
    lines = output.splitlines()
    details: dict[str, str] = {}
    for index, line in enumerate(lines):
        go_failure = re.match(r"^\s*---\s+FAIL:\s+(\S+)", line, re.I)
        if go_failure:
            detail_lines: list[str] = []
            for following in lines[index + 1 :]:
                if (
                    following.startswith("--- ")
                    or following.startswith("FAIL\t")
                    or _SUMMARY_LINE.match(following.strip())
                    or any(pattern.match(following) for pattern in _CASE_PATTERNS)
                ):
                    break
                if following.strip():
                    detail_lines.append(following.strip())
            if detail_lines:
                details[go_failure.group(1)] = "\n".join(detail_lines)
            continue

        pytest_failure = re.match(r"^\s*FAILED\s+(.+?::\S+)\s+-\s+(.+)$", line, re.I)
        if pytest_failure:
            details[pytest_failure.group(1)] = pytest_failure.group(2).strip()
            continue

        unittest_failure = re.match(r"^\s*FAIL:\s+(.+)$", line)
        if unittest_failure:
            name = unittest_failure.group(1)
            for following in lines[index + 1 :]:
                if re.match(r"^(?:=+|FAIL:|ERROR:)", following):
                    break
                if re.search(r"(?:AssertionError|Error|Exception):\s*.+", following):
                    details[name] = following.strip()
    return details


def _summary(output: str) -> str | None:
    return next(
        (
            line.strip()
            for line in reversed(output.splitlines())
            if _SUMMARY_LINE.match(line.strip())
        ),
        None,
    )


def _summary_counts(summary: str | None) -> dict[str, int]:
    counts: dict[str, int] = {}
    if not summary:
        return counts
    for count, label in _COUNT.findall(summary):
        key = "skipped" if label.lower() == "ignored" else label.lower()
        counts[key] = int(count)
    return counts


def _group(command: str, output: str, step_id: str) -> TestGroup:
    if _is_security_lint_command(command):
        return "security_lint"
    source = f"{step_id}\n{command}\n{output}"
    if re.search(r"\b(?:playwright|cypress|e2e|end[-_. ]?to[-_. ]?end)\b", source, re.I):
        return "e2e"
    if re.search(r"\bintegration\b", source, re.I):
        return "integration"
    return "unit"


def is_reportable_command(command: str) -> bool:
    """Whether a command is a test, security, or lint check worth collecting."""
    return _is_test_command(command) or _is_security_lint_command(command)


def is_test_command(command: str) -> bool:
    """Whether a command invokes a recognized test runner."""
    return _is_test_command(command)


def build_test_report(
    command: str,
    output: str,
    *,
    report_id: str,
    step_id: str,
    process_status: ProcessStatus,
    run_id: str | None = None,
) -> TestReport | None:
    """Create a legacy output-derived report; never treat it as framework evidence."""
    if not is_reportable_command(command):
        return None

    parsed_cases = _parse_cases(output)
    summary = _summary(output)
    summary_counts = _summary_counts(summary)
    observed = {
        "passed": sum(status == "passed" for _, status in parsed_cases),
        "failed": sum(status == "failed" for _, status in parsed_cases),
        "skipped": sum(status == "skipped" for _, status in parsed_cases),
    }
    total_match = _UNITTEST_TOTAL.search(output)
    total = (
        int(total_match.group(1))
        if total_match
        else sum(summary_counts.values())
        if summary_counts
        else len(parsed_cases)
        if parsed_cases
        else None
    )
    complete = total is None or total == len(parsed_cases)
    counts = {
        key: summary_counts.get(key, value if complete else None)
        for key, value in observed.items()
    }
    if total is not None and not summary_counts and not parsed_cases:
        counts = {"passed": None, "failed": None, "skipped": None}

    case_failed = any(status == "failed" for _, status in parsed_cases)
    process_failed = process_status == "failed"
    inconsistent = (
        bool(parsed_cases) and process_status != "unknown" and case_failed != process_failed
    )
    status: TestReportStatus
    if process_failed or case_failed:
        status = "failed"
    elif process_status == "passed" or parsed_cases:
        status = "passed"
    else:
        status = "unknown"

    details = _failure_details(output)
    suite = step_id or "Tests"
    cases: list[TestCaseReport] = [
        {"name": name, "status": case_status, "detail": details.get(name)}
        for name, case_status in parsed_cases
    ]
    return {
        "id": report_id,
        "schema_version": 1,
        "run_id": run_id,
        "step_id": step_id,
        "evidence_source": "output_derived",
        "report_state": "generated",
        "framework": None,
        "reporter": None,
        "group": _group(command, output, step_id),
        "suite": suite,
        "status": status,
        "process_status": process_status,
        "inconsistent": inconsistent,
        "total": total,
        "passed": counts["passed"],
        "failed": counts["failed"],
        "skipped": counts["skipped"],
        "summary": summary,
        "cases": cases,
    }
