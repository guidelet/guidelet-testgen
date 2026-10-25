"""Use cases for monotonic, typed testcase-generation progress."""

from __future__ import annotations

from datetime import datetime, timezone

from ..entities import (
    ChatStatus,
    GenerationJob,
    GenerationJobStatus,
    ProgressEvent,
    ProgressEventType,
)
from ..repositories import GenerationJobRepository
from .chats import ChatService


class GenerationJobNotFoundError(LookupError):
    pass


class GenerationProgressService:
    """Record lifecycle changes without depending on subprocesses or HTTP."""

    def __init__(
        self,
        repository: GenerationJobRepository,
        chats: ChatService | None = None,
    ):
        self.repository = repository
        self.chats = chats

    def queued(
        self,
        job_id: str,
        *,
        chat_id: str | None,
        problem_version_id: str | None,
        total_units: int,
    ) -> GenerationJob:
        now = datetime.now(timezone.utc)
        job = GenerationJob(
            id=job_id,
            chat_id=chat_id,
            problem_version_id=problem_version_id,
            status=GenerationJobStatus.QUEUED,
            stage="queued",
            completed_units=0,
            total_units=max(1, total_units),
            percent=0,
            created_at=now,
            started_at=None,
            finished_at=None,
            error=None,
        )
        event = ProgressEvent(
            job_id=job_id,
            sequence=1,
            type=ProgressEventType.JOB_QUEUED,
            stage="queued",
            completed_units=0,
            total_units=job.total_units,
            percent=0,
            message="Testcase generation queued",
            timestamp=now,
        )
        self.repository.add_job(job, event)
        if chat_id and self.chats:
            self.chats.attach_generation_job(chat_id, job_id)
        return job

    def started(self, job_id: str) -> ProgressEvent | None:
        job = self.get(job_id)
        event = self._record(
            job,
            event_type=ProgressEventType.JOB_STARTED,
            status=GenerationJobStatus.RUNNING,
            stage="pipeline_startup",
            completed_units=job.completed_units,
            total_units=job.total_units,
            percent=max(job.percent, 1),
            message="Testcase generation started",
            chat_status=ChatStatus.GENERATING,
        )
        return event

    def stage(
        self,
        job_id: str,
        *,
        stage: str,
        percent: int,
        message: str,
        completed: bool = False,
        failed: bool = False,
    ) -> ProgressEvent | None:
        job = self.get(job_id)
        return self._record(
            job,
            event_type=(
                ProgressEventType.STAGE_FAILED
                if failed else (
                    ProgressEventType.STAGE_COMPLETED
                    if completed else ProgressEventType.STAGE_STARTED
                )
            ),
            status=GenerationJobStatus.RUNNING,
            stage=stage,
            completed_units=job.completed_units,
            total_units=job.total_units,
            percent=percent,
            message=message,
        )

    def task_completed(self, job_id: str, *, completed_units: int, message: str) -> ProgressEvent | None:
        job = self.get(job_id)
        bounded_completed = min(max(completed_units, 0), job.total_units)
        percent = min(95, max(job.percent, round(95 * bounded_completed / job.total_units)))
        return self._record(
            job,
            event_type=ProgressEventType.STAGE_COMPLETED,
            status=GenerationJobStatus.RUNNING,
            stage="problem_completed",
            completed_units=bounded_completed,
            total_units=job.total_units,
            percent=percent,
            message=message,
        )

    def finished(
        self,
        job_id: str,
        status: GenerationJobStatus,
        *,
        message: str,
        error: str | None = None,
    ) -> ProgressEvent | None:
        if status not in {
            GenerationJobStatus.SUCCEEDED,
            GenerationJobStatus.FAILED,
            GenerationJobStatus.CANCELED,
        }:
            raise ValueError("finished status must be terminal")
        job = self.get(job_id)
        event_type = {
            GenerationJobStatus.SUCCEEDED: ProgressEventType.JOB_SUCCEEDED,
            GenerationJobStatus.FAILED: ProgressEventType.JOB_FAILED,
            GenerationJobStatus.CANCELED: ProgressEventType.JOB_CANCELED,
        }[status]
        chat_status = {
            GenerationJobStatus.SUCCEEDED: ChatStatus.CERTIFYING,
            GenerationJobStatus.FAILED: ChatStatus.FAILED,
            GenerationJobStatus.CANCELED: ChatStatus.CANCELED,
        }[status]
        event = self._record(
            job,
            event_type=event_type,
            status=status,
            stage=status.value,
            completed_units=(job.total_units if status == GenerationJobStatus.SUCCEEDED else job.completed_units),
            total_units=job.total_units,
            percent=(100 if status == GenerationJobStatus.SUCCEEDED else job.percent),
            message=message,
            error=error,
            chat_status=chat_status,
        )
        return event

    def get(self, job_id: str) -> GenerationJob:
        job = self.repository.get_job(job_id)
        if job is None:
            raise GenerationJobNotFoundError(job_id)
        return job

    def events(self, job_id: str, after_sequence: int = 0) -> list[ProgressEvent]:
        self.get(job_id)
        if after_sequence < 0:
            raise ValueError("after_sequence must be non-negative")
        return self.repository.list_events(job_id, after_sequence)

    def _record(
        self,
        job: GenerationJob,
        *,
        event_type: ProgressEventType,
        status: GenerationJobStatus,
        stage: str,
        completed_units: int,
        total_units: int,
        percent: int,
        message: str,
        error: str | None = None,
        chat_status: ChatStatus | None = None,
    ) -> ProgressEvent | None:
        return self.repository.record_transition(
            job.id,
            event_type=event_type,
            status=status.value,
            stage=stage,
            completed_units=completed_units,
            total_units=total_units,
            percent=max(job.percent, min(100, max(0, percent))),
            message=message,
            error=error,
            chat_status=chat_status.value if chat_status else None,
        )
