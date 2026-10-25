"""Authenticated service-to-service judging, independent of chat generation."""

from collections.abc import Callable
from threading import BoundedSemaphore
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ...model.online_judge import OnlineJudgePort


class JudgeCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)
    input_text: str = Field(max_length=1_000_000)
    expected_output: str = Field(max_length=1_000_000)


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
        if size > 16 * 1024 * 1024 or len(self.source.encode()) > 65536:
            raise ValueError("submission exceeds size limit")
        return self


def create_online_judge_router(service: OnlineJudgePort, authenticate: Callable) -> APIRouter:
    router = APIRouter(prefix="/v1/judge", tags=["online-judge"],
                       dependencies=[Depends(authenticate)])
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

    return router
