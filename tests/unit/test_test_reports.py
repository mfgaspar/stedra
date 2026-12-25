from __future__ import annotations

import os
import subprocess
import sys

from stedra.runner.test_report_adapters import (
    create_test_report_session,
    normalize_framework_report,
)
from stedra.runner.test_report_wrapper import _native_report_args
from stedra.runner.test_reports import build_test_report


def test_build_test_report_parses_supported_case_output() -> None:
    output = "\n".join(
        [
            "test_charge (tests.test_invoice.InvoiceTests.test_charge) ... ok",
            "tests/test_invoice.py::test_refund PASSED [ 50%]",
            "--- FAIL: TestProration (0.00s)",
            "    proration_test.go:19: expected 12.34, got 12.33",
            "test billing::test_invoice ... ok",
            "✓ invoice applies a credit (12 ms)",
            "Ran 5 tests in 0.004s",
        ]
    )

    report = build_test_report(
        "python3 -m unittest discover -v",
        output,
        report_id="check-1",
        step_id="verify",
        process_status="failed",
    )

    assert report is not None
    assert report["schema_version"] == 1
    assert report["step_id"] == "verify"
    assert report["group"] == "unit"
    assert report["status"] == "failed"
    assert report["process_status"] == "failed"
    assert report["total"] == 5
    assert [case["name"] for case in report["cases"]] == [
        "test_charge (tests.test_invoice.InvoiceTests.test_charge)",
        "tests/test_invoice.py::test_refund",
        "TestProration",
        "billing::test_invoice",
        "invoice applies a credit",
    ]
    assert [case["status"] for case in report["cases"]] == [
        "passed",
        "passed",
        "failed",
        "passed",
        "passed",
    ]
    assert report["cases"][2]["detail"] == "proration_test.go:19: expected 12.34, got 12.33"
    assert "command" not in report
    assert "output" not in report


def test_build_test_report_summary_only() -> None:
    report = build_test_report(
        "python3 -m unittest discover -v",
        "Ran 9 tests in 0.004s\n",
        report_id="check-1",
        step_id="verify",
        process_status="passed",
    )

    assert report is not None
    assert report["status"] == "passed"
    assert report["process_status"] == "passed"
    assert report["total"] == 9
    assert report["passed"] is None
    assert report["cases"] == []
    assert report["summary"] == "Ran 9 tests in 0.004s"


def test_build_test_report_rejects_unrelated_keyword_command() -> None:
    assert (
        build_test_report(
            "npx --yes skills find python unittest",
            "",
            report_id="check-1",
            step_id="verify",
            process_status="passed",
        )
        is None
    )


def test_build_test_report_deduplicates_pytest_failure_summary() -> None:
    report = build_test_report(
        "pytest -v",
        "\n".join(
            [
                "tests/test_invoice.py::test_charge FAILED",
                "FAILED tests/test_invoice.py::test_charge - AssertionError: expected 12",
            ]
        ),
        report_id="check-1",
        step_id="verify",
        process_status="failed",
    )

    assert report is not None
    assert report["total"] == 1
    assert report["cases"] == [
        {
            "name": "tests/test_invoice.py::test_charge",
            "status": "failed",
            "detail": "AssertionError: expected 12",
        }
    ]


def test_build_test_report_flags_process_case_conflicts() -> None:
    case_failed_process_passed = build_test_report(
        "pytest -v",
        "tests/test_invoice.py::test_charge FAILED\n1 passed, 1 failed",
        report_id="check-1",
        step_id="verify",
        process_status="passed",
    )
    process_failed_cases_passed = build_test_report(
        "pytest -v",
        "tests/test_invoice.py::test_charge PASSED",
        report_id="check-2",
        step_id="verify",
        process_status="failed",
    )

    assert case_failed_process_passed is not None
    assert case_failed_process_passed["inconsistent"] is True
    assert case_failed_process_passed["status"] == "failed"
    assert process_failed_cases_passed is not None
    assert process_failed_cases_passed["inconsistent"] is True
    assert process_failed_cases_passed["status"] == "failed"


