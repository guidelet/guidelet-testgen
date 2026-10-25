"""Strict public request/response models for the testcase API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..model.policies import normalize_statement


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProblemSubmission(StrictModel):
    problem_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    statement: str = Field(min_length=80, max_length=2_000_000)

    @field_validator("statement")
    @classmethod
    def statement_must_have_io(cls, value: str) -> str:
        return normalize_statement(value)


class GenerationOptions(StrictModel):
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


class CreateJobRequest(StrictModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "example": {
                "problem_id": "sum-001",
                "statement": (
                    "# Sum\n\n## Input\nTwo integers a and b.\n\n"
                    "## Output\nPrint a+b.\n\n## Sample Input\n```text\n1 2\n```\n\n"
                    "## Sample Output\n```text\n3\n```"
                ),
                "options": {"model": "ollama", "judge": "local", "oracle": False},
            }
        },
    )
    problem_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    statement: str = Field(min_length=80, max_length=2_000_000)
    options: GenerationOptions = Field(default_factory=GenerationOptions)

    @field_validator("statement")
    @classmethod
    def validate_statement(cls, value: str) -> str:
        return ProblemSubmission(problem_id="validation", statement=value).statement

    def as_batch(self) -> "CreateBatchRequest":
        return CreateBatchRequest(
            problems=[ProblemSubmission(problem_id=self.problem_id, statement=self.statement)],
            options=self.options,
        )


class CreateBatchRequest(StrictModel):
    problems: list[ProblemSubmission] = Field(min_length=1, max_length=100)
    options: GenerationOptions = Field(default_factory=GenerationOptions)

    @model_validator(mode="after")
    def unique_problem_ids_and_valid_oracle(self) -> "CreateBatchRequest":
        ids = [problem.problem_id for problem in self.problems]
        if len(ids) != len(set(ids)):
            raise ValueError("problem_id must be unique within a job")
        if self.options.oracle:
            invalid = [
                value for value in ids
                if len(value) != 6 or not value.startswith("p") or not value[1:].isdigit()
            ]
            if invalid:
                raise ValueError(
                    "oracle=true requires CodeNet-style pNNNNN IDs"
                )
        return self


class TaskStatus(StrictModel):
    problem_id: str
    status: Literal["queued", "running", "succeeded", "failed", "canceled"]
    exit_code: int | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    report_available: bool = False
    error: str | None = None


class JobStatus(StrictModel):
    job_id: str
    status: Literal["queued", "running", "succeeded", "failed", "canceled"]
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    total: int
    completed: int
    succeeded: int
    failed: int
    canceled: int
    current_problem: str | None = None
    tasks: list[TaskStatus]
    links: dict[str, str]
