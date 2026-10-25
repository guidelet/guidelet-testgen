"""Transport schemas for product generation jobs and progress events."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ...model.entities import GenerationJob, ProgressEvent


class ProductGenerationOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: Literal["ollama"] = "ollama"
    judge: Literal["auto", "local", "remote"] = "local"
    oracle: bool = False
    oracle_limit: int = Field(default=30, ge=1, le=100)
    iterations: int = Field(default=2, ge=1, le=3)
    ac_candidates: int = Field(default=3, ge=1, le=20)
    wa_candidates: int = Field(default=5, ge=1, le=30)
    cases_per_round: int = Field(default=10, ge=1, le=50)
    min_total_cases: int = Field(default=18, ge=1, le=200)
    top_up_rounds: int = Field(default=1, ge=0, le=4)
    batch_fail_fast: bool = False


class CreateGenerationJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    options: ProductGenerationOptions = Field(default_factory=ProductGenerationOptions)


class GenerationJobResponse(BaseModel):
    id: str
    chat_id: str | None
    problem_version_id: str | None
    status: str
    stage: str
    completed_units: int
    total_units: int
    percent: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None

    @classmethod
    def from_entity(cls, job: GenerationJob) -> "GenerationJobResponse":
        return cls(
            id=job.id,
            chat_id=job.chat_id,
            problem_version_id=job.problem_version_id,
            status=job.status.value,
            stage=job.stage,
            completed_units=job.completed_units,
            total_units=job.total_units,
            percent=job.percent,
            created_at=job.created_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
            error=job.error,
        )


class ProgressEventResponse(BaseModel):
    job_id: str
    sequence: int
    type: str
    stage: str
    completed_units: int
    total_units: int
    percent: int
    message: str
    timestamp: datetime

    @classmethod
    def from_entity(cls, event: ProgressEvent) -> "ProgressEventResponse":
        return cls(
            job_id=event.job_id,
            sequence=event.sequence,
            type=event.type.value,
            stage=event.stage,
            completed_units=event.completed_units,
            total_units=event.total_units,
            percent=event.percent,
            message=event.message,
            timestamp=event.timestamp,
        )
