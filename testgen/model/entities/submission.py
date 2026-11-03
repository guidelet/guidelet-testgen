"""Submission aggregate pinned to one immutable test suite."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class SubmissionStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"


class SubmissionVerdict(StrEnum):
    AC = "AC"
    WA = "WA"
    CE = "CE"
    RE = "RE"
    TLE = "TLE"
    MLE = "MLE"
    INFRA = "INFRA"


@dataclass(frozen=True, slots=True)
class SubmissionCaseResult:
    ordinal: int
    verdict: SubmissionVerdict


@dataclass(frozen=True, slots=True)
class Submission:
    id: str
    chat_id: str
    suite_id: str
    language: str
    source_path: str
    source_sha256: str
    status: SubmissionStatus
    verdict: SubmissionVerdict | None
    passed_cases: int
    total_cases: int
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    results: tuple[SubmissionCaseResult, ...] = ()
