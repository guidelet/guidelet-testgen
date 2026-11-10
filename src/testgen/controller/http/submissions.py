"""Thin submission controller with a backend-enforced readiness gate."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, status

from testgen.controller.schemas import CreateSubmissionRequest, SubmissionResponse
from testgen.model.entities import Submission
from testgen.model.use_cases import (
    SubmissionNotFoundError,
    SubmissionService,
    SuiteNotReadyForSubmissionError,
)
from testgen.model.use_cases.chats import request_owner


def create_submission_router(
    service: SubmissionService,
    authenticate: Callable[[], None],
    submit: Callable[..., Submission],
) -> APIRouter:
    router = APIRouter(
        prefix="/v1",
        tags=["submissions"],
        dependencies=[Depends(authenticate)],
    )

    @router.post(
        "/chats/{chat_id}/submissions",
        response_model=SubmissionResponse,
        status_code=status.HTTP_202_ACCEPTED,
    )
    def create_submission(
        chat_id: str,
        body: CreateSubmissionRequest,
    ) -> SubmissionResponse:
        chat = service.chats.get(chat_id)
        if chat is None or (request_owner.get() != "legacy" and chat.owner_id != request_owner.get()):
            raise HTTPException(status_code=404, detail="chat not found")
        try:
            submission = submit(
                chat_id=chat_id,
                language=body.language,
                source=body.source,
            )
        except SuiteNotReadyForSubmissionError:
            raise HTTPException(status_code=409, detail="SUITE_NOT_READY") from None
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        return SubmissionResponse.from_entity(submission)

    @router.get(
        "/submissions/{submission_id}",
        response_model=SubmissionResponse,
    )
    def get_submission(submission_id: str) -> SubmissionResponse:
        try:
            submission = service.get(submission_id)
            chat = service.chats.get(submission.chat_id)
            if chat is None or (request_owner.get() != "legacy" and chat.owner_id != request_owner.get()):
                raise HTTPException(status_code=404, detail="submission not found")
        except SubmissionNotFoundError:
            raise HTTPException(status_code=404, detail="submission not found") from None
        return SubmissionResponse.from_entity(submission)

    return router
