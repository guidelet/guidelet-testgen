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
