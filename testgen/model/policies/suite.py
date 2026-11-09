"""Pure readiness policy for converting pipeline evidence into a product suite."""

from __future__ import annotations


class SuiteNotReadyError(ValueError):
    pass


def validate_suite_report(report: dict, *, minimum_cases: int) -> tuple[str, int, str]:
    if not isinstance(report, dict):
        raise SuiteNotReadyError("pipeline report must be an object")
    cases = report.get("cases")
    if not isinstance(cases, list) or not cases:
        raise SuiteNotReadyError("pipeline report contains no testcase")
    test_model = report.get("test_model")
    input_grammar = (
        test_model.get("input_grammar")
        if isinstance(test_model, dict) else None
    )
    empty_input_problem = (
        input_grammar == "EMPTY"
        and all(
            isinstance(case, dict)
            and isinstance(case.get("input"), str)
            and not case["input"].strip()
            for case in cases
        )
    )
    effective_minimum = 1 if empty_input_problem else minimum_cases
    if len(cases) < effective_minimum:
        raise SuiteNotReadyError(
            f"suite has {len(cases)} testcase(s); requires at least {effective_minimum}"
        )
    lock = report.get("test_suite_lock")
    if not isinstance(lock, dict) or not isinstance(lock.get("sha256"), str):
        raise SuiteNotReadyError("suite lock hash is missing")
    locked_cases = lock.get("cases")
    if not isinstance(locked_cases, list) or len(locked_cases) != len(cases):
        raise SuiteNotReadyError("suite lock does not match testcase count")
    checker = report.get("output_checker")
    if isinstance(checker, dict) and checker.get("status") not in {None, "accepted"}:
        raise SuiteNotReadyError("generated output checker is not certified")
    quality = report.get("quality_status")
    if quality not in {"qualified", "below_target", "degraded"}:
        raise SuiteNotReadyError("pipeline quality label is missing or invalid")
    return quality, len(cases), lock["sha256"]
