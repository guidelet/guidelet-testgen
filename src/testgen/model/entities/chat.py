"""Current Chat and immutable problem-statement versions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class ChatStatus(StrEnum):
    STATEMENT_READY = "statement_ready"
    GENERATION_QUEUED = "generation_queued"
    GENERATING = "generating"
    CERTIFYING = "certifying"
    READY = "ready"
    DEGRADED_READY = "degraded_ready"
    FAILED = "failed"
    CANCELED = "canceled"


@dataclass(frozen=True, slots=True)
class ProblemVersion:
    id: str
    problem_id: str
    statement: str
    statement_sha256: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Chat:
    id: str
    title: str
    status: ChatStatus
    problem_version: ProblemVersion
    generation_job_id: str | None
    active_suite_id: str | None
    created_at: datetime
    updated_at: datetime
    owner_id: str = "legacy"
    archived_at: datetime | None = None
    deleted_at: datetime | None = None

    @property
    def submission_enabled(self) -> bool:
        return self.deleted_at is None and bool(self.active_suite_id)

    @property
    def submission_block_reason(self) -> str | None:
        if self.submission_enabled:
            return None
        if self.status == ChatStatus.FAILED:
            return "TESTCASE_GENERATION_FAILED"
        if self.status == ChatStatus.CANCELED:
            return "TESTCASE_GENERATION_CANCELED"
        return "SUITE_NOT_READY"
