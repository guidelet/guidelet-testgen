"""Public suite metadata; hidden testcase contents never cross this boundary."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from testgen.model.entities import TestSuite


class TestSuiteResponse(BaseModel):
    id: str
    problem_version_id: str
    generation_job_id: str
    status: str
    case_count: int
    quality_label: str
    suite_sha256: str
    created_at: datetime

    @classmethod
    def from_entity(cls, suite: TestSuite) -> TestSuiteResponse:
        return cls(
            id=suite.id,
            problem_version_id=suite.problem_version_id,
            generation_job_id=suite.generation_job_id,
            status=suite.status.value,
            case_count=suite.case_count,
            quality_label=suite.quality_label,
            suite_sha256=suite.suite_sha256,
            created_at=suite.created_at,
        )
