"""Persistence port for Current Chat aggregates."""

from __future__ import annotations

from typing import Protocol

from ..entities import Chat


class ChatRepository(Protocol):
    def add(self, chat: Chat) -> None: ...

    def get(self, chat_id: str) -> Chat | None: ...

    def list_recent(self, limit: int) -> list[Chat]: ...

    def replace(self, chat: Chat) -> None: ...
