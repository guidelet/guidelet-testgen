"""Evidence needed before a reproducible evaluation batch."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from testgen.docker_judge import DockerJudge
from testgen.domain import Case, Result, Solution
from testgen.evaluation.execution import ExecutionService
from testgen.reporting.provenance import capture_provenance
from testgen.resource_limits import metadata_limits


class BatchEvidenceTests(TestCase):
    def test_oracle_records_verdict_for_every_case_after_first_failure(self):
        class Judge:
            def execute_many(self, solution, cases):
                return [
                    Result(solution.id, "PASS", case_id, "wrong\n" if index == 0 else "ok\n", memory_kb=1234)
                    for index, (case_id, _) in enumerate(cases)
                ]

        class Checker:
            def accepts_case(self, actual, expected, input_text):
                return actual == expected

        with TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "tmp") as directory:
            root = Path(directory)
            execution = ExecutionService(Judge(), Checker())
            execution._execution_log = root / "oracle.jsonl"
            solution = Solution("oracle1", "CodeNet Accepted", "Python", root / "oracle.py")
            cases = [Case("c1", "1\n", "ok\n", "test", 0), Case("c2", "2\n", "ok\n", "test", 0)]
            verdicts = execution._judge_pool([solution], cases, {solution.id: Result(solution.id, "PASS")}, "CodeNet")
            self.assertEqual(verdicts[solution.id].verdict, "WA")
            self.assertEqual([row["case_id"] for row in execution.oracle_case_verdicts[solution.id]], ["c1", "c2"])
            self.assertEqual(execution.oracle_case_verdicts[solution.id][1]["memory_kb"], 1234)

    def test_contest_metadata_wins_over_generic_sandbox_defaults(self):
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "tmp") as directory:
            root = Path(directory)
            (root / "metadata.json").write_text(
                json.dumps(
                    {
                        "time_limit_ms": 1500,
                        "memory_limit_kb": 131072,
                    }
                ),
                encoding="utf-8",
            )
            limits = metadata_limits(root)
            self.assertEqual(limits["time_limit_seconds"], 1.5)
            self.assertEqual(limits["memory_limit_mb"], 128)
            judge = DockerJudge.__new__(DockerJudge)
            judge.limits = {"run_timeout_seconds": 5, "memory": "512m"}
            judge.apply_sandbox_spec(limits)
            self.assertEqual(judge.limits["run_timeout_seconds"], 1.5)
            self.assertEqual(judge.limits["memory"], "128m")

    def test_provenance_contains_config_hashes_and_model_options(self):
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / "tmp") as directory:
            root = Path(directory)
            for name in ("pipeline.json", "judge.json", "runtimes.json", "sandbox.json"):
                (root / name).write_text("{}", encoding="utf-8")
            config = {
                "pipeline_config": str(root / "pipeline.json"),
                "judge_config": str(root / "judge.json"),
                "runtime_config": str(root / "runtimes.json"),
                "sandbox_config": str(root / "sandbox.json"),
                "model": "ollama",
                "ollama_model": "gemma4:31b-cloud",
                "ollama_max_tokens": 32768,
                "llm_seed": 42,
            }
            record = capture_provenance(root, config)
            self.assertEqual(record["model"]["seed"], 42)
            self.assertEqual(record["model"]["name"], "gemma4:31b-cloud")
            self.assertEqual(len(record["config_sha256"]["pipeline.json"]), 64)
