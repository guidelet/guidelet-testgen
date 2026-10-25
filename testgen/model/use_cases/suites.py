"""Publish and retrieve immutable test suites after evidence validation."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from ..entities import TestSuite, TestSuiteStatus
from ..policies import validate_suite_report
from ..repositories import TestSuiteRepository


class TestSuiteNotFoundError(LookupError):
    pass


class SuitePublicationService:
    def __init__(self, repository: TestSuiteRepository):
        self.repository = repository

    def publish(
        self,
        *,
        chat_id: str,
        problem_version_id: str,
        generation_job_id: str,
        report: dict,
        artifact_path: str,
        minimum_cases: int,
    ) -> TestSuite:
        quality, case_count, suite_sha256 = validate_suite_report(
            report, minimum_cases=minimum_cases,
        )
        suite = TestSuite(
            id=f"ste_{uuid.uuid4().hex}",
            problem_version_id=problem_version_id,
            generation_job_id=generation_job_id,
            status=(
                TestSuiteStatus.READY
                if quality == "qualified" else TestSuiteStatus.DEGRADED_READY
            ),
            case_count=case_count,
            quality_label=quality,
            suite_sha256=suite_sha256,
            artifact_path=artifact_path,
            created_at=datetime.now(timezone.utc),
        )
        self.repository.publish_suite(chat_id, suite)
        return suite

    def for_chat(self, chat_id: str) -> TestSuite:
        suite = self.repository.get_chat_suite(chat_id)
        if suite is None:
            raise TestSuiteNotFoundError(chat_id)
        return suite
