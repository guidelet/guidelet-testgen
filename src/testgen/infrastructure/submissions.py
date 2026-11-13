"""Asynchronous, sandboxed execution of user submissions against locked suites."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from testgen.checker import checker_from_profile
from testgen.domain import Case, Judge, Solution
from testgen.infrastructure.file_run_store import FileRunStore
from testgen.infrastructure.judges.docker_judge import DockerJudge
from testgen.model.entities import (
    Submission,
    SubmissionCaseResult,
    SubmissionVerdict,
)
from testgen.model.repositories import TestSuiteRepository
from testgen.model.use_cases import SubmissionService
from testgen.runtime import RuntimeCatalog
from testgen.suite import suite_lock

LOG = logging.getLogger(__name__)


class SubmissionManager:
    def __init__(
        self,
        root: Path,
        service: SubmissionService,
        suites: TestSuiteRepository,
        *,
        max_workers: int = 1,
        judge_factory: Callable[[Path], Judge] | None = None,
    ):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.service = service
        self.suites = suites
        self.store = FileRunStore()
        self.catalog = RuntimeCatalog()
        self.max_workers = max_workers
        self.languages = {
            r.id: r for r in self.catalog.runtimes if not self.catalog.images[r.image].get("oracle_only", False)
        }
        self.judge_factory = judge_factory or (lambda path: DockerJudge(path))
        self.executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="testgen-submit")

    def submit(self, *, chat_id: str, language: str, source: str) -> Submission:
        if language not in self.languages:
            raise ValueError("unsupported language")
        submission_id = f"sub_{uuid.uuid4().hex}"
        submission_dir = self.root / submission_id
        submission_dir.mkdir(parents=True)
        extension = self.languages[language].extension
        source_path = submission_dir / f"main{extension}"
        submission = self.service.create(
            chat_id=chat_id,
            language=language,
            source=source,
            source_path=str(source_path),
            submission_id=submission_id,
        )
        self.store.write_text(source_path, source, encoding="utf-8")
        self.executor.submit(self._run, submission.id)
        return submission

    def _run(self, submission_id: str) -> None:
        submission = self.service.start(submission_id)
        try:
            suite = self.suites.get_suite(submission.suite_id)
            if suite is None:
                raise RuntimeError("pinned test suite no longer exists")
            artifact_root, report, cases = self._verified_cases(suite)

            runtime = self.languages[submission.language]
            solution = Solution(
                submission.id,
                "user_submission",
                runtime.language,
                Path(submission.source_path),
                dialect=runtime.dialects[0],
            )
            judge = self.judge_factory(self.root / submission.id / "sandbox")
            limits = report.get("resource_limits") or report.get("test_model", {}).get("sandbox")
            if isinstance(limits, dict) and {"time_limit_seconds", "memory_limit_mb"} <= limits.keys():
                configure = getattr(judge, "apply_sandbox_spec", None)
                if configure is not None:
                    configure(limits)
            compile_result = judge.compile(solution)
            if compile_result.verdict != "PASS":
                verdict = self._verdict(compile_result.verdict)
                self.service.complete(
                    submission.id,
                    verdict=verdict,
                    results=[],
                    error=compile_result.stderr or None,
                )
                return

            checker = self._checker(artifact_root, report)
            results: list[SubmissionCaseResult] = []
            for ordinal, input_text, expected in cases:
                execution = judge.execute_many(
                    solution,
                    [(f"case-{ordinal}", input_text)],
                )
                if len(execution) != 1:
                    raise RuntimeError("judge returned an incomplete testcase result set")
                result = execution[0]
                if result.verdict != "PASS":
                    verdict = self._verdict(result.verdict)
                else:
                    verdict = (
                        SubmissionVerdict.AC
                        if checker.accepts_case(result.actual, expected, input_text)
                        else SubmissionVerdict.WA
                    )
                case_result = SubmissionCaseResult(ordinal, verdict)
                results.append(case_result)
                self.service.record_case(submission.id, case_result)
            overall = next(
                (result.verdict for result in results if result.verdict != SubmissionVerdict.AC),
                SubmissionVerdict.AC,
            )
            self.service.complete(submission.id, verdict=overall, results=results)
        except Exception as error:
            LOG.exception("submission id=%s judge failed", submission.id)
            self.service.complete(
                submission.id,
                verdict=SubmissionVerdict.INFRA,
                results=list(self.service.get(submission.id).results),
                error=f"{type(error).__name__}: {error}",
            )

    def _verified_cases(self, suite) -> tuple[Path, dict, list[tuple[int, str, str | None]]]:
        """Read a published suite and fail closed unless it still matches its lock."""
        artifact_root = Path(suite.artifact_path).resolve()
        report_path = artifact_root / "report.json"
        report = self.store.read_json(report_path)
        lock = report.get("test_suite_lock", {})
        if lock.get("sha256") != suite.suite_sha256:
            raise RuntimeError("test suite hash changed after publication")
        raw_cases = report.get("cases")
        if not isinstance(raw_cases, list) or len(raw_cases) != suite.case_count:
            raise RuntimeError("published testcase count changed")
        cases = []
        for index, case in enumerate(raw_cases, 1):
            if not isinstance(case, dict) or not isinstance(case.get("input"), str):
                raise RuntimeError(f"invalid testcase {index}")
            expected = case.get("expected")
            if expected is not None and not isinstance(expected, str):
                raise RuntimeError(f"invalid expected output {index}")
            cases.append((index, case["input"], expected))
        recalculated_lock = suite_lock(
            [
                Case(
                    str(raw_cases[index - 1].get("id", f"case-{index}")),
                    input_text,
                    expected,
                    str(raw_cases[index - 1].get("family", "published")),
                    int(raw_cases[index - 1].get("iteration", 0)),
                )
                for index, input_text, expected in cases
            ]
        )
        if recalculated_lock["sha256"] != suite.suite_sha256:
            raise RuntimeError("testcase content no longer matches suite lock")

        return artifact_root, report, cases

    def export_suite(self, suite) -> dict:
        """Hidden testcases and limits of a verified suite, for a trusted judge platform."""
        artifact_root, report, cases = self._verified_cases(suite)
        certification = report.get("output_checker")
        if isinstance(certification, dict) and certification.get("status") == "accepted":
            raise ValueError("suite uses a generated output checker that external judges cannot run")
        if any(expected is None for _, _, expected in cases):
            raise ValueError("suite has testcases without an expected output")
        limits = report.get("resource_limits") or report.get("test_model", {}).get("sandbox") or {}
        time_limit = limits.get("time_limit_seconds") if isinstance(limits, dict) else None
        memory_limit = limits.get("memory_limit_mb") if isinstance(limits, dict) else None
        return {
            "suite_id": suite.id,
            "suite_sha256": suite.suite_sha256,
            "quality_label": suite.quality_label,
            "time_limit_ms": round(float(time_limit) * 1000) if time_limit else 1000,
            "memory_limit_mb": int(memory_limit) if memory_limit else 256,
            "checker_type": "TOKEN",
            "cases": [
                {"ordinal": ordinal, "input": input_text, "expected": expected}
                for ordinal, input_text, expected in cases
            ],
        }

    @staticmethod
    def _verdict(raw: str) -> SubmissionVerdict:
        return {
            "CE": SubmissionVerdict.CE,
            "WA": SubmissionVerdict.WA,
            "RE": SubmissionVerdict.RE,
            "TLE": SubmissionVerdict.TLE,
            "MLE": SubmissionVerdict.MLE,
            "INFRA": SubmissionVerdict.INFRA,
        }.get(raw, SubmissionVerdict.INFRA)

    def _checker(self, artifact_root: Path, report: dict):
        certification = report.get("output_checker")
        checker_path = artifact_root / "generated" / "output_checker.py"
        if isinstance(certification, dict) and certification.get("status") == "accepted":
            requires_expected = certification.get("requires_expected_output")
            if not isinstance(requires_expected, bool) or not checker_path.is_file():
                raise RuntimeError("published generated checker is incomplete")
            return checker_from_profile(
                {
                    "kind": "GENERATED_PYTHON_SCRIPT",
                    "script": str(checker_path.resolve()),
                    "function": "accepts",
                    "timeout_seconds": 2.0,
                    "requires_expected_output": requires_expected,
                }
            )
        return checker_from_profile({"kind": "TOKEN"})

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
