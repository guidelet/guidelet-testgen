"""Read-only product controller for the active certified suite."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException

from testgen.controller.schemas import TestSuiteResponse
from testgen.model.use_cases import SuitePublicationService, TestSuiteNotFoundError
from testgen.model.use_cases.chats import request_owner


def create_suite_router(
    suites: SuitePublicationService,
    authenticate: Callable[[], None],
    exporter: Callable[[object], dict] | None = None,
) -> APIRouter:
    router = APIRouter(
        prefix="/v1/chats",
        tags=["suites"],
        dependencies=[Depends(authenticate)],
    )

    @router.get("/{chat_id}/suite", response_model=TestSuiteResponse)
    def get_chat_suite(chat_id: str) -> TestSuiteResponse:
        chat = suites.repository.get(chat_id)
        if chat is None or (request_owner.get() != "legacy" and chat.owner_id != request_owner.get()):
            raise HTTPException(status_code=404, detail="test suite not found")
        try:
            suite = suites.for_chat(chat_id)
        except TestSuiteNotFoundError:
            raise HTTPException(status_code=404, detail="test suite not found") from None
        return TestSuiteResponse.from_entity(suite)

    if exporter is not None:

        @router.get("/{chat_id}/suite/export")
        def export_chat_suite(chat_id: str) -> dict:
            """Hidden tests for the trusted judge platform; product users never reach this."""
            if request_owner.get() != "legacy":
                raise HTTPException(status_code=403, detail="service access required")
            chat = suites.repository.get(chat_id)
            if chat is None:
                raise HTTPException(status_code=404, detail="test suite not found")
            try:
                suite = suites.for_chat(chat_id)
            except TestSuiteNotFoundError:
                raise HTTPException(status_code=404, detail="test suite not found") from None
            try:
                exported = exporter(suite)
            except PermissionError as error:
                raise HTTPException(status_code=403, detail=str(error)) from error
            except ValueError as error:
                raise HTTPException(status_code=409, detail=str(error)) from error
            except RuntimeError as error:
                raise HTTPException(status_code=409, detail=f"suite failed verification: {error}") from error
            return {
                "chat_id": chat.id,
                "title": chat.title,
                "statement": chat.problem_version.statement,
                "problem_version_id": chat.problem_version.id,
                **exported,
            }

    return router
