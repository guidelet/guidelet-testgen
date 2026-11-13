from pathlib import Path

import pytest

from testgen.application.run_pipeline import RunPipeline
from testgen.checker import checker_from_profile
from testgen.checkers.generated_python import (
    GeneratedCheckerSafetyError,
    strip_unused_imports,
    validate_generated_checker_source,
)
from testgen.domain import Case, CaseGenerator, Judge, Result, SolutionGenerator

SAFE_CHECKER = """
def accepts(input_text, actual, expected):
    try:
        parts = actual.split()
        return len(parts) == 1 and parts[0] in ("YES", "OK")
    except Exception:
        return False
"""


class _Solutions(SolutionGenerator):
    def generate(self, statement, output):
        return []


class _Judge(Judge):
    def compile(self, solution):
        return Result(solution.id, "PASS")

    def execute(self, solution, case_id, input_text):
        return Result(solution.id, "PASS", case_id, "")


class _CheckerCases(CaseGenerator):
    cases_per_round = 1

    def __init__(self):
        self.calls = []

    def generate(self, statement, feedback, iteration, min_cases, max_cases):
        return {"cases": []}

    def generate_output_checker(
        self,
        statement,
        test_model,
        official_samples,
        rejection_feedback=None,
    ):
        self.calls.append(list(rejection_feedback or []))
        if len(self.calls) == 1:
            return {
                "checker_python": "import os\n",
                "requires_expected_output": False,
                "reasoning": "bad",
            }
        return {
            "checker_python": SAFE_CHECKER,
            "requires_expected_output": False,
            "reasoning": "valid alternatives",
        }


def test_generated_checker_executes_in_subprocess(tmp_path: Path):
    script = (tmp_path / "checker.py").resolve()
    script.write_text(SAFE_CHECKER, encoding="utf-8")
    checker = checker_from_profile(
        {
            "kind": "GENERATED_PYTHON_SCRIPT",
            "script": str(script),
            "timeout_seconds": 1.0,
        }
    )

    assert checker.accepts_case("OK\n", None, "unused\n")
    assert not checker.accepts_case("NO\n", "YES\n", "unused\n")


@pytest.mark.parametrize(
    "source",
    [
        "import os\ndef accepts(input_text, actual, expected): return True\n",
        "def accepts(input_text, actual, expected): return open('x').read()\n",
        "def accepts(input_text, actual, expected): return (1).__class__\n",
        "def accepts(input_text, actual, expected): return actual == expected\n",
        "def accepts(input_text, actual, expected): return __builtins__\n",
    ],
)
def test_generated_checker_rejects_unsafe_source(source: str):
    with pytest.raises(GeneratedCheckerSafetyError):
        validate_generated_checker_source(source)


def test_plain_underscore_names_are_allowed_but_private_attributes_are_not(tmp_path: Path):
    source = (
        "def accepts(input_text, actual, expected):\n"
        "    _rows = []\n"
        "    for _ in range(2):\n"
        "        _rows.append(actual.strip())\n"
        "    return _rows[0] == 'OK'\n"
    )
    validate_generated_checker_source(source)
    script = (tmp_path / "underscore.py").resolve()
    script.write_text(source, encoding="utf-8")
    checker = checker_from_profile({"kind": "GENERATED_PYTHON_SCRIPT", "script": str(script)})
    assert checker.accepts_case("OK\n", None, "unused\n")
    with pytest.raises(GeneratedCheckerSafetyError, match="private attribute"):
        validate_generated_checker_source("def accepts(input_text, actual, expected):\n    return actual._x\n")


def test_expected_dependent_checker_requires_explicit_contract(tmp_path: Path):
    source = (
        "def accepts(input_text, actual, expected):\n"
        "    return expected is not None and actual.split() == expected.split()\n"
    )
    with pytest.raises(GeneratedCheckerSafetyError, match="requires_expected_output=false"):
        validate_generated_checker_source(source)
    validate_generated_checker_source(source, allow_expected=True)

    script = (tmp_path / "expected_checker.py").resolve()
    script.write_text(source, encoding="utf-8")
    checker = checker_from_profile(
        {
            "kind": "GENERATED_PYTHON_SCRIPT",
            "script": str(script),
            "requires_expected_output": True,
        }
    )
    assert checker.accepts_case("YES\n", "YES\n", "unused\n")
    assert not checker.accepts_case("YES\n", None, "unused\n")


def test_unused_import_is_removed_but_used_import_remains_blocked():
    harmless = SAFE_CHECKER.replace("    try:\n", "    import sys\n    try:\n")
    normalized = strip_unused_imports(harmless)
    assert "import sys" not in normalized
    validate_generated_checker_source(normalized)

    used = "import os\ndef accepts(input_text, actual, expected):\n    return bool(os.environ)\n"
    with pytest.raises(GeneratedCheckerSafetyError):
        validate_generated_checker_source(strip_unused_imports(used))


def test_generated_checker_timeout_is_rejection(tmp_path: Path):
    script = (tmp_path / "loop.py").resolve()
    script.write_text(
        "def accepts(input_text, actual, expected):\n    while True:\n        pass\n",
        encoding="utf-8",
    )
    checker = checker_from_profile(
        {
            "kind": "GENERATED_PYTHON_SCRIPT",
            "script": str(script),
            "timeout_seconds": 0.1,
        }
    )
    assert not checker.accepts_case("YES", "YES", "")


