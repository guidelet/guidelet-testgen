"""Ports used by the chat-first statement workflow."""

from __future__ import annotations

from typing import Protocol

from ..entities import ChatMessage, StatementDraft


class ConversationRepository(Protocol):
    def add_messages(self, messages: list[ChatMessage]) -> None: ...

    def list_messages(self, chat_id: str) -> list[ChatMessage]: ...


class StatementComposer(Protocol):
    def compose(self, user_message: str) -> StatementDraft: ...
