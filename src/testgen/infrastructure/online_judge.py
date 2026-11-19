"""Shared Docker judge adapter for independent online-judge clients."""

import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from testgen.api.judge_operations import JudgeCanceled
from testgen.checker import checker_from_profile
from testgen.domain import Solution
from testgen.infrastructure.judges.docker_judge import DockerJudge
from testgen.model.online_judge import OnlineJudgePort
from testgen.runtime import RuntimeCatalog
from testgen.settings import load_sandbox_settings

CONTRACT_VERSION = "1.1"


class DockerOnlineJudge(OnlineJudgePort):
    def __init__(
        self, root: Path, catalog: RuntimeCatalog | None = None, *, sandbox_settings: dict | None = None
    ) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.catalog = catalog or RuntimeCatalog()
        self.sandbox_settings = load_sandbox_settings() if sandbox_settings is None else sandbox_settings.copy()

    def languages(self) -> list[dict]:
        return [
            {
                "id": runtime.id,
                "name": next((d for d in runtime.dialects if d), runtime.language),
                "extension": runtime.extension,
                "mode": "ONLINE_JUDGE",
            }
            for runtime in self.catalog.runtimes
            if not self.catalog.images[runtime.image].get("oracle_only", False)
        ]

    def judge(
        self,
        request: dict,
        should_cancel: Callable[[], bool] | None = None,
        progress: Callable[[dict], None] | None = None,
    ) -> dict:
        def check_cancel() -> None:
            if should_cancel is not None and should_cancel():
                raise JudgeCanceled()

        check_cancel()
        runtime = next((r for r in self.catalog.runtimes if r.id == request["language"]), None)
        allowed = {row["id"] for row in self.languages()}
        if runtime is None or runtime.id not in allowed:
            raise ValueError("unsupported language")
        checker = checker_from_profile({"kind": request["checkerType"]})
        with tempfile.TemporaryDirectory(prefix="oj-", dir=self.root) as temporary:
            work = Path(temporary)
            source = work / runtime.source_file
            source.write_text(request["source"], encoding="utf-8")
            solution = Solution("submission", "user_submission", runtime.language, source, dialect=runtime.dialects[0])
            judge = DockerJudge(
                work / "build",
                self.catalog,
                sandbox_settings={
                    **self.sandbox_settings,
                    "run_timeout_seconds": request["timeLimitMs"] / 1000,
                    "memory": f"{request['memoryLimitMb']}m",
                },
            )
            response = {"mode": "ONLINE_JUDGE", "contractVersion": CONTRACT_VERSION}
            check_cancel()
            compile_started = time.monotonic()
            compiled = judge.compile(solution)
            if progress is not None:
                progress(
                    {
                        "phase": "compile",
                        "elapsed_ms": round((time.monotonic() - compile_started) * 1000),
                        "verdict": compiled.verdict,
                        "memory_kb": compiled.memory_kb,
                    }
                )
            check_cancel()
            if compiled.verdict == "CE":
                return {
                    **response,
                    "verdict": "CE",
                    "compileError": compiled.stderr,
                    "results": [
                        {
                            "id": case["id"],
                            "verdict": "CE",
                            "stdout": "",
                            "stderr": "compilation failed",
                            "elapsedMs": 0,
                            "memoryKb": None,
                        }
                        for case in request["tests"]
                    ],
                }
            if compiled.verdict != "PASS":
                raise RuntimeError(compiled.stderr or compiled.verdict)
            results = []
            for case in request["tests"]:
                check_cancel()
                started = time.monotonic()
                result = judge.execute(solution, case["id"], case["input_text"])
                check_cancel()
                verdict = result.verdict
                if verdict == "PASS":
                    verdict = (
                        "AC"
                        if checker.accepts_case(result.actual, case["expected_output"], case["input_text"])
                        else "WA"
                    )
                if verdict not in {"AC", "WA", "RE", "TLE", "MLE", "OLE"}:
                    raise RuntimeError(result.stderr or verdict)
                elapsed_ms = round((time.monotonic() - started) * 1000)
                if progress is not None:
                    progress(
                        {
                            "phase": "case",
                            "case_id": case["id"],
                            "elapsed_ms": elapsed_ms,
                            "verdict": verdict,
                            "memory_kb": result.memory_kb,
                        }
                    )
                results.append(
                    {
                        "id": case["id"],
                        "verdict": verdict,
                        "stdout": self._stdout_preview(result.actual),
                        "stderr": result.stderr,
                        "elapsedMs": elapsed_ms,
                        "memoryKb": result.memory_kb,
                    }
                )
            return {
                **response,
                "verdict": next((result["verdict"] for result in results if result["verdict"] != "AC"), "AC"),
                "results": results,
            }

    def _stdout_preview(self, stdout: str) -> str:
        limit = self.sandbox_settings["stdout_limit_bytes"]
        return stdout[:limit].encode("utf-8")[:limit].decode("utf-8", errors="ignore")