def test_build_test_report_does_not_invent_cases_for_truncated_output() -> None:
    report = build_test_report(
        "pytest tests/unit -v",
        "tests/test_invoice.py::test_charge PASSED\nRan 9 tests in 0.004s\n[truncated]",
        report_id="check-1",
        step_id="verify",
        process_status="passed",
    )

    assert report is not None
    assert report["cases"] == [
        {
            "name": "tests/test_invoice.py::test_charge",
            "status": "passed",
            "detail": None,
        }
    ]
    assert report["total"] == 9
    assert report["passed"] is None


def test_normalize_framework_junit_xml_report_uses_reported_cases() -> None:
    report = normalize_framework_report(
        b"""<testsuite name="invoice" tests="2" failures="1" skipped="0">
          <testcase classname="tests.test_invoice.InvoiceTests" name="test_charge" />
          <testcase classname="tests.test_invoice.InvoiceTests" name="test_refund">
            <failure message="wrong amount">AssertionError: expected 12</failure>
          </testcase>
        </testsuite>""",
        format="junit_xml",
        report_id="report-1",
        run_id="run-1",
        step_id="verify",
        framework="pytest",
        reporter="junit-xml",
        process_status="failed",
    )

    assert report["schema_version"] == 2
    assert report["run_id"] == "run-1"
    assert report["step_id"] == "verify"
    assert report["evidence_source"] == "framework"
    assert report["report_state"] == "generated"
    assert report["framework"] == "pytest"
    assert report["reporter"] == "junit-xml"
    assert report["total"] == 2
    assert report["cases"] == [
        {"name": "tests.test_invoice.InvoiceTests.test_charge", "status": "passed", "detail": None},
        {
            "name": "tests.test_invoice.InvoiceTests.test_refund",
            "status": "failed",
            "detail": "wrong amount\nAssertionError: expected 12",
        },
    ]


def test_normalize_framework_go_json_report_uses_test_events() -> None:
    report = normalize_framework_report(
        b"\n".join(
            [
                b'{"Action":"run","Test":"TestCharge"}',
                b'{"Action":"pass","Test":"TestCharge"}',
                b'{"Action":"run","Test":"TestRefund"}',
                b'{"Action":"output","Test":"TestRefund","Output":"expected 12, got 11\\n"}',
                b'{"Action":"fail","Test":"TestRefund"}',
            ]
        ),
        format="go_json",
        report_id="report-2",
        run_id="run-1",
        step_id="verify",
        framework="go",
        reporter="go-test-json",
        process_status="failed",
    )

    assert [case["name"] for case in report["cases"]] == ["TestCharge", "TestRefund"]
    assert [case["status"] for case in report["cases"]] == ["passed", "failed"]
    assert report["cases"][1]["detail"] == "expected 12, got 11"
    assert report["total"] == 2


def test_normalize_framework_jest_json_report_uses_assertion_results() -> None:
    report = normalize_framework_report(
        b"""{
          "numTotalTests": 2,
          "numPassedTests": 1,
          "numFailedTests": 1,
          "testResults": [{
            "name": "tests/invoice.test.js",
            "assertionResults": [
              {"fullName": "charges invoice", "status": "passed"},
              {"fullName": "refunds invoice", "status": "failed",
               "failureMessages": ["expected 12, got 11"]}
            ]
          }]
        }""",
        format="jest_json",
        report_id="report-3",
        run_id="run-1",
        step_id="verify",
        framework="jest",
        reporter="json",
        process_status="failed",
    )

    assert report["total"] == 2
    assert report["cases"] == [
        {"name": "tests/invoice.test.js :: charges invoice", "status": "passed", "detail": None},
        {
            "name": "tests/invoice.test.js :: refunds invoice",
            "status": "failed",
            "detail": "expected 12, got 11",
        },
    ]


def test_normalize_framework_report_rejects_malformed_report_data() -> None:
    report = normalize_framework_report(
        b'{"not":"a test report"}',
        format="jest_json",
        report_id="report-4",
        run_id="run-1",
        step_id="verify",
        framework="jest",
        reporter="json",
        process_status="passed",
    )

    assert report["evidence_source"] == "unavailable"
    assert report["report_state"] == "invalid"
    assert report["status"] == "unknown"
    assert report["cases"] == []


