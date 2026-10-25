"""Published immutable testcase-suite metadata."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class TestSuiteStatus(StrEnum):
    READY = "ready"
    DEGRADED_READY = "degraded_ready"


@dataclass(frozen=True, slots=True)
class TestSuite:
    id: str
    problem_version_id: str
    generation_job_id: str
    status: TestSuiteStatus
    case_count: int
    quality_label: str
    suite_sha256: str
    artifact_path: str
    created_at: datetime
