"""Authenticated service-to-service judging, independent of chat generation."""

import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal, Self

from anyio import Semaphore, WouldBlock, fail_after
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, ValidationError, ValidationInfo, model_validator

from testgen.api.judge_operations import IdempotencyConflict, JudgeOperationManager
from testgen.model.online_judge import OnlineJudgePort
from testgen.settings import load_sandbox_settings


class JudgeCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)
    input_text: str
    expected_output: str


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
    def bounded_unique_tests(self, info: ValidationInfo) -> Self:
        if len({case.id for case in self.tests}) != len(self.tests):
            raise ValueError("testcase IDs must be unique")
        if len(self.source.encode()) > 65536:
            raise ValueError("source exceeds size limit")
        if info.context is not None:
            if info.context["request_size"] > info.context["request_limit_bytes"]:
                raise ValueError("request exceeds size limit")
            for case in self.tests:
                if (
                    len(case.input_text.encode()) + len(case.expected_output.encode())
                    > info.context["test_limit_bytes"]
                ):
                    raise ValueError(f"testcase {case.id} exceeds size limit")
        return self


JudgeVerdict = Literal["AC", "WA", "CE", "RE", "TLE", "MLE", "OLE"]


class JudgeCaseResponse(BaseModel):
    id: str
    verdict: JudgeVerdict
    stdout: str
    stderr: str
    elapsedMs: int
    memoryKb: int | None


class JudgeEvaluationResponse(BaseModel):
    mode: Literal["ONLINE_JUDGE"]
    contractVersion: Literal["1.1"]
    verdict: JudgeVerdict
    results: list[JudgeCaseResponse]
    compileError: str | None = None


class JudgeOperationResponse(BaseModel):
    operation_id: str
    request_hash: str
    status: Literal["queued", "running", "completed", "failed", "canceled"]
    created_at: float
    started_at: float | None
    finished_at: float | None
    cancel_requested: bool
    # Persisted v1.0 operations must still be readable.
    result: JudgeEvaluationResponse | dict | None
    error: str | None


def create_online_judge_router(
    service: OnlineJudgePort,
    authenticate: Callable,
    operations: JudgeOperationManager | None = None,
    *,
    sandbox_settings: dict | None = None,
) -> APIRouter:
    """Build both judge routes using one validated set of HTTP limits."""
    settings = load_sandbox_settings() if sandbox_settings is None else sandbox_settings
    validation_limits = {key: settings[key] for key in ("request_limit_bytes", "test_limit_bytes")}
    busy_wait_seconds = settings["busy_wait_seconds"]
    router = APIRouter(prefix="/v1/judge", tags=["online-judge"], dependencies=[Depends(authenticate)])
    if operations is None:
        operations = JudgeOperationManager(Path(tempfile.mkdtemp(prefix="judge-api-")) / "operations.db", service)
    slots = Semaphore(1, max_value=1)

    async def validate_body(request: Request, body: JudgeRequest) -> JudgeRequest:
        context = {**validation_limits, "request_size": len(await request.body())}
        try:
            return JudgeRequest.model_validate(body, context=context)
        except ValidationError as error:
            detail = error.errors(include_input=False, include_context=False, include_url=False)
            raise HTTPException(422, detail) from error

    @router.get("/languages")
    def languages() -> list[dict]:
        return service.languages()

    @router.post("/evaluate", response_model=JudgeEvaluationResponse, response_model_exclude_unset=True)
    async def evaluate(body: Annotated[JudgeRequest, Depends(validate_body)]) -> dict:
        if body.language not in {row["id"] for row in service.languages()}:
            raise HTTPException(422, "unsupported language")
        try:
            if busy_wait_seconds == 0:
                slots.acquire_nowait()
            else:
                with fail_after(busy_wait_seconds):
                    await slots.acquire()
        except (TimeoutError, WouldBlock):
            raise HTTPException(503, "judge is busy; retry later", headers={"Retry-After": "2"}) from None
        try:
            return await run_in_threadpool(service.judge, body.model_dump())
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
        response_model_exclude_unset=True,
        responses={409: {"description": "Idempotency key reused with a different request"}},
    )
    def create_operation(
        response: Response,
        body: Annotated[JudgeRequest, Depends(validate_body)],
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

    @router.get("/operations/{operation_id}", response_model=JudgeOperationResponse, response_model_exclude_unset=True)
    def get_operation(operation_id: str) -> dict:
        """Read persisted status and terminal result using the operation ID."""
        try:
            return operations.get(operation_id)
        except KeyError:
            raise HTTPException(404, "operation not found") from None

    @router.delete(
        "/operations/{operation_id}", response_model=JudgeOperationResponse, response_model_exclude_unset=True
    )
    def cancel_operation(operation_id: str) -> dict:
        """Cancel queued work or request cancellation after the active judge phase."""
        try:
            return operations.cancel(operation_id)
        except KeyError:
            raise HTTPException(404, "operation not found") from None

    return router
