from pathlib import Path
from types import SimpleNamespace

from testgen.infrastructure.judges.docker_judge import OUTPUT_LIMIT_MESSAGE, DockerJudge


def _judge(stdout: str, limit: int = 10):
    judge = DockerJudge.__new__(DockerJudge)
    judge.limits = {"stdout_limit_bytes": limit, "stderr_limit_bytes": 100, "run_timeout_seconds": 1}
    judge._compiled = {"s": (Path("."), "img", "cmd")}
    judge._run = lambda *args, **kwargs: (0, stdout, "", False, False, 100)
    return judge.execute(SimpleNamespace(id="s"), "c1", "")


def test_output_over_limit_is_not_judged_as_a_prefix():
    result = _judge("YES\n" * 3)  # 12 chars > 10
    assert result.verdict == "RE"
    assert result.actual == "" and result.stderr == OUTPUT_LIMIT_MESSAGE


def test_output_at_limit_passes():
    result = _judge("YES\nNO\nYE")  # exactly 10 chars
    assert result.verdict == "PASS" and result.actual == "YES\nNO\nYE"
