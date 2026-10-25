"""Start a product chat from natural language rather than a statement form."""

from __future__ import annotations

from datetime import datetime, timezone
import uuid

from ..entities import Chat, ChatMessage, ChatRole
from ..repositories import ConversationRepository, StatementComposer
from .chats import ChatService


class ConversationService:
    def __init__(
        self,
        chats: ChatService,
        repository: ConversationRepository,
        composer: StatementComposer,
    ):
        self.chats = chats
        self.repository = repository
        self.composer = composer

    def start(self, user_message: str) -> tuple[Chat, list[ChatMessage]]:
        message = user_message.strip()
        if not 1 <= len(message) <= 2_000_000:
            raise ValueError("message must contain 1..2000000 characters")
        draft = self.composer.compose(message)
        chat = self.chats.create(
            problem_id=draft.problem_id,
            statement=draft.statement,
            title=draft.title,
        )
        now = datetime.now(timezone.utc)
        messages = [
            ChatMessage(
                id=f"msg_{uuid.uuid4().hex}", chat_id=chat.id,
                role=ChatRole.USER, content=message, created_at=now,
            ),
            ChatMessage(
                id=f"msg_{uuid.uuid4().hex}", chat_id=chat.id,
                role=ChatRole.ASSISTANT,
                content=draft.assistant_message.strip(), created_at=now,
            ),
        ]
        self.repository.add_messages(messages)
        return chat, messages

    def messages(self, chat_id: str) -> list[ChatMessage]:
        self.chats.get(chat_id)
        return self.repository.list_messages(chat_id)
