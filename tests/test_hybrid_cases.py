"""HYB-Base: LLM-written targeted cases plus generator inputs in every round."""
import unittest

from testgen.generation.hybrid_cases import HybridCaseService
from testgen.llm_contract import TaskType
from testgen.structured_output import InputGeneratorsResponse

GEN = ("import random\nseed=int(input())\nrng=random.Random(seed)\n"
       "print(rng.randint(1,10**6))\n")
TEST_MODEL = {"coverage_obligations": [{"id": "C1", "critical": True}]}


class Client:
    """Answers generator requests and literal-case requests differently."""

    def __init__(self):
        self.requests = []

    def ask(self, request):
        self.requests.append(request)
        if request.response_model is InputGeneratorsResponse:
            return {"cases": [{"name": "rand", "count": 30, "coverage_tags": ["C1"],
                               "generator_python": GEN}]}
        if request.task_type is TaskType.REPAIR_CASES:
            return {"repairs": []}
        return {"cases": [{"input_parts": [f"{i}\n"], "family": "edge",
                           "coverage_tags": ["C1"]} for i in (0, -1, 7)]}


def runner(gen_id, source, seeds):
    return [(f"{seed * 7919 % 1000003}\n", "") for seed in seeds]


class HybridTests(unittest.TestCase):
    def service(self):
        svc = HybridCaseService(Client(), llm_cases=3, gen_cases=30, generators_per_round=1)
        svc.attach_runner(runner)
        return svc

    def test_round_contains_llm_cases_first_then_generator_inputs(self):
        svc = self.service()
        plan = svc.generate_baseline("s", TEST_MODEL, 0, 33, 33)
        self.assertEqual(plan["mode"], "hybrid")
        self.assertEqual(plan["llm_cases"], 3)
        self.assertEqual(plan["generator_cases"], 30)
        families = [c["family"] for c in plan["cases"]]
        self.assertEqual(families[:3], ["edge"] * 3)
        self.assertTrue(all(f.startswith("gen:") for f in families[3:]))
        self.assertEqual(svc.cases_per_round, 33)

    def test_both_prompts_are_sent_each_round(self):
        svc = self.service()
        svc.generate_baseline("s", TEST_MODEL, 0, 33, 33)
        svc.generate("s", {"test_model": TEST_MODEL}, 1, 33, 33)
        kinds = [(r.task_type, r.response_model is InputGeneratorsResponse)
                 for r in svc.client.requests]
        self.assertIn((TaskType.GENERATE_BASELINE_CASES, False), kinds)
        self.assertIn((TaskType.GENERATE_BASELINE_CASES, True), kinds)
        self.assertIn((TaskType.GENERATE_ADAPTIVE_CASES, False), kinds)
        self.assertIn((TaskType.GENERATE_ADAPTIVE_CASES, True), kinds)

    def test_only_llm_written_cases_are_repaired(self):
        svc = self.service()
        self.assertEqual(svc.repair_batch("s", {}, [{"family": "gen:rand", "proposal_index": 1}], 1), [])
        svc.repair_batch("s", {}, [{"family": "edge", "proposal_index": 2, "input": "x"}], 1)
        self.assertEqual(svc.client.requests[-1].task_type, TaskType.REPAIR_CASES)

    def test_top_up_uses_llm_written_cases(self):
        svc = self.service()
        plan = svc.top_up("s", {"test_model": TEST_MODEL}, 0, 3, baseline=True)
        self.assertTrue(plan["cases"])
        self.assertFalse(any(c["family"].startswith("gen:") for c in plan["cases"]))


if __name__ == "__main__":
    unittest.main()
