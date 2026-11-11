"""Persistence port for generation snapshots and ordered progress events."""

from __future__ import annotations

from typing import Protocol

from testgen.model.entities import (
    GenerationJob,
    GenerationJobStatus,
    ProgressEvent,
    ProgressEventType,
)


class GenerationJobRepository(Protocol):
    def add_job(self, job: GenerationJob, event: ProgressEvent) -> None: ...

    def get_job(self, job_id: str) -> GenerationJob | None: ...

    def record_transition(
        self,
        job_id: str,
        *,
        event_type: ProgressEventType,
        stage: str,
        completed_units: int,
        total_units: int,
        percent: int,
        message: str,
        status: str | None = None,
        error: str | None = None,
        chat_status: str | None = None,
    ) -> ProgressEvent | None: ...

    def list_events(self, job_id: str, after_sequence: int = 0) -> list[ProgressEvent]: ...


class ProgressEventPort(Protocol):
    """Harness-facing lifecycle port; implementations own persistence and ordering."""

    def queued(
        self,
        job_id: str,
        *,
        chat_id: str | None,
        problem_version_id: str | None,
        total_units: int,
    ) -> GenerationJob: ...

    def started(self, job_id: str) -> ProgressEvent | None: ...

    def stage(
        self,
        job_id: str,
        *,
        stage: str,
        percent: int,
        message: str,
        completed: bool = False,
        failed: bool = False,
    ) -> ProgressEvent | None: ...

    def task_completed(
        self,
        job_id: str,
        *,
        completed_units: int,
        message: str,
    ) -> ProgressEvent | None: ...

    def finished(
        self,
        job_id: str,
        status: GenerationJobStatus,
        *,
        message: str,
        error: str | None = None,
    ) -> ProgressEvent | None: ...
