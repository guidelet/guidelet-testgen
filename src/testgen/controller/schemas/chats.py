"""HTTP schemas for Current Chat."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from testgen.controller.schemas.generation import ProductGenerationOptions
from testgen.model.entities import Chat, ChatMessage


class CreateChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    problem_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    statement: str = Field(min_length=80, max_length=2_000_000)
    title: str | None = Field(default=None, min_length=1, max_length=160)
    generate_testcases: bool = True
    options: ProductGenerationOptions = Field(default_factory=ProductGenerationOptions)


class StartChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2_000_000)
    generate_testcases: bool = False
    options: ProductGenerationOptions = Field(default_factory=ProductGenerationOptions)


class ChatMessageResponse(BaseModel):
    id: str
    chat_id: str
    role: str
    content: str
    created_at: datetime

    @classmethod
    def from_entity(cls, message: ChatMessage) -> ChatMessageResponse:
        return cls(
            id=message.id,
            chat_id=message.chat_id,
            role=message.role.value,
            content=message.content,
            created_at=message.created_at,
        )


class ProblemVersionResponse(BaseModel):
    id: str
    problem_id: str
    statement: str
    statement_sha256: str
    created_at: datetime


class ChatResponse(BaseModel):
    id: str
    title: str
    status: str
    problem_version: ProblemVersionResponse
    generation_job_id: str | None
    active_suite_id: str | None
    submission_enabled: bool
    submission_block_reason: str | None
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None
    deleted_at: datetime | None = None

    @classmethod
    def from_entity(cls, chat: Chat) -> ChatResponse:
        return cls(
            id=chat.id,
            title=chat.title,
            status=chat.status.value,
            problem_version=ProblemVersionResponse(
                id=chat.problem_version.id,
                problem_id=chat.problem_version.problem_id,
                statement=chat.problem_version.statement,
                statement_sha256=chat.problem_version.statement_sha256,
                created_at=chat.problem_version.created_at,
            ),
            generation_job_id=chat.generation_job_id,
            active_suite_id=chat.active_suite_id,
            submission_enabled=chat.submission_enabled,
            submission_block_reason=chat.submission_block_reason,
            created_at=chat.created_at,
            updated_at=chat.updated_at,
            archived_at=chat.archived_at,
            deleted_at=chat.deleted_at,
        )


class RenameChatRequest(BaseModel):
    title: str = Field(min_length=1, max_length=160)


class ReviseStatementRequest(BaseModel):
    statement: str = Field(min_length=80, max_length=2_000_000)


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=100_000)
    # Code currently in the learner's editor; the UI states that the AI reads it.
    editor_code: str | None = Field(default=None, max_length=20_000)
    editor_language: str | None = Field(default=None, max_length=20)


class ChatDetailResponse(ChatResponse):
    messages: list[ChatMessageResponse]

    @classmethod
    def from_conversation(
        cls,
        chat: Chat,
        messages: list[ChatMessage],
    ) -> ChatDetailResponse:
        base = ChatResponse.from_entity(chat).model_dump()
        return cls(
            **base,
            messages=[ChatMessageResponse.from_entity(item) for item in messages],
        )
