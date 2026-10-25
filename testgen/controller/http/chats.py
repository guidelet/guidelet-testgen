"""Thin HTTP controller for Current Chat resources."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ...model.use_cases import ChatNotFoundError, ChatService, ConversationService
from ...model.entities import Chat
from ..schemas import (
    ChatDetailResponse, ChatMessageResponse, ChatResponse, CreateChatRequest,
    StartChatRequest,
)


def create_chat_router(
    service: ChatService,
    authenticate: Callable[[], None],
    start_generation: Callable[[Chat, object], str] | None = None,
    conversations: ConversationService | None = None,
) -> APIRouter:
    router = APIRouter(
        prefix="/v1/chats",
        tags=["chats"],
        dependencies=[Depends(authenticate)],
    )

    @router.post("", response_model=ChatResponse, status_code=status.HTTP_201_CREATED)
    def create_chat(body: CreateChatRequest) -> ChatResponse:
        try:
            chat = service.create(
                problem_id=body.problem_id,
                statement=body.statement,
                title=body.title,
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        if body.generate_testcases:
            if start_generation is None:
                raise HTTPException(
                    status_code=503,
                    detail="background generation is not configured",
                )
            try:
                job_id = start_generation(chat, body.options)
                chat = service.get(chat.id)
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from None
        return ChatResponse.from_entity(chat)

    @router.get("", response_model=list[ChatResponse])
    def list_chats(limit: int = Query(default=20, ge=1, le=100)) -> list[ChatResponse]:
        return [ChatResponse.from_entity(chat) for chat in service.list_recent(limit)]

    @router.post(
        "/from-message",
        response_model=ChatDetailResponse,
        status_code=status.HTTP_201_CREATED,
    )
    def start_chat(body: StartChatRequest) -> ChatDetailResponse:
        if conversations is None:
            raise HTTPException(status_code=503, detail="statement composer is not configured")
        try:
            chat, messages = conversations.start(body.message)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        except Exception as error:
            raise HTTPException(
                status_code=502,
                detail=f"AI could not prepare a valid statement: {error}",
            ) from None
        if body.generate_testcases:
            if start_generation is None:
                raise HTTPException(
                    status_code=503, detail="background generation is not configured",
                )
            try:
                start_generation(chat, body.options)
                chat = service.get(chat.id)
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from None
        return ChatDetailResponse.from_conversation(chat, messages)

    @router.get("/{chat_id}/messages", response_model=list[ChatMessageResponse])
    def list_messages(chat_id: str) -> list[ChatMessageResponse]:
        if conversations is None:
            raise HTTPException(status_code=503, detail="conversation store is not configured")
        try:
            return [
                ChatMessageResponse.from_entity(message)
                for message in conversations.messages(chat_id)
            ]
        except ChatNotFoundError:
            raise HTTPException(status_code=404, detail="chat not found") from None

    @router.get("/{chat_id}", response_model=ChatDetailResponse)
    def get_chat(chat_id: str) -> ChatDetailResponse:
        try:
            chat = service.get(chat_id)
        except ChatNotFoundError:
            raise HTTPException(status_code=404, detail="chat not found") from None
        messages = conversations.messages(chat_id) if conversations else []
        return ChatDetailResponse.from_conversation(chat, messages)

    return router
