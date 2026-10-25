"""Public submission requests and verdict-only responses."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from ...model.entities import Submission


class CreateSubmissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: str = Field(min_length=1, max_length=30, pattern=r"^[a-zA-Z0-9]+$")
    source: str = Field(min_length=1, max_length=1_000_000)


class SubmissionCaseResponse(BaseModel):
    ordinal: int
    verdict: str


class SubmissionResponse(BaseModel):
    id: str
    chat_id: str
    suite_id: str
    language: str
    source_sha256: str
    status: str
    verdict: str | None
    passed_cases: int
    total_cases: int
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    results: list[SubmissionCaseResponse]

    @classmethod
    def from_entity(cls, submission: Submission) -> "SubmissionResponse":
        return cls(
            id=submission.id,
            chat_id=submission.chat_id,
            suite_id=submission.suite_id,
            language=submission.language,
            source_sha256=submission.source_sha256,
            status=submission.status.value,
            verdict=submission.verdict.value if submission.verdict else None,
            passed_cases=submission.passed_cases,
            total_cases=submission.total_cases,
            error=submission.error,
            created_at=submission.created_at,
            started_at=submission.started_at,
            finished_at=submission.finished_at,
            results=[
                SubmissionCaseResponse(ordinal=item.ordinal, verdict=item.verdict.value)
                for item in submission.results
            ],
        )
