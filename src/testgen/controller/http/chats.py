"""Thin HTTP controller for Current Chat resources."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse

from testgen.controller.schemas import (
    ChatDetailResponse,
    ChatMessageResponse,
    ChatResponse,
    CreateChatRequest,
    StartChatRequest,
)
from testgen.controller.schemas.chats import (
    ProblemVersionResponse,
    RenameChatRequest,
    ReviseStatementRequest,
    SendMessageRequest,
)
from testgen.model.entities import Chat
from testgen.model.use_cases import ChatNotFoundError, ChatService, ConversationService

LOG = logging.getLogger(__name__)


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

    def require_conversations() -> ConversationService:
        if conversations is None:
            raise HTTPException(status_code=503, detail="conversation service is not configured")
        return conversations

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
                start_generation(chat, body.options)
                chat = service.get(chat.id)
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from None
        return ChatResponse.from_entity(chat)

    @router.get("", response_model=list[ChatResponse])
    def list_chats(
        limit: int = Query(default=20, ge=1, le=100), archived: bool = False, deleted: bool = False
    ) -> list[ChatResponse]:
        return [
            ChatResponse.from_entity(chat) for chat in service.list_recent(limit, archived=archived, deleted=deleted)
        ]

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
            LOG.exception("statement composition failed for chat")
            raise HTTPException(
                status_code=502,
                detail=f"AI could not prepare a valid statement: {error}",
            ) from None
        if body.generate_testcases:
            if start_generation is None:
                raise HTTPException(
                    status_code=503,
                    detail="background generation is not configured",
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
            return [ChatMessageResponse.from_entity(message) for message in conversations.messages(chat_id)]
        except ChatNotFoundError:
            raise HTTPException(status_code=404, detail="chat not found") from None

    @router.post("/{chat_id}/messages", response_model=ChatMessageResponse)
    def send_message(chat_id: str, body: SendMessageRequest) -> ChatMessageResponse:
        if conversations is None:
            raise HTTPException(status_code=503, detail="conversation service is not configured")
        try:
            return ChatMessageResponse.from_entity(conversations.send(
                    chat_id, body.content, code=body.editor_code, language=body.editor_language
                )
            )
        except ChatNotFoundError:
            raise HTTPException(status_code=404, detail="chat not found") from None
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None

    @router.get("/{chat_id}/runs")
    def list_runs(chat_id: str) -> list[dict]:
        conversation_service = require_conversations()
        try:
            return conversation_service.runs(chat_id)
        except ChatNotFoundError:
            raise HTTPException(status_code=404, detail="chat not found") from None

    @router.get("/{chat_id}/runs/{run_id}")
    def get_run(chat_id: str, run_id: str) -> dict:
        conversation_service = require_conversations()
        try:
            return conversation_service.run(chat_id, run_id)
        except (ChatNotFoundError, LookupError):
            raise HTTPException(status_code=404, detail="run not found") from None

    @router.delete("/{chat_id}/runs/{run_id}")
    def cancel_run(chat_id: str, run_id: str) -> dict:
        conversation_service = require_conversations()
        try:
            return conversation_service.cancel(chat_id, run_id)
        except (ChatNotFoundError, LookupError):
            raise HTTPException(status_code=404, detail="run not found") from None

    @router.get("/{chat_id}/runs/{run_id}/events")
    def run_events(
        chat_id: str, run_id: str, request: Request, last_event_id: int = Header(default=0, alias="Last-Event-ID", ge=0)
    ) -> StreamingResponse:
        conversation_service = require_conversations()
        try:
            conversation_service.run(chat_id, run_id)
        except (ChatNotFoundError, LookupError):
            raise HTTPException(status_code=404, detail="run not found") from None

        async def stream():
            cursor = last_event_id
            while True:
                for event in conversation_service.run_events(chat_id, run_id, cursor):
                    cursor = event["id"]
                    kind = "delta" if event["status"] == "delta" else "checkpoint"
                    yield f"id: {cursor}\nevent: {kind}\ndata: {json.dumps(event)}\n\n"
                run = conversation_service.run(chat_id, run_id)
                if run["status"] in {"succeeded", "failed", "canceled"}:
                    return
                if await request.is_disconnected():
                    return
                await asyncio.sleep(0.2)

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    @router.get("/{chat_id}/runs/{run_id}/updates")
    def run_updates(chat_id: str, run_id: str, after: int = Query(default=0, ge=0)) -> dict:
        """Short polling fallback for networks that do not forward SSE."""
        conversation_service = require_conversations()
        try:
            run = conversation_service.run(chat_id, run_id)
            events = conversation_service.run_events(chat_id, run_id, after)
        except (ChatNotFoundError, LookupError):
            raise HTTPException(status_code=404, detail="run not found") from None
        return {"run": run, "events": events}

    @router.get("/{chat_id}", response_model=ChatDetailResponse)
    def get_chat(chat_id: str) -> ChatDetailResponse:
        try:
            chat = service.get(chat_id)
        except ChatNotFoundError:
            raise HTTPException(status_code=404, detail="chat not found") from None
        messages = conversations.messages(chat_id) if conversations else []
        return ChatDetailResponse.from_conversation(chat, messages)

    @router.patch("/{chat_id}", response_model=ChatResponse)
    def rename_chat(chat_id: str, body: RenameChatRequest) -> ChatResponse:
        try:
            return ChatResponse.from_entity(service.rename(chat_id, body.title))
        except ChatNotFoundError:
            raise HTTPException(status_code=404, detail="chat not found") from None
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None

    @router.post("/{chat_id}/archive", response_model=ChatResponse)
    def archive_chat(chat_id: str) -> ChatResponse:
        try:
            return ChatResponse.from_entity(service.archive(chat_id))
        except ChatNotFoundError:
            raise HTTPException(status_code=404, detail="chat not found") from None

    @router.post("/{chat_id}/unarchive", response_model=ChatResponse)
    def unarchive_chat(chat_id: str) -> ChatResponse:
        try:
            return ChatResponse.from_entity(service.archive(chat_id, False))
        except ChatNotFoundError:
            raise HTTPException(status_code=404, detail="chat not found") from None

    @router.delete("/{chat_id}", response_model=ChatResponse)
    def delete_chat(chat_id: str) -> ChatResponse:
        try:
            return ChatResponse.from_entity(service.delete(chat_id))
        except ChatNotFoundError:
            raise HTTPException(status_code=404, detail="chat not found") from None

    @router.post("/{chat_id}/restore", response_model=ChatResponse)
    def restore_chat(chat_id: str) -> ChatResponse:
        try:
            return ChatResponse.from_entity(service.restore(chat_id))
        except ChatNotFoundError:
            raise HTTPException(status_code=404, detail="chat not found") from None

    @router.post("/{chat_id}/statement-versions", response_model=ChatResponse)
    def revise_statement(chat_id: str, body: ReviseStatementRequest) -> ChatResponse:
        try:
            return ChatResponse.from_entity(service.revise_statement(chat_id, body.statement))
        except ChatNotFoundError:
            raise HTTPException(status_code=404, detail="chat not found") from None
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None

    @router.get("/{chat_id}/statement-versions", response_model=list[ProblemVersionResponse])
    def statement_versions(chat_id: str) -> list[ProblemVersionResponse]:
        try:
            versions = service.statement_versions(chat_id)
        except ChatNotFoundError:
            raise HTTPException(status_code=404, detail="chat not found") from None
        return [
            ProblemVersionResponse(
                id=item.id,
                problem_id=item.problem_id,
                statement=item.statement,
                statement_sha256=item.statement_sha256,
                created_at=item.created_at,
            )
            for item in versions
        ]

    return router
