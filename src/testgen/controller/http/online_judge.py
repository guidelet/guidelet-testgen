"""Authenticated service-to-service judging, independent of chat generation."""

import tempfile
from collections.abc import Callable
from pathlib import Path
from threading import BoundedSemaphore
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from testgen.api.judge_operations import IdempotencyConflict, JudgeOperationManager
from testgen.model.online_judge import OnlineJudgePort


# Generated stress tests reach several MB (e.g. 2e5 lines), so the limits allow them.
MAX_CASE_CHARS = 16 * 1024 * 1024
MAX_REQUEST_TEST_BYTES = 64 * 1024 * 1024


class JudgeCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)
    input_text: str = Field(max_length=MAX_CASE_CHARS)
    expected_output: str = Field(max_length=MAX_CASE_CHARS)


class JudgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["ONLINE_JUDGE"]
    language: str = Field(min_length=1, max_length=30)
    source: str = Field(min_length=1, max_length=65536)
    timeLimitMs: int = Field(default=2000, ge=50, le=60000)
    memoryLimitMb: int = Field(default=256, ge=32, le=4096)
    checkerType: Literal["TOKEN", "EXACT", "CASE_INSENSITIVE_TOKEN"] = "TOKEN"
    tests: list[JudgeCase] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def bounded_unique_tests(self):
        if len({case.id for case in self.tests}) != len(self.tests):
            raise ValueError("testcase IDs must be unique")
        size = sum(len(c.input_text.encode()) + len(c.expected_output.encode()) for c in self.tests)
        if size > MAX_REQUEST_TEST_BYTES or len(self.source.encode()) > 65536:
            raise ValueError("submission exceeds size limit")
        return self


class JudgeOperationResponse(BaseModel):
    operation_id: str
    request_hash: str
    status: Literal["queued", "running", "completed", "failed", "canceled"]
    created_at: float
    started_at: float | None
    finished_at: float | None
    cancel_requested: bool
    result: dict | None
    error: str | None
    progress: list[dict] = []


def create_online_judge_router(
    service: OnlineJudgePort,
    authenticate: Callable,
    operations: JudgeOperationManager | None = None,
) -> APIRouter:
    router = APIRouter(prefix="/v1/judge", tags=["online-judge"], dependencies=[Depends(authenticate)])
    if operations is None:
        operations = JudgeOperationManager(Path(tempfile.mkdtemp(prefix="judge-api-")) / "operations.db", service)
    slots = BoundedSemaphore(1)

    @router.get("/languages")
    def languages() -> list[dict]:
        return service.languages()

    @router.post("/evaluate")
    def evaluate(body: JudgeRequest) -> dict:
        if body.language not in {row["id"] for row in service.languages()}:
            raise HTTPException(422, "unsupported language")
        if not slots.acquire(blocking=False):
            raise HTTPException(503, "judge is busy; retry later", headers={"Retry-After": "2"})
        try:
            return service.judge(body.model_dump())
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        except (OSError, RuntimeError) as error:
            raise HTTPException(503, f"judge infrastructure unavailable: {error}") from error
        finally:
            slots.release()

    @router.post(
        "/operations",
        status_code=202,
        response_model=JudgeOperationResponse,
        responses={409: {"description": "Idempotency key reused with a different request"}},
    )
    def create_operation(
        body: JudgeRequest,
        response: Response,
        idempotency_key: str | None = Header(default=None, min_length=1, max_length=200),
    ) -> dict:
        """Persist evaluation before executing; poll Location after a disconnect."""
        if body.language not in {row["id"] for row in service.languages()}:
            raise HTTPException(422, "unsupported language")
        try:
            record = operations.submit(body.model_dump(mode="json"), idempotency_key)
        except IdempotencyConflict:
            raise HTTPException(409, "idempotency key already belongs to a different request") from None
        response.headers["Location"] = f"/v1/judge/operations/{record['operation_id']}"
        return record

    @router.get("/operations/{operation_id}", response_model=JudgeOperationResponse)
    def get_operation(operation_id: str) -> dict:
        """Read persisted status and terminal result using the operation ID."""
        try:
            return operations.get(operation_id)
        except KeyError:
            raise HTTPException(404, "operation not found") from None

    @router.delete("/operations/{operation_id}", response_model=JudgeOperationResponse)
    def cancel_operation(operation_id: str) -> dict:
        """Cancel queued work or request cancellation after the active judge phase."""
        try:
            return operations.cancel(operation_id)
        except KeyError:
            raise HTTPException(404, "operation not found") from None

    return router
