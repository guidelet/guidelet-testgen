"""Per-case progress is persisted on the operation for polling clients."""

import time

from testgen.api.judge_operations import JudgeOperationManager


class ProgressJudge:
    def judge(self, request, should_cancel=None, progress=None):
        progress({"phase": "compile", "verdict": "PASS", "elapsed_ms": 5, "memory_kb": None})
        progress({"phase": "case", "case_id": "t1", "verdict": "AC", "elapsed_ms": 7, "memory_kb": 900, "stdout": "x"})
        return {"mode": "ONLINE_JUDGE", "results": [{"id": "t1", "verdict": "AC"}]}


def test_progress_events_are_exposed_without_output(tmp_path):
    manager = JudgeOperationManager(tmp_path / "ops.db", ProgressJudge())
    try:
        operation = manager.submit({"language": "python3"}, "k1")
        deadline = time.monotonic() + 5
        record = manager.get(operation["operation_id"])
        while record["status"] != "completed" and time.monotonic() < deadline:
            time.sleep(0.02)
            record = manager.get(operation["operation_id"])
        assert record["status"] == "completed"
        assert [event["phase"] for event in record["progress"]] == ["compile", "case"]
        assert record["progress"][1] == {
            "phase": "case",
            "case_id": "t1",
            "verdict": "AC",
            "elapsed_ms": 7,
            "memory_kb": 900,
        }
    finally:
        manager.shutdown()


class BarrierJudge:
    """Completes only if two operations are inside judge() at the same time."""

    def __init__(self):
        import threading

        self.barrier = threading.Barrier(2, timeout=5)

    def judge(self, request, should_cancel=None, progress=None):
        self.barrier.wait()
        return {"mode": "ONLINE_JUDGE", "results": []}


def test_operations_run_concurrently_with_several_workers(tmp_path):
    manager = JudgeOperationManager(tmp_path / "ops.db", BarrierJudge(), workers=2)
    try:
        ids = [manager.submit({"n": n}, f"k{n}")["operation_id"] for n in range(2)]
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and any(manager.get(i)["status"] != "completed" for i in ids):
            time.sleep(0.02)
        assert [manager.get(i)["status"] for i in ids] == ["completed", "completed"]
    finally:
        manager.shutdown()


def test_judge_request_accepts_multi_megabyte_stress_tests():
    from testgen.controller.http.online_judge import JudgeRequest

    big = "200000 200000\n" + "1 1 2\n" * 200_000  # ~1.2 MB, as generated for the K-edges problem
    request = JudgeRequest(
        mode="ONLINE_JUDGE",
        language="python3",
        source="print(0)",
        tests=[{"id": "t1", "input_text": big, "expected_output": "0\n"}],
    )
    assert len(request.tests[0].input_text) > 1_000_000
