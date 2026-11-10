"""Build the concrete clients of one experiment arm."""

from __future__ import annotations

import os
from pathlib import Path

from testgen.experiment.config import DecodingConfig, ExperimentArm, ExperimentConfigError, ProviderSpec
from testgen.experiment.frozen import FrozenResponseStore
from testgen.experiment.router import ExperimentRouter
from testgen.infrastructure.llm.ollama import OllamaClient


def _client(spec: ProviderSpec, decoding: DecodingConfig, raw_dir: Path, progress):
    api_key = None
    if spec.api_key_env:
        api_key = os.environ.get(spec.api_key_env)
        if not api_key:
            raise ExperimentConfigError(f"provider {spec.name}: environment variable {spec.api_key_env} is not set")
    return OllamaClient(
        spec.url,
        spec.model,
        progress=progress,
        raw_output_dir=raw_dir,
        timeout_seconds=spec.timeout_seconds,
        api_style=spec.backend,
        api_key=api_key,
        max_output_tokens=spec.max_output_tokens,
        post_request_cooldown_seconds=spec.post_request_cooldown_seconds,
        timeout_cooldown_seconds=spec.timeout_cooldown_seconds,
        decoding=decoding,
    )


def build_experiment_router(
    arm: ExperimentArm, *, problem_id: str, output: Path, progress=None, replicate: int = 0
) -> ExperimentRouter:
    """One router per run.  ``replicate`` offsets only the test-side seed.

    The code side keeps its seed: it is replayed from the frozen set anyway,
    and a live code call must not change between replicates.
    """
    test_decoding = arm.test_decoding.with_seed_offset(replicate)
    code_client = _client(arm.code_provider, arm.code_decoding, output / "llm-raw" / "code", progress)
    test_client = _client(arm.test_provider, test_decoding, output / "llm-raw" / "test", progress)
    frozen = None
    if arm.frozen_mode != "off":
        frozen = FrozenResponseStore(
            Path(arm.frozen_code_dir or ""),  # config validation guarantees a non-empty dir when frozen_mode != "off"
            problem_id,
            arm.frozen_mode,
            arm.code_provider.model,
            arm_id=arm.arm_id,
        )
    return ExperimentRouter(
        arm,
        code_client,
        test_client,
        call_log=output / "llm-calls.jsonl",
        frozen=frozen,
        progress=progress,
        replicate=replicate,
    )
