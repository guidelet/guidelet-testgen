"""Judge v1.1 regression coverage without network or Docker."""

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

import pytest
from anyio import Semaphore
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testgen.api.judge_operations import JudgeOperationManager
from testgen.controller.http.online_judge import create_online_judge_router
from testgen.infrastructure.online_judge import DockerOnlineJudge
from testgen.model.online_judge import OnlineJudgePort
from testgen.settings import ConfigError, load_sandbox_settings

EVALUATE = "/v1/judge/evaluate"
OPERATIONS = "/v1/judge/operations"


def submission(*tests):
    return {
        "mode": "ONLINE_JUDGE",
        "language": "cpp20",
        "source": "int main() {}",
        "timeLimitMs": 1500,
        "memoryLimitMb": 64,
        "checkerType": "EXACT",
        "tests": [
            {"id": f"t{index}", "input_text": "", "expected_output": expected}
            for index, expected in enumerate(tests or ("",), 1)
        ],
    }


def docker_stub(*runs):
    """Write raw bytes to the same pipes used by the Docker CLI."""
    invocations = iter(runs)
    calls = []
    oom_killed = False

    def run(args, **kwargs):
        nonlocal oom_killed
        if args[1] == "run":
            calls.append(args)
            code, stdout, stderr, oom_killed = next(invocations)
            kwargs["stdout"].write(stdout)
            kwargs["stderr"].write(stderr)
            return subprocess.CompletedProcess(args, code)
        return subprocess.CompletedProcess(args, 0, str(oom_killed).lower(), "")

    return run, calls


def test_full_output_is_compared_and_compile_uses_separate_memory(tmp_path):
    service = DockerOnlineJudge(tmp_path)
    expected = "x" * (100 * 1024)
    run, calls = docker_stub((0, b"", b"", False), (0, expected.encode(), b"", False))
    with patch("testgen.infrastructure.judges.docker_judge.subprocess.run", side_effect=run):
        result = service.judge(submission(expected))
    assert result["contractVersion"] == "1.1"
    assert result["verdict"] == result["results"][0]["verdict"] == "AC"
    assert len(result["results"][0]["stdout"]) == 65536
    for flag in ("--memory", "--memory-swap"):
        assert [call[call.index(flag) + 1] for call in calls] == ["2048m", "64m"]
    assert "ulimit -s unlimited" not in calls[0][-1]
    assert "ulimit -s unlimited" in calls[1][-1]
    assert "timeout -s TERM -k 1s 1.5s" in calls[1][-1]


def test_compile_oom_is_infrastructure_failure(tmp_path):
    service = DockerOnlineJudge(tmp_path)
    run, _ = docker_stub((1, b"", b"compiler killed", True))
    with (
        patch("testgen.infrastructure.judges.docker_judge.subprocess.run", side_effect=run),
        pytest.raises(RuntimeError, match="^compile OOM$"),
    ):
        service.judge(submission())


def test_ce_has_one_result_per_test_and_keeps_compiler_diagnostics(tmp_path):
    service = DockerOnlineJudge(tmp_path)
    run, calls = docker_stub((1, b"", b"bad syntax\nline 7", False))
    with patch("testgen.infrastructure.judges.docker_judge.subprocess.run", side_effect=run):
        result = service.judge(submission("", ""))
    assert len(calls) == 1
    assert result == {
        "mode": "ONLINE_JUDGE",
        "contractVersion": "1.1",
        "verdict": "CE",
        "compileError": "bad syntax\nline 7",
        "results": [
            {
                "id": case_id,
                "verdict": "CE",
                "stdout": "",
                "stderr": "compilation failed",
                "elapsedMs": 0,
                "memoryKb": None,
            }
            for case_id in ("t1", "t2")
        ],
    }


def test_output_limit_is_in_bytes_and_ole_skips_checker(tmp_path):
    service = DockerOnlineJudge(tmp_path, sandbox_settings={**load_sandbox_settings(), "output_limit_bytes": 4})
    run, _ = docker_stub(
        (0, b"", b"", False),
        (0, "éé".encode(), b"", False),
        (0, "ééa".encode(), b"", False),
        (0, b"no", b"", False),
        (124, b"", b"", False),
    )
    with patch("testgen.infrastructure.judges.docker_judge.subprocess.run", side_effect=run):
        result = service.judge(submission("éé", "ééa", "ok", ""))
    assert result["verdict"] == "OLE"
    assert [row["verdict"] for row in result["results"]] == ["AC", "OLE", "WA", "TLE"]


