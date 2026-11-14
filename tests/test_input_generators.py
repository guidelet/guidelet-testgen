"""GEN-Base: the LLM writes input generators; the pipeline runs them per seed."""
import subprocess
import sys
import unittest

from testgen.generation.input_generators import (
    MAX_GENERATED_INPUT_CHARS, GeneratorCaseService,
)
from testgen.llm_contract import TaskType

GEN_RANGE = (
    "import random\nseed=int(input())\nrng=random.Random(seed)\n"
    "n=rng.randint(1,5)\nprint(n)\nprint(*[rng.randint(1,9) for _ in range(n)])\n"
)
GEN_CONST = "input()\nprint(1)\nprint(7)\n"
TEST_MODEL = {"coverage_obligations": [{"id": "C1", "critical": True},
                                        {"id": "C2", "critical": False}]}


class FakeClient:
    def __init__(self, payload):
        self.payload, self.requests = payload, []

    def ask_json(self, prompt, label="LLM", **_):
        self.requests.append(prompt)
        return self.payload


def local_runner(calls):
    """Stand-in for the sandbox: run the generator with the local interpreter."""
    def run(gen_id, source, seeds):
        calls.append((gen_id, list(seeds)))
        out = []
        for seed in seeds:
            proc = subprocess.run([sys.executable, "-I", "-c", source], input=f"{seed}\n",
                                  capture_output=True, text=True, timeout=10)
            out.append((proc.stdout if proc.returncode == 0 else None, proc.stderr))
        return out
    return run


def service(payload, **kwargs):
    gen = GeneratorCaseService(FakeClient(payload), **kwargs)
    calls = []
    gen.attach_runner(local_runner(calls))
    return gen, calls


class GeneratorCaseServiceTests(unittest.TestCase):
    def test_generators_expand_into_distinct_certifiable_cases(self):
        gen, calls = service({"rationale": "r", "cases": [
            {"name": "rand", "family": "random", "coverage_tags": ["C1", "BOGUS"],
             "count": 12, "generator_python": GEN_RANGE},
            {"name": "const", "family": "fixed", "coverage_tags": ["C2"],
             "count": 5, "generator_python": GEN_CONST},
        ]}, cases_per_round=40, generators_per_round=2)
        plan = gen.generate_baseline("statement", TEST_MODEL, 0, 40, 40)
        self.assertEqual(plan["mode"], "input_generators")
        inputs = [c["input"].strip() for c in plan["cases"]]
        self.assertEqual(len(inputs), len(set(inputs)))
        # The constant generator yields one input however many seeds it gets.
        self.assertEqual(sum(c["family"] == "gen:fixed" for c in plan["cases"]), 1)
        rand = [c for c in plan["cases"] if c["family"] == "gen:random"]
        self.assertGreater(len(rand), 3)
        self.assertTrue(all(c["coverage_tags"] == ["C1"] for c in rand))
        self.assertEqual([len(seeds) for _, seeds in calls], [12, 5])

    def test_counts_are_scaled_to_the_round_target(self):
        gen, calls = service({"cases": [
            {"name": "a", "count": 100, "generator_python": GEN_RANGE},
            {"name": "b", "count": 100, "generator_python": GEN_RANGE + "#b\n"},
        ]}, cases_per_round=10, generators_per_round=2)
        gen.generate_baseline("s", TEST_MODEL, 0, 10, 10)
        self.assertLessEqual(sum(len(seeds) for _, seeds in calls), 10)

    def test_failing_oversized_and_invalid_generators_are_dropped(self):
        big = f"input()\nprint('x'*{MAX_GENERATED_INPUT_CHARS + 10})\n"
        gen, _ = service({"cases": [
            {"name": "crash", "count": 3, "generator_python": "raise SystemExit(1)\n"},
            {"name": "big", "count": 2, "generator_python": big},
            {"name": "nosrc", "count": 2},
            "not a generator",
        ]}, generators_per_round=4)
        plan = gen.generate_baseline("s", TEST_MODEL, 0, 5, 5)
        self.assertEqual(plan["cases"], [])
        self.assertEqual([g["name"] for g in plan["generators"]], ["crash", "big"])
        log = {row["name"]: row for row in gen.generator_log}
        self.assertEqual(log["crash"]["failed"], 3)
        self.assertEqual(log["big"]["oversized"], 2)

    def test_rounds_use_different_seeds_and_the_adaptive_task_type(self):
        seen_tasks = []

        class Client(FakeClient):
            def ask(self, request):
                seen_tasks.append(request.task_type)
                return self.payload

        gen = GeneratorCaseService(Client({"cases": [
            {"name": "a", "count": 3, "generator_python": GEN_RANGE}]}),
            cases_per_round=3, generators_per_round=1)
        calls = []
        gen.attach_runner(local_runner(calls))
        gen.generate_baseline("s", TEST_MODEL, 0, 3, 3)
        gen.generate("s", {"test_model": TEST_MODEL}, 1, 3, 3)
        self.assertEqual(seen_tasks, [TaskType.GENERATE_BASELINE_CASES,
                                      TaskType.GENERATE_ADAPTIVE_CASES])
        self.assertTrue(set(calls[0][1]).isdisjoint(calls[1][1]))

    def test_no_per_case_repair_and_runner_is_required(self):
        gen = GeneratorCaseService(FakeClient({"cases": [
            {"name": "a", "count": 1, "generator_python": GEN_CONST}]}))
        self.assertEqual(gen.repair_batch("s", {}, [{"proposal_index": 0}], 1), [])
        with self.assertRaises(RuntimeError):
            gen.generate_baseline("s", TEST_MODEL, 0, 1, 1)

    def test_prompt_states_the_generator_protocol_not_literal_cases(self):
        gen, _ = service({"cases": []}, generators_per_round=3)
        gen.generate_baseline("s", TEST_MODEL, 0, 40, 40)
        prompt = gen.client.requests[0]
        self.assertIn("GENERATOR PROTOCOL", prompt)
        self.assertIn("Write exactly 3 input generators", prompt)
        self.assertNotIn("RECIPE PROTOCOL", prompt)

    def test_generator_schema_is_sent_instead_of_the_case_schema(self):
        from testgen.structured_output import InputGeneratorsResponse
        models = []

        class Client(FakeClient):
            def ask(self, request):
                models.append(request.response_model)
                return self.payload

        gen = GeneratorCaseService(Client({"cases": []}))
        gen.attach_runner(local_runner([]))
        gen.generate_baseline("s", TEST_MODEL, 0, 40, 40)
        self.assertEqual(models, [InputGeneratorsResponse])
        InputGeneratorsResponse.model_validate({"requested_count": 40, "cases": [
            {"name": "a", "count": 30, "generator_python": GEN_RANGE}]})


if __name__ == "__main__":
    unittest.main()
