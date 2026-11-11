"""Render fine-tuning prompts with the pipeline's own prompt builders.

The v1 collector re-implemented prompt templates; they drifted from what
``CaseGenerationService`` actually sends (different system message, different
case schema), so the adapter was trained on prompts it never sees at serving
time.  This module never re-implements a template: it runs the real service
method with a capturing client and returns the exact messages, exactly as
``OllamaClient`` would put them on the wire.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from testgen.generation.cases import CaseGenerationService  # noqa: E402
from testgen.infrastructure.llm.ollama import pipeline_messages  # noqa: E402
from testgen.llm_contract import LLMRequest, TaskType  # noqa: E402


class _Captured(Exception):
    pass


class _CaptureClient:
    """Record the first request of the wanted task, then abort the service call."""

    def __init__(self, task_type: TaskType) -> None:
        self.task_type = task_type
        self.request: LLMRequest | None = None

    def ask(self, request: LLMRequest) -> dict:
        if request.task_type is self.task_type:
            self.request = request
            raise _Captured()
        raise AssertionError(f"unexpected request {request.task_type.value} before capture")


def _capture(task_type: TaskType, call) -> list[dict]:
    client = _CaptureClient(task_type)
    service = CaseGenerationService(client, CaseGenerationService.MAX_CASES_PER_REQUEST)
    try:
        call(service)
    except _Captured:
        pass
    if client.request is None:
        raise RuntimeError(f"service issued no {task_type.value} request")
    return pipeline_messages(client.request.prompt, task_type)


def baseline_messages(statement: str, test_model: dict, count: int) -> list[dict]:
    if not 1 <= count <= CaseGenerationService.MAX_CASES_PER_REQUEST:
        raise ValueError("count must be within the per-request case limit")
    return _capture(
        TaskType.GENERATE_BASELINE_CASES,
        lambda service: service.generate_baseline(statement, test_model, 0, count, count),
    )


def adaptive_messages(statement: str, feedback: dict, iteration: int, count: int) -> list[dict]:
    if not 1 <= count <= CaseGenerationService.MAX_CASES_PER_REQUEST:
        raise ValueError("count must be within the per-request case limit")
    return _capture(
        TaskType.GENERATE_ADAPTIVE_CASES,
        lambda service: service.generate(statement, feedback, iteration, count, count),
    )
