from concurrent.futures import Future

from testgen.application.refinement import RefinementRunner


class _Execution:
    def __init__(self):
        self.logs = []

    def _log(self, message):
        self.logs.append(message)


def _runner(prefetch):
    execution = _Execution()
    runner = RefinementRunner(None, execution, None, None, None, store=object(),
                              baseline_prefetch=prefetch)
    return runner, execution


def _done(value):
    future = Future()
    future.set_result(value)
    return future


def test_matching_bounds_use_prefetched_plan_once():
    plan = {"cases": [{"input": "1\n"}]}
    runner, _ = _runner(((10, 17), _done(plan)))
    assert runner._take_baseline_prefetch(10, 17) is plan
    assert runner._take_baseline_prefetch(10, 17) is None


def test_mismatched_bounds_discard_prefetch():
    runner, execution = _runner(((10, 17), _done({"cases": []})))
    assert runner._take_baseline_prefetch(10, 18) is None
    assert "Bỏ baseline sinh trước" in execution.logs[0]


def test_prefetch_error_surfaces_like_direct_call():
    future = Future()
    future.set_exception(ValueError("boom"))
    runner, _ = _runner(((10, 17), future))
    try:
        runner._take_baseline_prefetch(10, 17)
    except ValueError as error:
        assert str(error) == "boom"
    else:
        raise AssertionError("expected the prefetch error")


def test_prompt_input_facts_drop_oversized_lines():
    from testgen.generation.cases import CaseGenerationService as CaseGenerator
    big = "1\n" + " ".join(["7"] * 50000) + "\n"
    facts = CaseGenerator._prompt_input_facts(big)
    assert facts["first_nonempty_line"] == "1"
    assert "last_nonempty_line" not in facts
    assert facts["token_count"] == 50001


def test_task_output_budget_caps_runaway_prone_tasks():
    from testgen.infrastructure.llm.ollama import task_output_budget
    from testgen.llm_contract import TaskType
    assert task_output_budget(TaskType.GENERATE_MUTANTS, 32768) == 16384
    assert task_output_budget(TaskType.REPAIR_COVERAGE_EVIDENCE, 32768) == 6144
    assert task_output_budget(TaskType.GENERATE_MUTANTS, 4096) == 4096
    assert task_output_budget(TaskType.GENERATE_STATEMENT, 32768) == 32768
