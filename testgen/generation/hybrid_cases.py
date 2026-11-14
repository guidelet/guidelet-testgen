"""HYB-Base: each round mixes LLM-written targeted testcases with generator inputs.

Branch note: this module exists only on ``HYB-Base`` (branched from
``GEN-Base``). ``LLM-Base`` and ``GEN-Base`` stay separate designs; none of the
three branches is ever merged into another.

Per round the test model is asked twice:
* the LLM-Base prompt for ``llm_cases`` literal testcases (round 1: boundaries
  and special structures from the test model; later rounds: counterexamples for
  the surviving wrong candidates), and
* the GEN-Base prompt for generators producing ``gen_cases`` inputs (volume,
  random stress, remaining coverage).
LLM-written cases come first in the plan, so the suite's first k tests are the
targeted ones. Rejected LLM-written cases are repaired as in LLM-Base; generator
inputs are not repaired one by one, as in GEN-Base. Top-up uses LLM-written
cases, which aim at exactly what is missing.
"""

from __future__ import annotations

from .cases import CaseGenerationService
from .input_generators import GeneratorCaseService


class HybridCaseService(GeneratorCaseService):
    def __init__(self, client, llm_cases: int = 10, gen_cases: int = 30,
                 generators_per_round: int = 5, llm_workers: int = 1):
        if not 1 <= llm_cases <= CaseGenerationService.MAX_CASES_PER_REQUEST:
            raise ValueError("llm_cases must be between 1 and 10")
        if gen_cases < 1:
            raise ValueError("gen_cases must be >= 1")
        super().__init__(client, llm_cases + gen_cases, generators_per_round, llm_workers)
        self.llm_cases, self.gen_cases = llm_cases, gen_cases

    @staticmethod
    def _merge(llm_plan: dict, gen_plan: dict, requested: int) -> dict:
        cases, seen = [], set()
        for row in [*llm_plan.get("cases", []), *gen_plan.get("cases", [])]:
            key = row.get("input", "").strip() if isinstance(row, dict) else ""
            if key and key not in seen:
                seen.add(key)
                cases.append(row)
        rationale = " | ".join(r for r in (llm_plan.get("rationale"), gen_plan.get("rationale"))
                               if isinstance(r, str) and r)
        return {"mode": "hybrid", "requested_count": requested, "rationale": rationale,
                "cases": cases, "llm_cases": len(llm_plan.get("cases", [])),
                "generator_cases": len(gen_plan.get("cases", [])),
                "generators": gen_plan.get("generators", [])}

    def generate_baseline(self, statement, test_model, iteration, min_cases, max_cases):
        llm = CaseGenerationService.generate_baseline(
            self, statement, test_model, iteration, self.llm_cases, self.llm_cases)
        gen = GeneratorCaseService.generate_baseline(
            self, statement, test_model, iteration, self.gen_cases, self.gen_cases)
        return self._merge(llm, gen, max_cases)

    def generate(self, statement, feedback, iteration, min_cases, max_cases):
        llm = CaseGenerationService.generate(
            self, statement, feedback, iteration, self.llm_cases, self.llm_cases)
        gen = GeneratorCaseService.generate(
            self, statement, feedback, iteration, self.gen_cases, self.gen_cases)
        return self._merge(llm, gen, max_cases)

    def top_up(self, statement, feedback, iteration, missing_cases, baseline=False):
        return CaseGenerationService.top_up(
            self, statement, feedback, iteration, missing_cases, baseline)

    def repair_batch(self, statement, feedback, rejected, attempt):
        llm_written = [row for row in rejected
                       if not str(row.get("family", "")).startswith("gen:")]
        if not llm_written:
            return []
        return CaseGenerationService.repair_batch(self, statement, feedback, llm_written, attempt)
