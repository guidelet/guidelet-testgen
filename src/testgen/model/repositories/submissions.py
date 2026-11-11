"""Persistence port for source submissions and public verdict metadata."""

from __future__ import annotations

from typing import Protocol

from testgen.model.entities import Submission


class SubmissionRepository(Protocol):
    def add_submission(self, submission: Submission) -> None: ...

    def replace_submission(self, submission: Submission) -> None: ...

    def get_submission(self, submission_id: str) -> Submission | None: ...
