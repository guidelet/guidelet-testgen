"""Generate, certify, judge, and report one problem at a time."""

from __future__ import annotations
from testgen.persistence import RunStore, default_run_store, RunCheckpoint

import time
from pathlib import Path

from ..evaluation.execution import ExecutionService
from ..certification.references import ReferenceCertification
from ..certification.mutants import MutantCertification
from ..certification.mutant_pool import MutantPoolBuilder, MutantPoolPolicy
from ..application.refinement import RefinementRunner, RefinementPolicy
from ..evaluation.external import ExternalEvaluator
from ..application.resume_run import ResumeRun
from ..certification.reference_pool import ReferencePoolBuilder
from ..reporting.report_builder import build_report
from ..checker import Checker, checker_from_profile
from ..checkers.generated_python import (
    GeneratedCheckerSafetyError,
    accepts_reads_expected, strip_unused_imports,
    validate_generated_checker_source,
)
from ..coverage import coverage_summary, normalize_test_model
from ..evaluation.metrics import metrics
from ..llm_contract import LLMResponseError, LLMTransportError
from ..throttle import EndpointBusyError
from ..generation.test_model import _statement_sandbox_limits
from ..generation.solutions import GenerationIncompleteError
from ..domain import (
    Case, CaseGenerator, Judge, OracleSource, Result, Solution, SolutionGenerator,
)
from ..progress import ConsoleProgress


from ..problem import samples, requires_input_aware_checker, _has_sample_section

from ..evaluation.holdout import HoldoutEvaluator


from ..suite import case_record, suite_lock


DEGRADABLE_PIPELINE_ERRORS = (
    LLMTransportError,
    LLMResponseError,
    EndpointBusyError,
    GenerationIncompleteError,
    TimeoutError,
    ConnectionError,
    OSError,
    RuntimeError,
)


class CheckerProvisioningError(RuntimeError):
    """A multiple-answer problem has no certified input-aware checker."""