class FakeJudge(OnlineJudgePort):
    def languages(self):
        return [{"id": "cpp20"}]

    def judge(self, request, should_cancel=None, progress=None):
        return {"mode": "ONLINE_JUDGE", "contractVersion": "1.1", "verdict": "AC", "results": []}


@pytest.fixture
def judge_client(tmp_path):
    managers = []

    def make(service, **limits):
        app = FastAPI()
        operations = JudgeOperationManager(tmp_path / "operations.db", service)
        managers.append(operations)
        app.include_router(
            create_online_judge_router(
                service, lambda: None, operations, sandbox_settings={**load_sandbox_settings(), **limits}
            )
        )
        return TestClient(app)

    yield make
    for manager in managers:
        manager.shutdown()


@pytest.mark.parametrize("path", [EVALUATE, OPERATIONS])
def test_each_route_enforces_configured_test_and_http_body_limits(judge_client, path):
    body = submission("éé")
    raw = json.dumps(body, ensure_ascii=False).encode()
    with judge_client(FakeJudge(), test_limit_bytes=4, request_limit_bytes=len(raw)) as api:
        headers = {"Content-Type": "application/json"}
        assert api.post(path, content=raw, headers=headers).status_code == (200 if path == EVALUATE else 202)
        assert api.post(path, content=raw + b" ", headers=headers).status_code == 422
        oversized_test = json.dumps(submission("ééa"), ensure_ascii=False, separators=(",", ":")).encode()
        assert len(oversized_test) < len(raw)
        rejected = api.post(path, content=oversized_test, headers=headers)
        assert rejected.status_code == 422
        assert "testcase t1" in rejected.json()["detail"][0]["msg"]


def test_multi_megabyte_case_is_accepted(judge_client):
    with judge_client(FakeJudge()) as api:
        body = submission()
        body["tests"][0]["input_text"] = "0" * 3_790_000
        assert api.post(EVALUATE, json=body).status_code == 200


@pytest.mark.parametrize("expires", [False, True])
def test_evaluate_waits_for_the_slot_or_returns_retry_after(judge_client, expires):
    started, release, waiting = Event(), Event(), Event()

    class HoldingJudge(FakeJudge):
        def judge(self, request, should_cancel=None, progress=None):
            if request["source"] == "first":
                started.set()
                assert release.wait(10), "test did not release first submission"
            return super().judge(request, should_cancel, progress)

    class ObservedSemaphore:
        def __init__(self, *args, **kwargs):
            self.semaphore = Semaphore(*args, **kwargs)

        async def acquire(self):
            if self.semaphore.value == 0:
                waiting.set()
            await self.semaphore.acquire()

        def release(self):
            self.semaphore.release()

    with patch("testgen.controller.http.online_judge.Semaphore", ObservedSemaphore):
        api = judge_client(HoldingJudge(), busy_wait_seconds=0.05 if expires else 5)
    with api, ThreadPoolExecutor(2) as workers:
        first = workers.submit(api.post, EVALUATE, json={**submission(), "source": "first"})
        try:
            assert started.wait(5)
            second = workers.submit(api.post, EVALUATE, json=submission())
            assert waiting.wait(5)
            if expires:
                response = second.result(timeout=5)
                assert response.status_code == 503
                assert response.headers["Retry-After"] == "2"
            else:
                assert not second.done()
        finally:
            release.set()
        assert first.result(timeout=5).status_code == 200
        if not expires:
            assert second.result(timeout=5).status_code == 200


@pytest.mark.parametrize(
    ("field", "invalid"),
    [
        ("compile_memory", "0m"),
        ("compile_memory", "5m"),
        ("output_limit_bytes", 0),
        ("test_limit_bytes", "16777216"),
        ("request_limit_bytes", -1),
        ("busy_wait_seconds", -1),
    ],
)
def test_invalid_settings_fail_validation(tmp_path, field, invalid):
    config = tmp_path / "sandbox.json"
    config.write_text(json.dumps({**load_sandbox_settings(), field: invalid}), encoding="utf-8")
    with pytest.raises(ConfigError, match=field):
        load_sandbox_settings(config)