def test_unittest_execution_generates_case_report_without_verbose_output(tmp_path) -> None:
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_evidence.py").write_text(
        "import unittest\n"
        "class Evidence(unittest.TestCase):\n"
        "    def test_named_case(self):\n"
        "        self.assertEqual(1, 1)\n",
        encoding="utf-8",
    )
    report_dir = tmp_path / "reports"
    session = create_test_report_session(
        "python -m unittest discover -s tests",
        report_dir=report_dir,
        env=os.environ,
    )

    assert session is not None
    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        cwd=tmp_path,
        env={**os.environ, **session.env},
        capture_output=True,
        check=False,
        text=True,
    )
    reports = session.collect("run-1", "verify", "passed" if result.returncode == 0 else "failed")

    assert result.returncode == 0
    assert len(reports) == 1
    assert reports[0]["evidence_source"] == "framework", result.stderr
    assert reports[0]["framework"] == "unittest"
    assert reports[0]["cases"] == [
        {"name": "test_evidence.Evidence.test_named_case", "status": "passed", "detail": None}
    ]
    assert "test_named_case" not in result.stdout


def test_pytest_execution_generates_cases_from_framework_hook(tmp_path) -> None:
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_evidence.py").write_text(
        "def test_named_case():\n"
        "    assert 1 == 1\n",
        encoding="utf-8",
    )
    report_dir = tmp_path / "reports"
    session = create_test_report_session(
        "python -m pytest -q tests",
        report_dir=report_dir,
        env=os.environ,
    )

    assert session is not None
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests"],
        cwd=tmp_path,
        env={**os.environ, **session.env},
        capture_output=True,
        check=False,
        text=True,
    )
    reports = session.collect("run-1", "verify", "passed" if result.returncode == 0 else "failed")

    assert result.returncode == 0
    assert len(reports) == 1
    assert reports[0]["framework"] == "pytest"
    assert reports[0]["cases"] == [
        {"name": "tests/test_evidence.py::test_named_case", "status": "passed", "detail": None}
    ]
    assert "test_named_case" not in result.stdout


def test_go_wrapper_generates_report_from_json_test_events(tmp_path) -> None:
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    args_file = tmp_path / "go-args.txt"
    fake_go = fake_bin / "go"
    fake_go.write_text(
        "#!/bin/sh\n"
        'printf "%s\\n" "$*" > "$STEDRA_FAKE_GO_ARGS"\n'
        "printf '%s\\n' "
        "'{\"Action\":\"run\",\"Test\":\"TestCharge\"}' "
        "'{\"Action\":\"pass\",\"Test\":\"TestCharge\"}'\n",
        encoding="utf-8",
    )
    fake_go.chmod(0o755)
    report_dir = tmp_path / "reports"
    base_env = {
        **os.environ,
        "PATH": f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}",
        "STEDRA_FAKE_GO_ARGS": str(args_file),
    }
    session = create_test_report_session(
        "go test ./...",
        report_dir=report_dir,
        env=base_env,
    )

    assert session is not None
    result = subprocess.run(
        ["go", "test", "./..."],
        cwd=tmp_path,
        env={**base_env, **session.env},
        capture_output=True,
        check=False,
        text=True,
    )
    reports = session.collect("run-1", "verify", "passed")

    assert result.returncode == 0
    assert "-json" in args_file.read_text(encoding="utf-8")
    assert reports[0]["framework"] == "go"
    assert reports[0]["cases"] == [
        {"name": "TestCharge", "status": "passed", "detail": None}
    ]


def test_jest_wrapper_collects_native_json_report(tmp_path) -> None:
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    fake_jest = fake_bin / "jest"
    fake_jest.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        "output = next(arg.split('=', 1)[1] for arg in sys.argv "
        "if arg.startswith('--outputFile='))\n"
        "with open(output, 'w', encoding='utf-8') as report:\n"
        "    json.dump({'testResults': [{'name': 'invoice.test.js', "
        "'assertionResults': [{'fullName': 'charges invoice', 'status': 'passed'}]}]}, report)\n",
        encoding="utf-8",
    )
    fake_jest.chmod(0o755)
    base_env = {
        **os.environ,
        "PATH": f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}",
    }
    report_dir = tmp_path / "reports"
    session = create_test_report_session(
        "jest --runInBand",
        report_dir=report_dir,
        env=base_env,
    )

    assert session is not None
    result = subprocess.run(
        ["jest", "--runInBand"],
        cwd=tmp_path,
        env={**base_env, **session.env},
        capture_output=True,
        check=False,
        text=True,
    )
    reports = session.collect("run-1", "verify", "passed")

    assert result.returncode == 0
    assert reports[0]["framework"] == "jest"
    assert reports[0]["cases"] == [
        {"name": "invoice.test.js :: charges invoice", "status": "passed", "detail": None}
    ]


