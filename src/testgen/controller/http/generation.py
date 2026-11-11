"""HTTP and SSE controller for durable product generation jobs."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from testgen.controller.schemas import (
    CreateGenerationJobRequest,
    GenerationJobResponse,
    ProgressEventResponse,
)
from testgen.model.entities import Chat
from testgen.model.use_cases import (
    ChatNotFoundError,
    ChatService,
    GenerationJobNotFoundError,
    GenerationProgressService,
)


def format_sse_event(event) -> str:
    payload = ProgressEventResponse.from_entity(event).model_dump_json()
    return f"id: {event.sequence}\nevent: {event.type.value}\ndata: {payload}\n\n"


def create_generation_router(
    progress: GenerationProgressService,
    chats: ChatService,
    authenticate: Callable[[], None],
    start_generation: Callable[[Chat, object], str],
    cancel_generation: Callable[[str], object],
) -> APIRouter:
    router = APIRouter(
        prefix="/v1",
        tags=["generation"],
        dependencies=[Depends(authenticate)],
    )

    @router.post(
        "/chats/{chat_id}/generation-jobs",
        response_model=GenerationJobResponse,
        status_code=status.HTTP_202_ACCEPTED,
    )
    def create_generation_job(
        chat_id: str,
        body: CreateGenerationJobRequest,
    ) -> GenerationJobResponse:
        try:
            chat = chats.get(chat_id)
        except ChatNotFoundError:
            raise HTTPException(status_code=404, detail="chat not found") from None
        if chat.deleted_at:
            raise HTTPException(status_code=409, detail="deleted chat cannot generate testcases")
        if chat.generation_job_id:
            try:
                existing = progress.get(chat.generation_job_id)
            except GenerationJobNotFoundError:
                existing = None
            if existing is not None and not existing.terminal:
                raise HTTPException(status_code=409, detail="generation already active")
        job_id = start_generation(chat, body.options)
        return GenerationJobResponse.from_entity(progress.get(job_id))

    @router.get(
        "/generation-jobs/{job_id}",
        response_model=GenerationJobResponse,
    )
    def get_generation_job(job_id: str) -> GenerationJobResponse:
        try:
            job = progress.get(job_id)
            if not job.chat_id:
                raise GenerationJobNotFoundError(job_id)
            chats.get(job.chat_id)
            return GenerationJobResponse.from_entity(job)
        except (GenerationJobNotFoundError, ChatNotFoundError):
            raise HTTPException(status_code=404, detail="generation job not found") from None

    @router.get("/generation-jobs/{job_id}/events")
    def generation_events(
        job_id: str,
        request: Request,
        last_event_id: int = Header(default=0, alias="Last-Event-ID", ge=0),
    ) -> StreamingResponse:
        try:
            job = progress.get(job_id)
            if not job.chat_id:
                raise GenerationJobNotFoundError(job_id)
            chats.get(job.chat_id)
        except (GenerationJobNotFoundError, ChatNotFoundError):
            raise HTTPException(status_code=404, detail="generation job not found") from None

        async def stream():
            cursor = last_event_id
            idle_ticks = 0
            while True:
                events = progress.events(job_id, cursor)
                for event in events:
                    cursor = event.sequence
                    idle_ticks = 0
                    yield format_sse_event(event)
                job = progress.get(job_id)
                if job.terminal:
                    return
                if await request.is_disconnected():
                    return
                idle_ticks += 1
                if idle_ticks >= 150:
                    idle_ticks = 0
                    yield ": keep-alive\n\n"
                await asyncio.sleep(0.1)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @router.delete(
        "/generation-jobs/{job_id}",
        response_model=GenerationJobResponse,
        status_code=status.HTTP_202_ACCEPTED,
    )
    def cancel_generation_job(job_id: str) -> GenerationJobResponse:
        try:
            job = progress.get(job_id)
            if not job.chat_id:
                raise GenerationJobNotFoundError(job_id)
            chats.get(job.chat_id)
        except (GenerationJobNotFoundError, ChatNotFoundError):
            raise HTTPException(status_code=404, detail="generation job not found") from None
        if not job.terminal:
            try:
                cancel_generation(job_id)
            except KeyError:
                raise HTTPException(status_code=404, detail="generation job not found") from None
        return GenerationJobResponse.from_entity(progress.get(job_id))

    return router
