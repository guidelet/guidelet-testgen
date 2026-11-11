import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from testgen.application.run_pipeline import RunPipeline
from testgen.checker import checker_from_profile
from testgen.coverage import TestModelResponse, normalize_test_model
from testgen.docker_judge import DockerJudge
from testgen.fallback import neutral_result
from testgen.generation.test_model import _statement_sandbox_limits, build_test_model
from testgen.llm_contract import FailurePolicy, TaskType
from testgen.retrying_judge import RetryingJudge

TEST_TMP = Path(__file__).resolve().parents[2] / ".test-tmp"


class TestModelSpecTests(unittest.TestCase):
    def test_test_model_generation_is_required(self):
        class Client:
            request = None

            def ask(self, request):
                self.request = request
                raise RuntimeError("stop after observing request")

        client = Client()
        with self.assertRaisesRegex(RuntimeError, "observing request"):
            build_test_model(client, "statement")
        self.assertEqual(client.request.task_type, TaskType.BUILD_TEST_MODEL)
        self.assertEqual(client.request.failure_policy, FailurePolicy.REQUIRED)

    def test_explicit_statement_limits_are_parsed_without_llm_guessing(self):
        self.assertEqual(
            _statement_sandbox_limits("- Time limit: `3000 ms`\n- Memory limit: `1048576 KB`"),
            {"time_limit_seconds": 3.0, "memory_limit_mb": 1024},
        )

    def test_schema_accepts_checker_and_sandbox(self):
        payload = {
            "checker": {"kind": "FLOAT", "epsilon": 1e-6},
            "sandbox": {"time_limit_seconds": 3, "memory_limit_mb": 1024},
            "input_grammar": "n followed by n integers",
            "constraints": [],
            "variables": [],
            "relations": [],
            "output_partitions": [],
            "sequences": [],
            "fault_model": [],
            "warnings": [],
            "coverage_obligations": [
                {
                    "id": "minimum",
                    "category": "boundary",
                    "description": "minimum valid input",
                    "priority": "critical",
                    "required": True,
                }
            ],
        }
        model = TestModelResponse.model_validate(payload)
        self.assertEqual(model.checker.kind, "FLOAT")
        self.assertEqual(model.sandbox.memory_limit_mb, 1024)

    def test_schema_keeps_float_checker_with_compact_variable_shapes(self):
        base = {
            "checker": {"kind": "FLOAT", "epsilon": 1e-6},
            "input_grammar": "n followed by records",
            "constraints": [],
            "relations": [],
            "output_partitions": [],
            "sequences": [],
            "fault_model": [],
            "warnings": [],
            "coverage_obligations": [
                {
                    "id": "minimum",
                    "category": "boundary",
                    "description": "minimum valid input",
                    "priority": "critical",
                    "required": True,
                }
            ],
        }
        for variables in (
            ["n", "x"],
            [{"name": "n", "type": "integer"}],
        ):
            model = TestModelResponse.model_validate({**base, "variables": variables})
            self.assertEqual(model.checker.kind, "FLOAT")
            self.assertEqual(model.variables[0].name, "n")

    def test_normalizer_bounds_untrusted_specs(self):
        normalized = normalize_test_model(
            {
                "checker": {"kind": "FLOAT", "epsilon": "0.000001"},
                "sandbox": {"time_limit_seconds": 1000, "memory_limit_mb": 99999},
            }
        )
        self.assertEqual(normalized["checker"]["epsilon"], 1e-6)
        self.assertEqual(normalized["sandbox"]["time_limit_seconds"], 60.0)
        self.assertEqual(normalized["sandbox"]["memory_limit_mb"], 4096)

    def test_optional_fallback_contains_safe_specs(self):
        result = neutral_result(TaskType.BUILD_TEST_MODEL)
        normalized = normalize_test_model(result)
        self.assertEqual(normalized["checker"]["kind"], "TOKEN")
        self.assertEqual(normalized["sandbox"]["memory_limit_mb"], 512)

    def test_pipeline_applies_generated_specs_before_execution(self):
        class Generator:
            cases_per_round = 10

        with TemporaryDirectory(dir=TEST_TMP, ignore_cleanup_errors=True) as directory:
            backend = DockerJudge(Path(directory))
            judge = RetryingJudge(backend)
            pipeline = RunPipeline(
                Generator(),
                Generator(),
                judge,
                checker_from_profile({"kind": "TOKEN"}),
                auto_checker=True,
                auto_sandbox=True,
            )
            model = normalize_test_model(
                {
                    "checker": {"kind": "FLOAT", "epsilon": 1e-5},
                    "sandbox": {"time_limit_seconds": 3, "memory_limit_mb": 1024},
                }
            )
            pipeline._apply_test_model_specs(model)
            self.assertEqual(pipeline.checker.kind, "FLOAT")
            self.assertEqual(pipeline.execution.checker.kind, "FLOAT")
            self.assertEqual(backend.limits["run_timeout_seconds"], 3.0)
            self.assertEqual(backend.limits["memory"], "1024m")

    def test_pipeline_test_model_is_preserved_for_solution_generation(self):
        model = normalize_test_model(
            {
                "checker": {"kind": "FLOAT", "epsilon": 1e-6},
                "input_grammar": "n followed by n values",
                "variables": [{"name": "n", "description": "size", "domain": "1..100"}],
                "fault_model": ["off-by-one"],
                "coverage_obligations": [
                    {
                        "id": "minimum",
                        "category": "boundary",
                        "description": "n = 1",
                        "priority": "critical",
                        "required": True,
                    }
                ],
            }
        )
        from testgen.generation.cases import CaseGenerationService
        from testgen.generation.solutions import SolutionGenerationService

        forwarded = SolutionGenerationService._compact_analysis({"analysis_source": "pipeline_test_model", **model})
        self.assertEqual(forwarded["checker"]["kind"], "FLOAT")
        self.assertEqual(forwarded["input_grammar"], "n followed by n values")
        self.assertEqual(forwarded["fault_model"], ["off-by-one"])
        self.assertEqual(forwarded["coverage_obligations"][0]["id"], "minimum")
        case_model = CaseGenerationService._compact_test_model(model)
        self.assertEqual(case_model["checker"]["kind"], "FLOAT")
        self.assertEqual(case_model["variables"][0]["name"], "n")
        self.assertEqual(case_model["fault_model"], ["off-by-one"])

    def test_generated_special_checker_is_never_executed(self):
        class Generator:
            cases_per_round = 10

        with TemporaryDirectory(dir=TEST_TMP, ignore_cleanup_errors=True) as directory:
            pipeline = RunPipeline(
                Generator(),
                Generator(),
                DockerJudge(Path(directory)),
                checker_from_profile({"kind": "TOKEN"}),
                auto_checker=True,
            )
            model = normalize_test_model({"checker": {"kind": "PYTHON_SCRIPT", "multiple_valid_answers": True}})
            with self.assertRaisesRegex(RuntimeError, "audited problem-local checker"):
                pipeline._apply_test_model_specs(model)


if __name__ == "__main__":
    unittest.main()
