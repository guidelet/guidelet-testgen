"""Immutable product entities."""

from testgen.model.entities.chat import Chat, ChatStatus, ProblemVersion
from testgen.model.entities.conversation import ChatMessage, ChatRole, StatementDraft
from testgen.model.entities.generation import (
    TERMINAL_JOB_STATUSES,
    GenerationJob,
    GenerationJobStatus,
    ProgressEvent,
    ProgressEventType,
)
from testgen.model.entities.submission import (
    Submission,
    SubmissionCaseResult,
    SubmissionStatus,
    SubmissionVerdict,
)
from testgen.model.entities.suite import TestSuite, TestSuiteStatus

__all__ = [
    "Chat",
    "ChatStatus",
    "ProblemVersion",
    "ChatMessage",
    "ChatRole",
    "StatementDraft",
    "GenerationJob",
    "GenerationJobStatus",
    "ProgressEvent",
    "ProgressEventType",
    "TERMINAL_JOB_STATUSES",
    "TestSuite",
    "TestSuiteStatus",
    "Submission",
    "SubmissionCaseResult",
    "SubmissionStatus",
    "SubmissionVerdict",
]
