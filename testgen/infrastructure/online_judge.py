"""Shared Docker judge adapter for independent online-judge clients."""

from pathlib import Path
import tempfile
import time

from ..checker import checker_from_profile
from ..docker_judge import DockerJudge
from ..domain import Solution
from ..model.online_judge import OnlineJudgePort
from ..runtime import RuntimeCatalog


class DockerOnlineJudge(OnlineJudgePort):
    def __init__(self, root: Path, catalog: RuntimeCatalog | None = None):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.catalog = catalog or RuntimeCatalog()

    def languages(self) -> list[dict]:
        return [
            {"id": runtime.id, "name": next((d for d in runtime.dialects if d), runtime.language),
             "extension": runtime.extension, "mode": "ONLINE_JUDGE"}
            for runtime in self.catalog.runtimes
            if not self.catalog.images[runtime.image].get("oracle_only", False)
        ]

    def judge(self, request: dict) -> dict:
        runtime = next((r for r in self.catalog.runtimes if r.id == request["language"]), None)
        allowed = {row["id"] for row in self.languages()}
        if runtime is None or runtime.id not in allowed:
            raise ValueError("unsupported language")
        checker = checker_from_profile({"kind": request["checkerType"]})
        with tempfile.TemporaryDirectory(prefix="oj-", dir=self.root) as temporary:
            work = Path(temporary)
            source = work / runtime.source_file
            source.write_text(request["source"], encoding="utf-8")
            solution = Solution("submission", "user_submission", runtime.language, source,
                                dialect=runtime.dialects[0])
            judge = DockerJudge(work / "build", self.catalog)
            judge.limits["run_timeout_seconds"] = request["timeLimitMs"] / 1000
            judge.limits["memory"] = f"{request['memoryLimitMb']}m"
            compiled = judge.compile(solution)
            if compiled.verdict == "CE":
                return {"mode": "ONLINE_JUDGE", "compileError": compiled.stderr, "results": []}
            if compiled.verdict != "PASS":
                raise RuntimeError(compiled.stderr or compiled.verdict)
            results = []
            for case in request["tests"]:
                started = time.monotonic()
                result = judge.execute(solution, case["id"], case["input_text"])
                verdict = result.verdict
                if verdict == "PASS":
                    verdict = "AC" if checker.accepts_case(
                        result.actual, case["expected_output"], case["input_text"]
                    ) else "WA"
                if verdict not in {"AC", "WA", "RE", "TLE"}:
                    raise RuntimeError(result.stderr or verdict)
                results.append({"id": case["id"], "verdict": verdict,
                                "stdout": result.actual, "stderr": result.stderr,
                                "elapsedMs": round((time.monotonic() - started) * 1000)})
            return {"mode": "ONLINE_JUDGE", "results": results}
