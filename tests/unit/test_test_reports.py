from __future__ import annotations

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
