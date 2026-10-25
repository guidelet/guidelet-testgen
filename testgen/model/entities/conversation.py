"""Conversation records and AI-produced statement artifacts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class ChatRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


@dataclass(frozen=True, slots=True)
class ChatMessage:
    id: str
    chat_id: str
    role: ChatRole
    content: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class StatementDraft:
    problem_id: str
    title: str
    statement: str
    assistant_message: str
