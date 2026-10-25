"""Durable background-generation state exposed to the product UI."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class GenerationJobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELED = "canceled"


TERMINAL_JOB_STATUSES = {
    GenerationJobStatus.SUCCEEDED,
    GenerationJobStatus.FAILED,
    GenerationJobStatus.CANCELED,
}


class ProgressEventType(StrEnum):
    JOB_QUEUED = "job_queued"
    JOB_STARTED = "job_started"
    STAGE_STARTED = "stage_started"
    STAGE_COMPLETED = "stage_completed"
    STAGE_FAILED = "stage_failed"
    JOB_SUCCEEDED = "job_succeeded"
    JOB_FAILED = "job_failed"
    JOB_CANCELED = "job_canceled"


@dataclass(frozen=True, slots=True)
class GenerationJob:
    id: str
    chat_id: str | None
    problem_version_id: str | None
    status: GenerationJobStatus
    stage: str
    completed_units: int
    total_units: int
    percent: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None

    @property
    def terminal(self) -> bool:
        return self.status in TERMINAL_JOB_STATUSES


@dataclass(frozen=True, slots=True)
class ProgressEvent:
    job_id: str
    sequence: int
    type: ProgressEventType
    stage: str
    completed_units: int
    total_units: int
    percent: int
    message: str
    timestamp: datetime
