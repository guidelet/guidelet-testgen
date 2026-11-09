"""Experiment-mode LLM router: per-task side, no cross-model fallback, full call log.

Differences from ``TaskRoutingLLMClient``:

* a failed test-side call is never re-asked to the code model;
* an OPTIONAL task that fails still degrades to the pipeline's neutral result
  (so a run can finish), but the call is logged as ``neutral_after_error`` and
  counted against the model that failed;
* every call appends one JSON line to ``llm-calls.jsonl`` with the side,
  provider, source (live / frozen_replay / frozen_record), outcome, latency
  and token usage.
"""
from __future__ import annotations

import json
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from ..fallback import neutral_result
import urllib.error

from ..llm_contract import (
    FailurePolicy, LLMContractError, LLMEndpointUnavailableError, LLMRequest,
    LLMResponseError, LLMTransportError,
)
from ..throttle import EndpointBusyError
from .config import ExperimentArm

CALL_ERRORS = (LLMTransportError, LLMResponseError, EndpointBusyError,
               TimeoutError, OSError)


def endpoint_unreachable(error: BaseException) -> bool:
    """Whether the provider could not be connected to (refused/reset/unreachable)."""
    if isinstance(error, urllib.error.HTTPError):
        return False
    if isinstance(error, urllib.error.URLError):
        error = error.reason if isinstance(error.reason, BaseException) else error
    return isinstance(error, (ConnectionRefusedError, ConnectionResetError,
                              ConnectionAbortedError)) or (
        isinstance(error, OSError) and error.errno in {101, 111, 113})


class ExperimentRouter:
    def __init__(self, arm: ExperimentArm, code_client, test_client, *,
                 call_log: Path | None = None, frozen=None, progress=None,
                 replicate: int = 0) -> None:
        self.arm = arm
        self.clients = {"code": code_client, "test": test_client}
        self.providers = {"code": arm.code_provider, "test": arm.test_provider}
        self.call_log = call_log
        self.frozen = frozen
        self.progress = progress
        self.replicate = replicate
        self._lock = threading.Lock()
        self._sequence = 0
        self._totals: dict[tuple[str, str, str], dict] = defaultdict(
            lambda: {"calls": 0, "latency_seconds": 0.0, "prompt_tokens": 0,
                     "completion_tokens": 0}
        )

    # The pipeline also calls ask_json on some clients.
    def ask_json(self, prompt, label="LLM", response_model=None, *,
                 task_type=None, failure_policy=FailurePolicy.REQUIRED):
        from ..llm_contract import TaskType
        return self.ask(LLMRequest(task_type or TaskType.GENERIC, prompt,
                                   response_model, failure_policy, label))

    @staticmethod
    def _pop_stats(client) -> dict:
        pop = getattr(client, "pop_call_stats", None)
        return pop() if callable(pop) else {}

    def ask(self, request: LLMRequest) -> dict:
        side = self.arm.task_side(request.task_type)
        client = self.clients[side]
        provider = self.providers[side]
        started = time.monotonic()
        source, details, stats, error = "live", {}, {}, None
        try:
            if side == "code" and self.frozen is not None:
                result, source, details = self.frozen.ask(request, client)
            else:
                result = client.ask(request)
            if source != "frozen_replay":
                stats = self._pop_stats(client)
            outcome = "replayed" if source == "frozen_replay" else stats.get("outcome", "ok")
        except CALL_ERRORS as caught:
            if source != "frozen_replay":
                stats = self._pop_stats(client)
            error = caught
            outcome = "error"
            from .frozen import FrozenMissError, FrozenReplayedError
            if isinstance(caught, FrozenReplayedError):
                source = "frozen_replay"
            elif isinstance(caught, FrozenMissError):
                source = "frozen_miss"
            if (request.failure_policy == FailurePolicy.OPTIONAL
                    and not endpoint_unreachable(caught)):
                try:
                    result = neutral_result(request.task_type)
                    outcome = "neutral_after_error"
                except LLMContractError:
                    result = None
            else:
                result = None
        self._record(request, side, provider, source, outcome, started, stats,
                     details, error)
        if result is None and error is not None and endpoint_unreachable(error):
            raise LLMEndpointUnavailableError(
                f"Experiment arm {self.arm.arm_id}: {side} endpoint for "
                f"{provider.model!r} is unreachable during {request.label!r}: "
                f"{type(error).__name__}: {error}"
            ) from error
        if result is None:
            raise LLMTransportError(
                f"Experiment arm {self.arm.arm_id}: {side} model "
                f"{provider.model!r} failed required task {request.label!r} "
                f"({request.task_type.value}): {type(error).__name__}: {error}"
            ) from error
        return result

    def _record(self, request, side, provider, source, outcome, started, stats,
                details, error) -> None:
        latency = time.monotonic() - started
        with self._lock:
            self._sequence += 1
            sequence = self._sequence
            bucket = self._totals[(side, request.task_type.value, outcome)]
            bucket["calls"] += 1
            bucket["latency_seconds"] += latency
            bucket["prompt_tokens"] += stats.get("prompt_tokens", 0) or 0
            bucket["completion_tokens"] += stats.get("completion_tokens", 0) or 0
            row = {
                "seq": sequence,
                "ts": datetime.now(timezone.utc).isoformat(),
                "arm_id": self.arm.arm_id,
                "replicate": self.replicate,
                "side": side,
                "task_type": request.task_type.value,
                "label": request.label,
                "failure_policy": request.failure_policy.value,
                "provider": provider.name,
                "model": provider.model,
                "source": source,
                "outcome": outcome,
                "latency_seconds": round(latency, 4),
                "prompt_chars": len(request.prompt),
                "json_attempts": stats.get("json_attempts"),
                "prompt_tokens": stats.get("prompt_tokens"),
                "completion_tokens": stats.get("completion_tokens"),
                "finish_reason": stats.get("finish_reason"),
                "dropped_items": stats.get("dropped_items"),
                **{key: value for key, value in details.items()},
                "error": f"{type(error).__name__}: {error}"[:500] if error else None,
            }
            if self.call_log is not None:
                self.call_log.parent.mkdir(parents=True, exist_ok=True)
                with self.call_log.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        if self.progress and outcome in {"error", "neutral_after_error"}:
            self.progress.log(
                f"EXPERIMENT {side}/{provider.name} lỗi ở {request.label}: "
                f"{outcome} (không fallback)"
            )

    def summary(self) -> dict:
        with self._lock:
            rows = [
                {"side": side, "task_type": task, "outcome": outcome,
                 **{k: (round(v, 4) if isinstance(v, float) else v)
                    for k, v in values.items()}}
                for (side, task, outcome), values in sorted(self._totals.items())
            ]
        by_side: dict[str, dict] = {}
        for row in rows:
            side = by_side.setdefault(row["side"], {"calls": 0, "failed": 0,
                                                     "latency_seconds": 0.0,
                                                     "completion_tokens": 0})
            side["calls"] += row["calls"]
            if row["outcome"] in {"error", "neutral_after_error"}:
                side["failed"] += row["calls"]
            side["latency_seconds"] = round(side["latency_seconds"] + row["latency_seconds"], 4)
            side["completion_tokens"] += row["completion_tokens"]
        return {
            "arm_id": self.arm.arm_id,
            "replicate": self.replicate,
            "call_log": self.call_log.name if self.call_log else None,
            "by_side": by_side,
            "by_task_outcome": rows,
            "frozen": self.frozen.summary() if self.frozen is not None else None,
        }
