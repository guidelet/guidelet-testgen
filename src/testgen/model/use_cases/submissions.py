"""Submission creation and state transitions with a server-side suite gate."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import uuid

from ..entities import (
    Submission,
    SubmissionCaseResult,
    SubmissionStatus,
    SubmissionVerdict,
)
from ..repositories import ChatRepository, SubmissionRepository, TestSuiteRepository


class SuiteNotReadyForSubmissionError(RuntimeError):
    pass


class SubmissionNotFoundError(LookupError):
    pass


class SubmissionService:
    def __init__(
        self,
        chats: ChatRepository,
        suites: TestSuiteRepository,
        submissions: SubmissionRepository,
    ):
        self.chats = chats
        self.suites = suites
        self.submissions = submissions

    def create(
        self,
        *,
        chat_id: str,
        language: str,
        source: str,
        source_path: str,
        submission_id: str | None = None,
    ) -> Submission:
        if not language or len(language) > 30 or not language.isalnum():
            raise ValueError("invalid runtime ID")
        if not source.strip() or len(source) > 1_000_000:
            raise ValueError("source must contain 1..1000000 characters")
        chat = self.chats.get(chat_id)
        if chat is None or not chat.submission_enabled or not chat.active_suite_id:
            raise SuiteNotReadyForSubmissionError("SUITE_NOT_READY")
        suite = self.suites.get_suite(chat.active_suite_id)
        if suite is None or suite.problem_version_id != chat.problem_version.id:
            raise SuiteNotReadyForSubmissionError("SUITE_NOT_READY")
        now = datetime.now(timezone.utc)
        submission = Submission(
            id=submission_id or f"sub_{uuid.uuid4().hex}",
            chat_id=chat.id,
            suite_id=suite.id,
            language=language,
            source_path=source_path,
            source_sha256=hashlib.sha256(source.encode("utf-8")).hexdigest(),
            status=SubmissionStatus.QUEUED,
            verdict=None,
            passed_cases=0,
            total_cases=suite.case_count,
            error=None,
            created_at=now,
            started_at=None,
            finished_at=None,
        )
        self.submissions.add_submission(submission)
        return submission

    def start(self, submission_id: str) -> Submission:
        submission = self.get(submission_id)
        if submission.status != SubmissionStatus.QUEUED:
            return submission
        updated = replace(
            submission,
            status=SubmissionStatus.RUNNING,
            started_at=datetime.now(timezone.utc),
        )
        self.submissions.replace_submission(updated)
        return updated

    def record_case(self, submission_id: str, result: SubmissionCaseResult) -> Submission:
        submission = self.get(submission_id)
        if submission.status != SubmissionStatus.RUNNING:
            raise ValueError("submission is not running")
        if result.ordinal != len(submission.results) + 1 or result.ordinal > submission.total_cases:
            raise ValueError("testcase result is out of order")
        results = (*submission.results, result)
        updated = replace(
            submission,
            results=results,
            passed_cases=sum(item.verdict == SubmissionVerdict.AC for item in results),
        )
        self.submissions.replace_submission(updated)
        return updated

    def complete(
        self,
        submission_id: str,
        *,
        verdict: SubmissionVerdict,
        results: list[SubmissionCaseResult],
        error: str | None = None,
    ) -> Submission:
        submission = self.get(submission_id)
        updated = replace(
            submission,
            status=SubmissionStatus.COMPLETED,
            verdict=verdict,
            passed_cases=sum(result.verdict == SubmissionVerdict.AC for result in results),
            error=error,
            finished_at=datetime.now(timezone.utc),
            results=tuple(results),
        )
        self.submissions.replace_submission(updated)
        return updated

    def get(self, submission_id: str) -> Submission:
        submission = self.submissions.get_submission(submission_id)
        if submission is None:
            raise SubmissionNotFoundError(submission_id)
        return submission