def test_pipeline_retries_and_certifies_generated_checker(tmp_path: Path):
    cases = _CheckerCases()
    pipeline = RunPipeline(_Solutions(), cases, _Judge(), checker_from_profile({"kind": "TOKEN"}))
    model = {"checker": {"kind": "TOKEN", "multiple_valid_answers": True}}

    pipeline._ensure_output_checker(
        "Print any valid answer satisfying the conditions.",
        model,
        [("1\n", "YES\n")],
        tmp_path,
    )

    assert pipeline.checker.kind == "GENERATED_PYTHON_SCRIPT"
    assert pipeline.output_checker_certification["status"] == "accepted"
    assert pipeline.output_checker_certification["attempt"] == 2
    assert pipeline.output_checker_certification["requires_expected_output"] is False
    assert pipeline.checker.requires_expected_output is False
    assert cases.calls[1][0]["stage"] == "static_safety"
    assert (tmp_path / "generated" / "checker-certification.json").is_file()

    semantic_case = Case("semantic_001", "1\n", None, "semantic", 0)
    locked = pipeline._write_cases_and_lock(tmp_path, [semantic_case])
    assert locked["cases"][0]["expected_sha256"] is None
    assert (tmp_path / "tests" / "semantic_001.in").is_file()
    assert not (tmp_path / "tests" / "semantic_001.out").exists()


class _LenientThenStrictCases(_CheckerCases):
    """First checker ignores trailing tokens; the retry must be told exactly that."""

    LENIENT = (
        "def accepts(input_text, actual, expected):\n"
        "    parts = actual.split()\n"
        "    return bool(parts) and parts[0] == 'YES'\n"
    )

    def generate_output_checker(
        self,
        statement,
        test_model,
        official_samples,
        rejection_feedback=None,
    ):
        self.calls.append(list(rejection_feedback or []))
        source = self.LENIENT if len(self.calls) == 1 else SAFE_CHECKER
        return {"checker_python": source, "requires_expected_output": False, "reasoning": "r"}


def test_probe_failure_feedback_names_the_accepted_invalid_output(tmp_path: Path):
    cases = _LenientThenStrictCases()
    pipeline = RunPipeline(_Solutions(), cases, _Judge(), checker_from_profile({"kind": "TOKEN"}))
    pipeline._ensure_output_checker(
        "Print any valid answer satisfying the conditions.",
        {"checker": {"kind": "TOKEN", "multiple_valid_answers": True}},
        [("1\n", "YES\n")],
        tmp_path,
    )

    assert pipeline.output_checker_certification["attempt"] == 2
    feedback = cases.calls[1][0]
    assert feedback["stage"] == "sample_probes"
    assert "accepted invalid output" in feedback["reason"]
    assert "__extra_invalid_token__" in feedback["reason"]
    assert "official output" not in feedback["reason"]


class _StrictWhitespaceThenTolerantCases(_CheckerCases):
    """First checker demands the exact text; the retry must hear about whitespace."""

    STRICT = "def accepts(input_text, actual, expected):\n    return actual == 'YES\\n'\n"

    def generate_output_checker(
        self,
        statement,
        test_model,
        official_samples,
        rejection_feedback=None,
    ):
        self.calls.append(list(rejection_feedback or []))
        source = self.STRICT if len(self.calls) == 1 else SAFE_CHECKER
        return {"checker_python": source, "requires_expected_output": False, "reasoning": "r"}


def test_probe_rejects_checker_that_fails_on_trailing_blank_line(tmp_path: Path):
    cases = _StrictWhitespaceThenTolerantCases()
    pipeline = RunPipeline(_Solutions(), cases, _Judge(), checker_from_profile({"kind": "TOKEN"}))
    pipeline._ensure_output_checker(
        "Print any valid answer satisfying the conditions.",
        {"checker": {"kind": "TOKEN", "multiple_valid_answers": True}},
        [("1\n", "YES\n")],
        tmp_path,
    )
    assert pipeline.output_checker_certification["attempt"] == 2
    assert "trailing blank line" in cases.calls[1][0]["reason"]
    probe = pipeline.output_checker_certification["probes"][0]
    assert probe["trailing_whitespace_accepted"] is True


def test_single_answer_test_model_keeps_certified_generated_checker(tmp_path: Path):
    """Statement regex forces a generated checker; the test model then says TOKEN."""
    cases = _CheckerCases()
    pipeline = RunPipeline(
        _Solutions(),
        cases,
        _Judge(),
        checker_from_profile({"kind": "TOKEN"}),
        auto_checker=True,
    )
    model = {"checker": {"kind": "TOKEN", "multiple_valid_answers": False}, "sandbox": {}}
    pipeline._ensure_output_checker(
        "If there are multiple answers, print any of them.",
        model,
        [("1\n", "YES\n")],
        tmp_path,
    )
    assert pipeline.checker.kind == "GENERATED_PYTHON_SCRIPT"

    pipeline._apply_test_model_specs(model)

    assert pipeline.checker.kind == "GENERATED_PYTHON_SCRIPT"
    assert pipeline.execution.checker is pipeline.checker


class _OverDeclaringCases(_CheckerCases):
    """Says it needs expected but never reads it (seen on p02902)."""

    def generate_output_checker(
        self,
        statement,
        test_model,
        official_samples,
        rejection_feedback=None,
    ):
        self.calls.append(list(rejection_feedback or []))
        return {"checker_python": SAFE_CHECKER, "requires_expected_output": True, "reasoning": "r"}


def test_unused_expected_declaration_is_downgraded_not_rejected(tmp_path: Path):
    cases = _OverDeclaringCases()
    pipeline = RunPipeline(_Solutions(), cases, _Judge(), checker_from_profile({"kind": "TOKEN"}))
    pipeline._ensure_output_checker(
        "Print any valid answer satisfying the conditions.",
        {"checker": {"kind": "TOKEN", "multiple_valid_answers": True}},
        [("1\n", "YES\n")],
        tmp_path,
    )
    certification = pipeline.output_checker_certification
    assert certification["attempt"] == 1
    assert certification["requires_expected_output"] is False
    assert pipeline.checker.requires_expected_output is False