def test_npm_test_wrapper_preserves_runner_arguments(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("STEDRA_TEST_REPORT_DIR", str(tmp_path / "reports"))
    (tmp_path / "package.json").write_text(
        '{"scripts":{"test":"jest"}}',
        encoding="utf-8",
    )

    args, framework, stdout_report = _native_report_args(
        "npm",
        ["test", "--", "--runInBand", "--outputFile=custom-results.json"],
    )

    assert framework == "jest"
    assert not stdout_report
    assert args.count("--") == 1
    assert args[2:4] == ["--runInBand", "--outputFile=custom-results.json"]
    assert args[-1] == "--json"


def test_jest_wrapper_copies_a_preconfigured_report_into_the_session(tmp_path) -> None:
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    output_path = tmp_path / "custom-results.json"
    fake_jest = fake_bin / "jest"
    fake_jest.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        "output = next(arg.split('=', 1)[1] for arg in sys.argv "
        "if arg.startswith('--outputFile='))\n"
        "with open(output, 'w', encoding='utf-8') as report:\n"
        "    json.dump({'testResults': [{'name': 'invoice.test.js', "
        "'assertionResults': [{'fullName': 'charges invoice', 'status': 'passed'}]}]}, report)\n",
        encoding="utf-8",
    )
    fake_jest.chmod(0o755)
    base_env = {
        **os.environ,
        "PATH": f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}",
    }
    report_dir = tmp_path / "reports"
    session = create_test_report_session(
        f"jest --outputFile={output_path}",
        report_dir=report_dir,
        env=base_env,
    )

    assert session is not None
    result = subprocess.run(
        ["jest", f"--outputFile={output_path}"],
        cwd=tmp_path,
        env={**base_env, **session.env},
        capture_output=True,
        check=False,
        text=True,
    )
    reports = session.collect("run-1", "verify", "passed")

    assert result.returncode == 0
    assert output_path.is_file()
    assert reports[0]["evidence_source"] == "framework"
    assert reports[0]["cases"] == [
        {"name": "invoice.test.js :: charges invoice", "status": "passed", "detail": None}
    ]


def test_create_test_report_session_ignores_unrelated_commands(tmp_path) -> None:
    assert (
        create_test_report_session(
            "npx --yes skills find python unittest",
            report_dir=tmp_path / "reports",
            env=os.environ,
        )
        is None
    )


def test_report_session_preserves_step_group_for_generated_and_unavailable_reports(
    tmp_path,
) -> None:
    integration_dir = tmp_path / "integration"
    integration_session = create_test_report_session(
        "pytest -q",
        report_dir=integration_dir,
        env=os.environ,
    )
    assert integration_session is not None
    (integration_dir / "pytest-report.xml").write_text(
        '<testsuite name="integration"><testcase name="test_charge" /></testsuite>',
        encoding="utf-8",
    )
    integration_reports = integration_session.collect(
        "run-1",
        "integration-check",
        "passed",
    )

    e2e_session = create_test_report_session(
        "playwright test",
        report_dir=tmp_path / "e2e",
        env=os.environ,
    )
    assert e2e_session is not None
    e2e_reports = e2e_session.collect("run-1", "browser-check", "passed")

    assert integration_reports[0]["group"] == "integration"
    assert integration_reports[0]["evidence_source"] == "framework"
    assert e2e_reports[0]["group"] == "e2e"
    assert e2e_reports[0]["evidence_source"] == "unavailable"
    assert e2e_reports[0]["report_state"] == "unsupported"


def test_invalid_framework_artifact_is_not_duplicated_as_unsupported(tmp_path) -> None:
    report_dir = tmp_path / "reports"
    session = create_test_report_session(
        "pytest -q",
        report_dir=report_dir,
        env=os.environ,
    )
    assert session is not None
    (report_dir / "pytest-invalid.xml").write_text("<testsuite", encoding="utf-8")

    reports = session.collect("run-1", "integration-check", "failed")

    assert len(reports) == 1
    assert reports[0]["evidence_source"] == "unavailable"
    assert reports[0]["report_state"] == "invalid"
    assert reports[0]["group"] == "integration"
