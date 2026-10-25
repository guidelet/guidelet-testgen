"""Read-only product controller for the active certified suite."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException

from ...model.use_cases import SuitePublicationService, TestSuiteNotFoundError
from ..schemas import TestSuiteResponse


def create_suite_router(
    suites: SuitePublicationService,
    authenticate: Callable[[], None],
) -> APIRouter:
    router = APIRouter(
        prefix="/v1/chats",
        tags=["suites"],
        dependencies=[Depends(authenticate)],
    )

    @router.get("/{chat_id}/suite", response_model=TestSuiteResponse)
    def get_chat_suite(chat_id: str) -> TestSuiteResponse:
        try:
            suite = suites.for_chat(chat_id)
        except TestSuiteNotFoundError:
            raise HTTPException(status_code=404, detail="test suite not found") from None
        return TestSuiteResponse.from_entity(suite)

    return router
