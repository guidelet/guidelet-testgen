"""Immutable product entities."""

from .chat import Chat, ChatStatus, ProblemVersion
from .conversation import ChatMessage, ChatRole, StatementDraft
from .generation import (
    GenerationJob,
    GenerationJobStatus,
    ProgressEvent,
    ProgressEventType,
    TERMINAL_JOB_STATUSES,
)
from .suite import TestSuite, TestSuiteStatus
from .submission import (
    Submission,
    SubmissionCaseResult,
    SubmissionStatus,
    SubmissionVerdict,
)

__all__ = [
    "Chat", "ChatStatus", "ProblemVersion",
    "ChatMessage", "ChatRole", "StatementDraft",
    "GenerationJob", "GenerationJobStatus", "ProgressEvent",
    "ProgressEventType", "TERMINAL_JOB_STATUSES",
    "TestSuite", "TestSuiteStatus",
    "Submission", "SubmissionCaseResult", "SubmissionStatus",
    "SubmissionVerdict",
]
