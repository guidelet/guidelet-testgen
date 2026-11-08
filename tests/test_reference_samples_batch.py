from types import SimpleNamespace

from testgen.certification.references import ReferenceCertification
from testgen.domain import Result


class _Execution:
    batch_size = 16

    def __init__(self):
        self.calls = []

    def _execute_many(self, solution, jobs, purpose):
        self.calls.append((purpose, [case_id for case_id, _ in jobs]))
        return [Result(solution.id, "PASS", case_id, input_text.upper(), "")
                for case_id, input_text in jobs]


class _Checker:
    requires_expected_output = True

    def accepts_case(self, actual, expected, input_text):
        return actual.strip() == expected.strip()


def test_official_samples_run_in_one_request_and_keep_order():
    execution = _Execution()
    certification = ReferenceCertification(execution, _Checker())
    rows = certification._sample_results(
        SimpleNamespace(id="ac"), [("a\n", "A"), ("b\n", "X"), ("c\n", "C")], "p")
    assert execution.calls == [("reference.sample", ["p-sample-1", "p-sample-2", "p-sample-3"])]
    assert [(r["sample"], r["actual"], r["accepted"]) for r in rows] == [
        (1, "A\n", True), (2, "B\n", False), (3, "C\n", True)]