class RunPipeline:
    MAX_VALIDATOR_REPLACEMENT_ROUNDS = 2

    def __init__(self, solution_generator: SolutionGenerator, case_generator: CaseGenerator,
                 judge: Judge, checker: Checker, oracle: OracleSource | None = None,
                 validator_override: Path | None = None,
                 progress: ConsoleProgress | None = None, batch_size: int = 8,
                 judge_workers: int = 1, compile_workers: int = 1,
                 input_repair_attempts: int = 2,
                 mutant_replacement_rounds: int = 4,
                 mutant_replacement_oversampling: float = 1.5,
                 mutant_witness_repair_rounds: int = 2,
                 mutant_witness_candidates: int = 2,
                 min_iterations: int = 2,
                 min_total_cases: int = 1,
                 top_up_rounds: int = 2,
                 critical_coverage_target: float = 1.0,
                 normal_coverage_target: float = 0.9,
                 stall_rounds_to_stop: int = 2,
                 holdout_fraction: float = 0.2,
                 minimum_verified_mutants: int = 3, store: RunStore | None = None,
                 auto_checker: bool = False, auto_sandbox: bool = False,
                 fixed_case_quota: bool = False, early_stop: bool = True,
                 metadata_limits: dict | None = None,
                 prefetch_baseline: bool = False):
        if not 1 <= batch_size <= 32:
            raise ValueError("batch_size must be 1..32")
        if not 1 <= judge_workers <= 32:
            raise ValueError("judge_workers must be 1..32")
        if not 1 <= compile_workers <= 8:
            raise ValueError("compile_workers must be 1..8")
        if not 0 <= input_repair_attempts <= 2:
            raise ValueError("input_repair_attempts must be 0..2")
        if not 0 <= mutant_replacement_rounds <= 4:
            raise ValueError("mutant_replacement_rounds must be 0..4")
        if not 1.0 <= mutant_replacement_oversampling <= 3.0:
            raise ValueError("mutant_replacement_oversampling must be between 1 and 3")
        if not 0 <= mutant_witness_repair_rounds <= 2:
            raise ValueError("mutant_witness_repair_rounds must be 0..2")
        if not 1 <= mutant_witness_candidates <= 2:
            raise ValueError("mutant_witness_candidates must be 1..2")
        if not 1 <= min_iterations <= 3:
            raise ValueError("min_iterations must be 1..3")
        if min_total_cases < 1:
            raise ValueError("min_total_cases must be >= 1")
        if not 0 <= top_up_rounds <= 4:
            raise ValueError("top_up_rounds must be 0..4")
        if not 0 <= critical_coverage_target <= 1 or not 0 <= normal_coverage_target <= 1:
            raise ValueError("coverage targets must be between 0 and 1")
        if stall_rounds_to_stop < 1:
            raise ValueError("stall_rounds_to_stop must be >= 1")
        if not 0 <= holdout_fraction < 1:
            raise ValueError("holdout_fraction must be in [0, 1)")
        if minimum_verified_mutants < 1:
            raise ValueError("minimum_verified_mutants must be >= 1")
        self.store = store or default_run_store()
        self.solution_generator, self.case_generator = solution_generator, case_generator
        self.judge, self.checker, self.oracle = judge, checker, oracle
        self.validator_override = validator_override
        self.progress = progress
        self.batch_size = batch_size
        self.judge_workers = judge_workers
        self.compile_workers = compile_workers
        self.input_repair_attempts = input_repair_attempts
        self.mutant_replacement_rounds = mutant_replacement_rounds
        self.mutant_replacement_oversampling = mutant_replacement_oversampling
        self.mutant_witness_repair_rounds = mutant_witness_repair_rounds
        self.mutant_witness_candidates = mutant_witness_candidates
        self.min_iterations = min_iterations
        self.min_total_cases = min_total_cases
        self.top_up_rounds = top_up_rounds
        self.fixed_case_quota = fixed_case_quota
        self.early_stop = early_stop
        # Speculatively request the spec-only baseline cases while the
        # reference/mutant pools are built. Needs >=2 concurrent LLM slots.
        self.prefetch_baseline = prefetch_baseline
        self.critical_coverage_target = critical_coverage_target
        self.normal_coverage_target = normal_coverage_target
        self.stall_rounds_to_stop = stall_rounds_to_stop
        self.holdout_fraction = holdout_fraction
        self.minimum_verified_mutants = minimum_verified_mutants
        self.auto_checker = auto_checker
        self.auto_sandbox = auto_sandbox
        self.metadata_limits = metadata_limits
        self.base_cases_per_round = getattr(case_generator, "cases_per_round", 10)
        self.output_checker_certification: dict | None = None
        if self.base_cases_per_round < 1:
            raise ValueError("case generator base quota must be >= 1")
        self.execution = ExecutionService(judge, checker, progress, batch_size,
                                          judge_workers, compile_workers)
        self.references = ReferenceCertification(self.execution, checker)
        self.mutants = MutantCertification(self.execution, self.references, checker)

    def _apply_test_model_specs(self, test_model: dict) -> None:
        if self.metadata_limits:
            test_model["sandbox"].update({
                "time_limit_seconds": self.metadata_limits["time_limit_seconds"],
                "memory_limit_mb": self.metadata_limits["memory_limit_mb"],
                "reasoning": "Explicit problem metadata",
            })
        if self.auto_checker:
            spec = test_model["checker"]
            if spec.get("multiple_valid_answers") or spec.get("kind") == "PYTHON_SCRIPT":
                if not self.checker.input_aware:
                    raise CheckerProvisioningError(
                        "The generated test model requires an audited problem-local "
                        "checker, but checker provisioning did not produce one."
                    )
            elif self.checker.input_aware:
                # A certified problem-local checker (generated from the statement or
                # restored on resume) already validates against the input; a
                # single-answer test model must not downgrade it to token equality.
                self._log(
                    f"Giữ checker {self.checker.kind} đã chứng nhận; bỏ qua "
                    f"checker {spec.get('kind', 'TOKEN')} từ test model"
                )
            else:
                kind = spec.get("kind", "TOKEN")
                if kind == "TOKEN" and not spec.get("case_sensitive", True):
                    kind = "CASE_INSENSITIVE_TOKEN"
                profile = {"kind": kind}
                if kind == "FLOAT":
                    profile["epsilon"] = spec.get("epsilon") or 1e-6
                checker = checker_from_profile(profile)
                self._set_checker(checker)
                self._log(f"Áp dụng checker từ test model: {checker.profile()}")
        if self.auto_sandbox:
            configure = getattr(self.judge, "apply_sandbox_spec", None)
            if configure is not None:
                configure(test_model["sandbox"])
                spec = test_model["sandbox"]
                self._log(
                    "Áp dụng sandbox từ test model: "
                    f"time={spec['time_limit_seconds']}s, memory={spec['memory_limit_mb']}MB"
                )

    def _set_checker(self, checker: Checker) -> None:
        self.checker = checker
        self.execution.checker = checker
        self.references.checker = checker
        self.mutants.checker = checker

    @staticmethod
    def _checker_source(value: object) -> str:
        if not isinstance(value, str):
            raise CheckerProvisioningError("LLM checker_python must be a string")
        source = value.strip()
        if source.startswith("```"):
            source = source.split("\n", 1)[1] if "\n" in source else ""
            if source.rstrip().endswith("```"):
                source = source.rstrip()[:-3].rstrip()
        return strip_unused_imports(source + "\n")

    def _ensure_output_checker(
        self,
        statement: str,
        test_model: dict,
        official_samples: list[tuple[str, str]],
        output: Path,
    ) -> None:
        spec = test_model.get("checker", {})
        requires_special = (
            requires_input_aware_checker(statement)
            or spec.get("multiple_valid_answers") is True
            or spec.get("kind") == "PYTHON_SCRIPT"
        )
        if not requires_special or self.checker.input_aware:
            return
        generated_dir = output / "generated"
        generated_dir.mkdir(parents=True, exist_ok=True)
        certification_path = generated_dir / "checker-certification.json"
        if not official_samples:
            raise CheckerProvisioningError(
                "Cannot certify an input-aware special checker without official "
                "samples"
            )
        rejection_feedback: list[dict] = []
        last_reason = "unknown checker certification failure"
        for attempt in range(1, 4):
            with self._waiting(
                f"LLM sinh input-aware output checker (lần {attempt}/3)",
                component="generation.output_checker",
            ):
                try:
                    candidate = self.case_generator.generate_output_checker(
                        statement, test_model, official_samples,
                        rejection_feedback=rejection_feedback,
                    )
                except NotImplementedError as error:
                    raise CheckerProvisioningError(str(error)) from error
            requires_expected_output = (
                candidate.get("requires_expected_output")
                if isinstance(candidate, dict) else None
            )
            if not isinstance(requires_expected_output, bool):
                last_reason = (
                    "LLM checker requires requires_expected_output as a boolean"
                )
                rejection_feedback.append({
                    "attempt": attempt, "stage": "contract",
                    "reason": last_reason,
                })
                self.store.write_json(certification_path, {
                    "status": "retrying" if attempt < 3 else "rejected",
                    "attempts": rejection_feedback,
                })
                continue
            try:
                source = self._checker_source(
                    candidate.get("checker_python")
                    if isinstance(candidate, dict) else None
                )
                if requires_expected_output and not accepts_reads_expected(source):
                    # Declaring the reference output as needed but never reading it
                    # is a harmless over-declaration; the stricter contract (no
                    # expected) is what the source actually implements.
                    requires_expected_output = False
                validate_generated_checker_source(
                    source, allow_expected=requires_expected_output
                )
            except (CheckerProvisioningError, GeneratedCheckerSafetyError) as error:
                last_reason = str(error)
                rejection_feedback.append({
                    "attempt": attempt, "stage": "static_safety",
                    "reason": last_reason,
                })
                self.store.write_json(certification_path, {
                    "status": "retrying" if attempt < 3 else "rejected",
                    "attempts": rejection_feedback,
                })
                continue

            checker_path = generated_dir / "output_checker.py"
            self.store.write_text(checker_path, source, encoding="utf-8")
            checker = checker_from_profile({
                "kind": "GENERATED_PYTHON_SCRIPT",
                "script": str(checker_path.resolve()),
                "function": "accepts",
                "timeout_seconds": 2.0,
                "requires_expected_output": requires_expected_output,
            })
            probes = []
            failures: list[str] = []
            accepted = True
            for index, (input_text, expected) in enumerate(official_samples, 1):
                checker_expected = (
                    expected if requires_expected_output else None
                )
                official_ok = checker.accepts_case(
                    expected, checker_expected, input_text
                )
                deterministic_ok = checker.accepts_case(
                    expected, checker_expected, input_text
                )
                # Judges ignore trailing whitespace; a checker that does not would
                # reject correct oracle outputs ending in a blank line.
                padded_ok = checker.accepts_case(
                    expected.rstrip() + "\n\n", checker_expected, input_text
                )
                invalid_outputs = [
                    "__invalid_output__\n",
                    expected.rstrip() + "\n__extra_invalid_token__\n",
                ]
                rejected_invalid = [
                    not checker.accepts_case(value, checker_expected, input_text)
                    for value in invalid_outputs
                ]
                row_ok = (official_ok and deterministic_ok and padded_ok
                          and all(rejected_invalid))
                accepted = accepted and row_ok
                # Say exactly which probe failed so the next attempt can fix it;
                # a bare "failed probes" made the model repeat the same mistake.
                if not official_ok:
                    failures.append(
                        f"sample {index}: rejected the official output, which is a "
                        "valid answer"
                    )
                elif not deterministic_ok:
                    failures.append(f"sample {index}: verdict changed on a repeated call")
                elif not padded_ok:
                    failures.append(
                        f"sample {index}: rejected the official output followed by a "
                        "trailing blank line; ignore trailing whitespace"
                    )
                for value, rejected in zip(invalid_outputs, rejected_invalid, strict=True):
                    if not rejected:
                        failures.append(
                            f"sample {index}: accepted invalid output {value!r}; "
                            "read actual to the end and reject unknown or extra tokens"
                        )
                probes.append({
                    "sample": index,
                    "official_output_accepted": official_ok,
                    "deterministic_repeat_accepted": deterministic_ok,
                    "trailing_whitespace_accepted": padded_ok,
                    "invalid_outputs_rejected": rejected_invalid,
                    "passed": row_ok,
                })
            certification = {
                "status": "accepted" if accepted else "rejected",
                "trust": "generated_unreviewed",
                "attempt": attempt,
                "checker": checker.profile(),
                "requires_expected_output": requires_expected_output,
                "reasoning": candidate.get("reasoning", ""),
                "probes": probes,
                "rejected_attempts": rejection_feedback,
            }
            self.store.write_json(certification_path, certification)
            if accepted:
                self._set_checker(checker)
                self.output_checker_certification = certification
                self._log(
                    "Áp dụng checker do LLM sinh, đã qua static safety và "
                    "sample probes "
                    f"(requires_expected_output={requires_expected_output}, "
                    "trust=generated_unreviewed)"
                )
                return
            last_reason = (
                "generated checker failed official/negative probes: "
                + "; ".join(failures[:4])
            )
            rejection_feedback.append({
                "attempt": attempt, "stage": "sample_probes",
                "reason": last_reason, "probes": probes,
            })
        raise CheckerProvisioningError(
            f"Could not certify an LLM-generated output checker after 3 attempts: "
            f"{last_reason}. Inspect {certification_path}"
        )

    def _start_baseline_prefetch(self, statement: str, test_model: dict):
        """Start the iteration-0 baseline request early, keyed by its bounds.

        The baseline prompt depends only on the statement, test model and the
        accepted-case bounds. The bounds also depend on the development mutant
        count, which is unknown until the mutant pool is built, so it is
        guessed as ``minimum_verified_mutants``. RefinementRunner uses the
        result only when the real bounds match; otherwise it discards it and
        issues the normal request, so behavior is never changed, only timing.
        """
        if not self.prefetch_baseline or self.case_generator is None:
            return None
        from concurrent.futures import ThreadPoolExecutor
        from ..policies import dynamic_case_bounds

        uncovered = len(coverage_summary(test_model, [])["uncovered_critical"])
        if self.fixed_case_quota:
            bounds = (self.base_cases_per_round, self.base_cases_per_round)
        else:
            bounds = dynamic_case_bounds(
                self.base_cases_per_round, self.minimum_verified_mutants, None,
                uncovered_critical=uncovered,
            )
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="baseline-prefetch")
        future = executor.submit(
            self.case_generator.generate_baseline,
            statement, test_model, 0, bounds[0], bounds[1],
        )
        executor.shutdown(wait=False)
        self._log(f"Sinh trước baseline song song (quota {bounds[0]}–{bounds[1]})")
        return bounds, future

    def _restore_generated_checker(self, output: Path) -> bool:
        checker_path = output / "generated" / "output_checker.py"
        certification_path = output / "generated" / "checker-certification.json"
        if not checker_path.is_file() or not certification_path.is_file():
            return False
        try:
            certification = self.store.read_json(certification_path)
            if certification.get("status") != "accepted":
                return False
            requires_expected_output = certification.get(
                "requires_expected_output", False
            )
            if not isinstance(requires_expected_output, bool):
                return False
            checker = checker_from_profile({
                "kind": "GENERATED_PYTHON_SCRIPT",
                "script": str(checker_path.resolve()),
                "function": "accepts",
                "timeout_seconds": 2.0,
                "requires_expected_output": requires_expected_output,
            })
        except (OSError, TypeError, ValueError):
            return False
        self._set_checker(checker)
        self.output_checker_certification = certification
        return True

    @property
    def _execution_log(self):
        return self.execution._execution_log

    @_execution_log.setter
    def _execution_log(self, value):
        self.execution._execution_log = value


    def _log(self, *args, **kwargs):
        return self.execution._log(*args, **kwargs)

    def _waiting(self, *args, **kwargs):
        return self.execution._waiting(*args, **kwargs)

    def _latency(self, *args, **kwargs):
        return self.execution._latency(*args, **kwargs)

    def _latency_report(self, *args, **kwargs):
        return self.execution._latency_report(*args, **kwargs)


    def _compile_pool(self, *args, **kwargs):
        return self.execution._compile_pool(*args, **kwargs)

    def _audit_validator_semantics(
        self,
        validator: Solution,
        probes: object,
        generated: Path,
        round_number: int,
    ) -> list[dict]:
        valid_probes = [
            probe for probe in (probes if isinstance(probes, list) else [])
            if isinstance(probe, dict)
            and isinstance(probe.get("input"), str)
            and isinstance(probe.get("rule"), str)
            and isinstance(probe.get("expected_valid"), bool)
        ]
        if not valid_probes:
            return []
        jobs = [
            (
                f"validator-semantic-r{round_number:02d}-probe-{index:03d}",
                probe["input"],
            )
            for index, probe in enumerate(valid_probes, 1)
        ]
        results = self.execution._execute_many(
            validator, jobs, purpose="validator.semantic_probe"
        )
        audit = [
            {
                "case_id": result.case_id,
                "rule": probe["rule"],
                "expected_valid": probe["expected_valid"],
                "verdict": result.verdict,
                "matched_expectation": (
                    result.verdict == "PASS"
                    if probe["expected_valid"]
                    else result.verdict == "RE"
                ),
                "stderr": result.stderr,
            }
            for probe, result in zip(valid_probes, results)
        ]
        self.store.write_json(
            generated / f"validator-semantic-audit-{round_number:02d}.json",
            audit,
        )
        self.store.write_json(generated / "validator-semantic-audit.json", audit)
        return audit

    @staticmethod
    def _validator_audit_error(audit: list[dict]) -> str | None:
        mismatches = [row for row in audit if not row["matched_expectation"]]
        if not mismatches:
            return None
        details = "; ".join(
            f"{row['rule']} (expected "
            f"{'PASS' if row['expected_valid'] else 'RE'}, "
            f"got {row['verdict']})"
            for row in mismatches[:3]
        )
        return "Generated validator mismatched semantic probes: " + details

    def _recover_validator(
        self,
        statement: str,
        test_model: dict,
        generated: Path,
        validator: Solution,
        compile_results: dict[str, Result],
        official_samples: list[tuple[str, str]],
    ) -> tuple[Solution, dict[str, Result]]:
        generation_path = generated / "generation.json"
        if self.validator_override is not None or not generation_path.is_file():
            return validator, compile_results

        generation = self.store.read_json(generation_path)
        probes = generation.get("validator_semantic_probes", [])
        if not isinstance(probes, list):
            probes = []
        probes = [*probes, *[
            {
                "input": input_text,
                "rule": f"official sample {index} must be accepted",
                "expected_valid": True,
            }
            for index, (input_text, _expected) in enumerate(official_samples, 1)
        ]]
        audit = self._audit_validator_semantics(
            validator, probes, generated, round_number=0
        )
        error = self._validator_audit_error(audit)
        if error is None:
            return validator, compile_results

        for round_number in range(1, self.MAX_VALIDATOR_REPLACEMENT_ROUNDS + 1):
            self._log(
                f"Validator semantic audit lỗi; sinh bản thay thế "
                f"{round_number}/{self.MAX_VALIDATOR_REPLACEMENT_ROUNDS}"
            )
            try:
                source = self.store.read_text(
                    validator.source, encoding="utf-8", errors="replace"
                )
            except OSError:
                source = ""
            replacement = self.solution_generator.regenerate_validator(
                statement,
                test_model,
                generated,
                {"validator_python": source, "audit": audit, "error": error},
                round_number,
            )
            if replacement is None:
                continue
            validator = replacement
            compiled = self._compile_pool(
                [validator], f"Biên dịch validator thay thế vòng {round_number}"
            )[validator.id]
            compile_results[validator.id] = compiled
            if compiled.verdict != "PASS":
                audit = [{
                    "rule": "replacement validator must compile",
                    "expected_valid": True,
                    "verdict": compiled.verdict,
                    "matched_expectation": False,
                    "stderr": compiled.stderr,
                }]
                error = (
                    "Generated replacement validator did not compile: "
                    + compiled.stderr
                )
            else:
                generation = self.store.read_json(generation_path)
                replacement_probes = generation.get(
                    "validator_semantic_probes", []
                )
                if not isinstance(replacement_probes, list):
                    replacement_probes = []
                replacement_probes = [*replacement_probes, *[
                    {
                        "input": input_text,
                        "rule": f"official sample {index} must be accepted",
                        "expected_valid": True,
                    }
                    for index, (input_text, _expected) in enumerate(
                        official_samples, 1
                    )
                ]]
                audit = self._audit_validator_semantics(
                    validator,
                    replacement_probes,
                    generated,
                    round_number=round_number,
                )
                error = self._validator_audit_error(audit)
            self.store.write_json(
                generated / (
                    f"validator-replacement-{round_number:02d}-certification.json"
                ),
                {
                    "solution_id": validator.id,
                    "compile_verdict": compiled.verdict,
                    "audit": audit,
                    "accepted": error is None,
                    "error": error,
                },
            )
            if error is None:
                self._log(f"Validator thay thế {validator.id} đã được chứng nhận")
                return validator, compile_results
        raise RuntimeError(error)


    def _run_input_generator(self, directory: Path, gen_id: str, source: str,
                             seeds: list[int]) -> list[tuple[str | None, str]]:
        """GEN-Base: compile one generator program and run it once per seed."""
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{gen_id}.py"
        path.write_text(source, encoding="utf-8")
        generator = Solution(gen_id, "input_generator", "Python", path, dialect="Python3")
        compiled = self._compile_pool([generator], f"Biên dịch generator {gen_id}")
        if compiled[generator.id].verdict != "PASS":
            return [(None, compiled[generator.id].stderr)] * len(seeds)
        results = self._execute_many(
            generator, [(f"{gen_id}-seed-{seed}", f"{seed}\n") for seed in seeds],
            purpose="testcase.input_generator")
        return [(r.actual if r.verdict == "PASS" else None, r.stderr) for r in results]

    def _execute_many(self, *args, **kwargs):
        """Compatibility hook for existing execution-contract callers."""
        return self.execution._execute_many(*args, **kwargs)

    def _judge_pool(self, *args, **kwargs):
        """Compatibility hook for existing concurrency-contract callers."""
        return self.execution._judge_pool(*args, **kwargs)

    def _reference_consensus(self, *args, **kwargs):
        return self.references._reference_consensus(*args, **kwargs)

    def _reference_consensus_many(self, *args, **kwargs):
        return self.references._reference_consensus_many(*args, **kwargs)


    def _append_oracle(self, result, problem_id, output, cases, oracle_limit):
        return ExternalEvaluator(self.oracle, self.execution).evaluate(
            result, problem_id, output, cases, oracle_limit)


    def resume_oracle(self, problem_id: str, output: Path, oracle_limit: int,
                      statement: str | None = None) -> dict:
        self._restore_generated_checker(output)
        if statement is not None:
            model_path = output / "test-model.json"
            raw_model = self.store.read_json(model_path) if model_path.is_file() else {}
            model = normalize_test_model(raw_model)
            model["sandbox"].update(_statement_sandbox_limits(statement))
            self._apply_test_model_specs(model)
        return ResumeRun(self.store, self.execution,
                         ExternalEvaluator(self.oracle, self.execution)).run(
                             problem_id, output, oracle_limit)

    @staticmethod
    def _degradation_reason(stage: str, error: BaseException) -> dict:
        return {
            "stage": stage,
            "error_type": type(error).__name__,
            "message": str(error),
        }

    def _write_cases_and_lock(self, output: Path, cases: list[Case]) -> dict:
        tests_dir = output / "tests"
        tests_dir.mkdir(parents=True, exist_ok=True)
        for case in cases:
            self.store.write_text(
                tests_dir / f"{case.id}.in", case.input, encoding="utf-8"
            )
            expected_path = tests_dir / f"{case.id}.out"
            if case.expected is None:
                if expected_path.is_file():
                    expected_path.unlink()
            else:
                self.store.write_text(
                    expected_path, case.expected, encoding="utf-8"
                )
        locked_suite = suite_lock(cases)
        self.store.write_json(output / "test-suite.lock.json", locked_suite)
        return locked_suite

    def _append_oracle_safely(
        self, result: dict, problem_id: str, output: Path,
        cases: list[Case], oracle_limit: int,
    ) -> None:
        result["oracle_status"] = "running"
        try:
            self._append_oracle(result, problem_id, output, cases, oracle_limit)
        except (RuntimeError, ValueError, TimeoutError, OSError,
                ConnectionError) as error:
            result["oracle_status"] = "failed"
            result["quality_status"] = "degraded"
            result.setdefault("degradation_reasons", []).append(
                self._degradation_reason("oracle", error)
            )
            self._log(
                f"Oracle lỗi; vẫn giữ test suite đã khóa: "
                f"{type(error).__name__}: {error}"
            )
        else:
            result["oracle_status"] = "completed"

    def _degraded_from_official_samples(
        self, problem_id: str, statement: str, output: Path,
        official_samples: list[tuple[str, str]], error: BaseException,
        *, use_oracle: bool, oracle_limit: int, generation_started: float,
    ) -> dict:
        cases = [
            Case(
                f"{problem_id}_official_{index:03d}",
                input_text.rstrip("\n") + "\n",
                (
                    expected.rstrip("\n") + "\n"
                    if self.checker.requires_expected_output else None
                ),
                "official-sample",
                0,
            )
            for index, (input_text, expected) in enumerate(official_samples, 1)
        ]
        locked_suite = self._write_cases_and_lock(output, cases)
        model_path = output / "test-model.json"
        try:
            test_model = normalize_test_model(
                self.store.read_json(model_path) if model_path.is_file() else {}
            )
        except (OSError, TypeError, ValueError):
            test_model = normalize_test_model({})
        checker_unavailable = isinstance(error, CheckerProvisioningError)
        reason = self._degradation_reason(
            "checker_provisioning" if checker_unavailable else "generation", error
        )
        stop_criteria = {
            "met": False,
            "reason": "generation_failed_official_samples_preserved",
        }
        result = {
            "problem_id": problem_id,
            "iterations_used": 0,
            "quality_status": "degraded",
            "degradation_reasons": [reason],
            "oracle_status": "not_requested",
            "llm_metrics": metrics([], {}, "candidate_ac", "candidate_wa"),
            "llm_holdout_metrics": metrics([], {}, "candidate_ac", "candidate_wa"),
            "cases": [case_record(case) for case in cases],
            "quarantined": [],
            "llm_verdicts": {},
            "llm_holdout_verdicts": {},
            "test_model": test_model,
            "coverage": coverage_summary(test_model, cases),
            "stop_reason": "degraded_official_samples",
            "stop_criteria": stop_criteria,
            "mutant_certification": {
                "stage_status": "skipped_due_to_degraded_generation",
                "requested_wrong_candidates": 0,
                "validated_wrong_candidates": 0,
                "strict_sample_preserving_verified": 0,
                "official_sample_fallback_used": [],
                "holdout_mutants": [],
            },
            "candidate_contexts": {},
            "test_suite_lock": locked_suite,
            "experiment_protocol": {
                "baseline_generation_pool": "statement and test model only",
                "test_generation_pool": "official samples only after generation failure",
                "external_evaluation_pool": "CodeNet oracle",
                "oracle_used_for_generation_or_refinement": False,
                "llm_execution_log": "executions-llm.jsonl",
                "oracle_execution_log": "oracle/executions.jsonl",
                "degraded_fallback": "official samples copied verbatim and suite locked",
            },
            "latency": {"log": "latency.jsonl", "summary": self._latency_report()},
        }
        if checker_unavailable:
            result["output_checker"] = {
                "status": "uncertified",
                "trust": "none",
                "reason": str(error),
            }
        elapsed = time.monotonic() - generation_started
        result["generation_latency"] = {
            "elapsed_seconds": round(elapsed, 3),
            "target_seconds": 180,
            "target_met": elapsed <= 180,
            "scope": "startup through locked degraded official-sample suite",
            "quality_criteria_met": False,
        }
        self.store.write_json(output / "report.json", result)
        self.store.checkpoint(
            output / "checkpoint.json",
            RunCheckpoint(1, "suite_locked", problem_id, tuple(cases), result),
        )
        if use_oracle and not checker_unavailable:
            self._append_oracle_safely(
                result, problem_id, output, cases, oracle_limit
            )
        elif use_oracle:
            result["oracle_status"] = "skipped_uncertified_checker"
        self.store.write_json(output / "report.json", result)
        self._log(
            f"Degraded: trả {len(cases)} official testcase; "
            f"báo cáo={output / 'report.json'}"
        )
        return result

    def run(self, problem_id: str, statement: str, output: Path, *,
            iterations: int = 3, oracle_limit: int = 100, use_oracle: bool = False,
            started_at: float | None = None) -> dict:
        generation_started = time.monotonic() if started_at is None else started_at
        try:
            return self._run_primary(
                problem_id, statement, output, iterations=iterations,
                oracle_limit=oracle_limit, use_oracle=use_oracle,
                started_at=generation_started,
            )
        except DEGRADABLE_PIPELINE_ERRORS as error:
            official_samples = samples(statement)
            if not official_samples:
                raise
            output.mkdir(parents=True, exist_ok=True)
            self._execution_log = output / "executions-llm.jsonl"
            self._log(
                f"Pipeline generation lỗi; chuyển sang official-sample degraded: "
                f"{type(error).__name__}: {error}"
            )
            return self._degraded_from_official_samples(
                problem_id, statement, output, official_samples, error,
                use_oracle=use_oracle, oracle_limit=oracle_limit,
                generation_started=generation_started,
            )

    def _run_primary(self, problem_id: str, statement: str, output: Path, *,
            iterations: int = 3, oracle_limit: int = 100, use_oracle: bool = False,
            started_at: float | None = None) -> dict:
        generation_started = time.monotonic() if started_at is None else started_at
        if not 1 <= iterations <= 3:
            raise ValueError("iterations must be 1..3")
        output.mkdir(parents=True, exist_ok=True)
        self._execution_log = output / "executions-llm.jsonl"
        official_samples = samples(statement)
        if _has_sample_section(statement) and not official_samples:
            raise RuntimeError(
                "Statement contains a sample/example section, but no complete "
                "input/output pair could be parsed. Refusing to certify references "
                "without official sample checks."
            )
        test_model_path = output / "test-model.json"
        test_model = None
        if test_model_path.is_file():
            try:
                cached_test_model = normalize_test_model(
                    self.store.read_json(test_model_path)
                )
            except (OSError, TypeError, ValueError):
                cached_test_model = None
            if (cached_test_model is not None
                    and cached_test_model.get("coverage_obligations")):
                test_model = cached_test_model
                self._log("Tái sử dụng test model đã checkpoint")
        if test_model is None:
            with self._waiting(
                "LLM xây test model độc lập từ đề bài",
                component="generation.test_model",
            ):
                test_model = normalize_test_model(
                    self.case_generator.build_test_model(statement)
                )
            self.store.write_json(test_model_path, test_model)
        self._ensure_output_checker(statement, test_model, official_samples, output)
        self._apply_test_model_specs(test_model)
        if requires_input_aware_checker(statement) and not self.checker.input_aware:
            raise CheckerProvisioningError(
                "Problem statement appears to allow multiple valid outputs, but "
                f"checker {self.checker.kind} compares against one expected output. "
                "Configure an input-aware special checker in checker.json."
            )
        self._log(
            "Test model: "
            f"{len(test_model['coverage_obligations'])} coverage obligations"
        )
        generated = output / "generated"
        with self._waiting(
            "LLM sinh code AC tuần tự và validator độc lập",
            component="generation.solutions",
        ):
            candidates = self.solution_generator.generate_with_model(statement, test_model, generated)
        self._log(f"Đã sinh {len(candidates)} lời giải ứng viên")
        validator = Solution("validator", "validator", "Python",
                             self.validator_override or generated / "validator.py")
        to_compile = [validator, *candidates]
        all_compiles = self._compile_pool(to_compile, "Biên dịch ứng viên")
        if all_compiles[validator.id].verdict != "PASS":
            raise RuntimeError(f"Generated validator did not compile: {all_compiles[validator.id].stderr}")
        validator, all_compiles = self._recover_validator(
            statement, test_model, generated, validator, all_compiles,
            official_samples,
        )
        if callable(getattr(self.case_generator, "attach_runner", None)):
            # GEN-Base: input-generator programs run in the validator sandbox.
            self.case_generator.attach_runner(
                lambda gen_id, source, seeds: self._run_input_generator(
                    generated / "input-generators", gen_id, source, seeds))
        baseline_prefetch = self._start_baseline_prefetch(statement, test_model)
        reference_pool = ReferencePoolBuilder(
            self.solution_generator, self.execution, self.references, self.store
        ).build(statement, generated, candidates, all_compiles, official_samples)
        candidates, correct, all_compiles = (
            reference_pool.candidates, reference_pool.correct, reference_pool.compiles)

        pool = MutantPoolBuilder(
            self.solution_generator, self.execution, self.mutants,
            MutantPoolPolicy(self.mutant_replacement_rounds, self.mutant_replacement_oversampling,
                             self.mutant_witness_repair_rounds, self.mutant_witness_candidates,
                             self.minimum_verified_mutants, self.holdout_fraction), store=self.store
        ).build(statement, generated, candidates, validator, correct, all_compiles, official_samples)
        candidates = pool.candidates
        candidate_ac = pool.candidate_ac
        development_wrong = pool.development_wrong
        certification_records = pool.certification_records
        certification_summary = pool.certification_summary
        all_compiles = pool.compiles

        refinement = RefinementRunner(
            self.case_generator, self.execution, self.references, self.checker,
            RefinementPolicy(self.base_cases_per_round, self.input_repair_attempts,
                             self.top_up_rounds, self.critical_coverage_target,
                             self.normal_coverage_target, self.min_iterations,
                             self.min_total_cases, self.stall_rounds_to_stop,
                             fixed_case_quota=self.fixed_case_quota,
                             early_stop=self.early_stop), store=self.store,
            baseline_prefetch=baseline_prefetch,
        ).run(problem_id, statement, output, iterations, test_model, validator, correct,
              candidates, candidate_ac, development_wrong, all_compiles, official_samples,
              certification_records, certification_summary)
        cases = refinement.cases
        snapshot = refinement.snapshot
        locked_suite = self._write_cases_and_lock(output, cases)
        holdout = HoldoutEvaluator(self.execution).evaluate(
            pool, cases, refinement.latest, locked_suite, output)
        result = build_report(
            problem_id, refinement, pool, test_model, locked_suite, holdout.metrics,
            holdout.verdicts, judge_workers=self.judge_workers,
            compile_workers=self.compile_workers, batch_size=self.batch_size,
            latency_summary=self._latency_report())
        if self.output_checker_certification is not None:
            result["output_checker"] = self.output_checker_certification
        elapsed = time.monotonic() - generation_started
        result["generation_latency"] = {
            "elapsed_seconds": round(elapsed, 3),
            "target_seconds": 180,
            "target_met": elapsed <= 180,
            "scope": "startup through certified suite and holdout; excludes optional external oracle",
            "quality_criteria_met": snapshot["stop_criteria"]["met"],
        }
        self._latency("generation.total", generation_started,
                      target_seconds=180, target_met=elapsed <= 180)
        self.store.write_json(output / "report.json", result)
        self.store.checkpoint(output / "checkpoint.json",
                              RunCheckpoint(1, "suite_locked", problem_id, tuple(cases), result))
        if use_oracle:
            self._append_oracle_safely(
                result, problem_id, output, cases, oracle_limit
            )
        self.store.write_json(output / "report.json", result)
        self._log(f"Đã ghi báo cáo: {output / 'report.json'}")
        return result
