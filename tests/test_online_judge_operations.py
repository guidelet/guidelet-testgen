"""Recovery and idempotency for asynchronous online-judge evaluations."""

import sqlite3
import sys
import time
from threading import Event

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testgen.api.judge_operations import JudgeOperationManager
from testgen.controller.http.online_judge import create_online_judge_router

pytestmark = pytest.mark.skipif(
    sys.platform == "win32",
    reason=(
        "hangs on Windows sandbox: TestClient.__enter__ blocks while AnyIO creates "
        "the asyncio socketpair in socket.accept"
    ),
)


class ControlledJudge:
    def __init__(self):
        self.started = Event()
        self.release = Event()
        self.calls = 0

    def languages(self):
        return [{"id": "python3", "name": "Python 3"}]

    def judge(self, request, should_cancel=None, progress=None):
        self.calls += 1
        self.started.set()
        assert self.release.wait(5)
        return {"mode": "ONLINE_JUDGE", "results": [{"id": "t1", "verdict": "AC"}]}


def payload(source="print(1)"):
    return {
        "mode": "ONLINE_JUDGE",
        "language": "python3",
        "source": source,
        "tests": [{"id": "t1", "input_text": "", "expected_output": "1\n"}],
    }


def wait_for(api, operation_id, target):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        record = api.get(f"/v1/judge/operations/{operation_id}").json()
        if record["status"] == target:
            return record
        time.sleep(0.02)
    raise AssertionError(f"operation did not reach {target}: {record}")


def test_recover_result_after_disconnect_and_restart(tmp_path):
    judge = ControlledJudge()
    database = tmp_path / "operations.db"
    manager = JudgeOperationManager(database, judge)
    app = FastAPI()
    app.include_router(create_online_judge_router(judge, lambda: None, manager))
    with TestClient(app) as api:
        first = api.post(
            "/v1/judge/operations", json=payload(), headers={"Idempotency-Key": "run1:submission1:official"}
        )
        assert first.status_code == 202
        operation_id = first.json()["operation_id"]
        assert first.headers["Location"].endswith(operation_id)
        assert judge.started.wait(2)
        duplicate = api.post(
            "/v1/judge/operations", json=payload(), headers={"Idempotency-Key": "run1:submission1:official"}
        )
        assert duplicate.json()["operation_id"] == operation_id
        assert (
            api.post(
                "/v1/judge/operations",
                json=payload("print(2)"),
                headers={"Idempotency-Key": "run1:submission1:official"},
            ).status_code
            == 409
        )
        judge.release.set()
        finished = wait_for(api, operation_id, "completed")
        assert finished["result"]["results"][0]["verdict"] == "AC"
        assert "source" not in finished
    manager.shutdown()
    replacement = JudgeOperationManager(database, judge)
    assert replacement.get(operation_id)["status"] == "completed"
    assert judge.calls == 1
    replacement.shutdown()


def test_cancel_queued_operation_does_not_execute(tmp_path):
    judge = ControlledJudge()
    manager = JudgeOperationManager(tmp_path / "operations.db", judge)
    app = FastAPI()
    app.include_router(create_online_judge_router(judge, lambda: None, manager))
    with TestClient(app) as api:
        first_id = api.post("/v1/judge/operations", json=payload()).json()["operation_id"]
        assert judge.started.wait(2)
        second_id = api.post("/v1/judge/operations", json=payload("print(2)")).json()["operation_id"]
        canceled = api.delete(f"/v1/judge/operations/{second_id}").json()
        assert canceled["status"] == "canceled"
        judge.release.set()
        wait_for(api, first_id, "completed")
        assert judge.calls == 1
    manager.shutdown()


def test_running_operation_is_recovered_under_same_id_after_restart(tmp_path):
    judge = ControlledJudge()
    judge.release.set()
    database = tmp_path / "operations.db"
    manager = JudgeOperationManager(database, judge)
    record = manager.submit(payload(), "recover-after-crash")
    deadline = time.monotonic() + 5
    while manager.get(record["operation_id"])["status"] != "completed":
        assert time.monotonic() < deadline
        time.sleep(0.02)
    manager.shutdown()
    # Simulate a process that died after marking work running, before saving
    # its result. The operation ID and request must survive the new manager.
    with sqlite3.connect(database) as db:
        db.execute(
            "UPDATE judge_operations SET status='running', result_json=NULL, finished_at=NULL WHERE id=?",
            (record["operation_id"],),
        )
    replacement = JudgeOperationManager(database, judge)
    deadline = time.monotonic() + 5
    while replacement.get(record["operation_id"])["status"] != "completed":
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert replacement.get(record["operation_id"])["operation_id"] == record["operation_id"]
    assert replacement.submit(payload(), "recover-after-crash")["operation_id"] == record["operation_id"]
    replacement.shutdown()
