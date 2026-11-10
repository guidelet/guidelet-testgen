"""Immutable product entities."""

from .chat import Chat, ChatStatus, ProblemVersion
from .conversation import ChatMessage, ChatRole, StatementDraft
from .generation import (
    TERMINAL_JOB_STATUSES,
    GenerationJob,
    GenerationJobStatus,
    ProgressEvent,
    ProgressEventType,
)
from .submission import (
    Submission,
    SubmissionCaseResult,
    SubmissionStatus,
    SubmissionVerdict,
)
from .suite import TestSuite, TestSuiteStatus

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
