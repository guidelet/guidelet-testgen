"""Repository ports owned by the product model."""

from testgen.model.repositories.chats import ChatRepository
from testgen.model.repositories.conversations import ConversationRepository, StatementComposer
from testgen.model.repositories.generation import GenerationJobRepository, ProgressEventPort
from testgen.model.repositories.submissions import SubmissionRepository
from testgen.model.repositories.suites import TestSuiteRepository

__all__ = [
    "ChatRepository",
    "ConversationRepository",
    "StatementComposer",
    "GenerationJobRepository",
    "ProgressEventPort",
    "TestSuiteRepository",
    "SubmissionRepository",
]
