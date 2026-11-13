"""Validated loading of the JSON files in ``config/``.

Each file has a Pydantic model that rejects unknown keys (typos) and wrong
types at startup. Loaders return plain dicts with only the keys present in
the file, so callers keep their own fallbacks for optional keys.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, NonNegativeFloat, NonNegativeInt, PositiveInt, ValidationError

from testgen.project_paths import CONFIG_DIR


class ConfigError(ValueError):
    """A configuration file is missing, is not JSON, or fails validation."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=False)


class CheckerSetting(BaseModel):
    model_config = ConfigDict(extra="allow")
    kind: str


class PipelineSettings(_Strict):
    ollama_url: str
    ollama_model: str | None = None
    model: str | None = None  # legacy alias of ollama_model
    ollama_fallback_model: str | None = None
    llm_fallback_enabled: bool | None = None
    llama_server_url: str | None = None
    llama_server_model: str | None = None
    llama_server_max_tokens: PositiveInt | None = None
    llm_timeout_seconds: PositiveInt | None = None
    ollama_timeout_seconds: PositiveInt | None = None
    ollama_max_tokens: PositiveInt | None = None
    ollama_post_request_cooldown_seconds: NonNegativeFloat | None = None
    ollama_timeout_cooldown_seconds: NonNegativeFloat | None = None
    claude_model: str | None = None
    claude_effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None
    claude_max_tokens: PositiveInt | None = None
    claude_timeout_seconds: PositiveInt | None = None
    chatgpt_model: str | None = None
    code_model: Literal["same", "claude"] | None = None
    correct_candidates: PositiveInt
    wrong_candidates: PositiveInt
    solution_generation_rounds: PositiveInt | None = None
    solution_generation_retry_delay_seconds: NonNegativeFloat | None = None
    cases_per_round: PositiveInt
    min_iterations: int | None = Field(default=None, ge=1, le=3)
    min_total_cases: NonNegativeInt | None = None
    top_up_rounds: int | None = Field(default=None, ge=0, le=4)
    critical_coverage_target: float | None = Field(default=None, ge=0, le=1)
    normal_coverage_target: float | None = Field(default=None, ge=0, le=1)
    stall_rounds_to_stop: PositiveInt | None = None
    holdout_fraction: float | None = Field(default=None, ge=0, lt=1)
    minimum_verified_mutants: NonNegativeInt | None = None
    input_repair_attempts: int | None = Field(default=None, ge=0, le=2)
    mutant_replacement_rounds: int | None = Field(default=None, ge=0, le=4)
    mutant_replacement_oversampling: float | None = Field(default=None, ge=1)
    mutant_witness_repair_rounds: int | None = Field(default=None, ge=0, le=2)
    mutant_witness_candidates: int | None = Field(default=None, ge=1, le=2)
    iterations: int = Field(ge=1, le=3)
    default_checker: CheckerSetting | None = None


class JudgeSettings(_Strict):
    mode: Literal["auto", "local", "remote", "native"]
    ssh_host: str
    infra_max_attempts: PositiveInt
    infra_retry_delay_seconds: NonNegativeFloat
    batch_size: PositiveInt
    judge_workers: PositiveInt
    compile_workers: PositiveInt


class SandboxSettings(_Strict):
    memory: str = Field(pattern=r"^\d+[kmg]$")
    cpus: str
    pids_limit: PositiveInt
    tmpfs_size: str = Field(pattern=r"^\d+[kmg]$")
    compile_timeout_seconds: float = Field(gt=0)
    run_timeout_seconds: float = Field(gt=0)
    docker_startup_grace_seconds: NonNegativeFloat
    container_cleanup_timeout_seconds: float = Field(gt=0)
    stdout_limit_bytes: PositiveInt
    stderr_limit_bytes: PositiveInt


class OracleSettings(_Strict):
    host: str
    staging_root: str
    pyarrow_version: str
    max_per_label: PositiveInt


def _load(path: Path, model: type[BaseModel]) -> dict[str, Any]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as error:
        raise ConfigError(f"cannot read {path}: {error}") from error
    except ValueError as error:
        raise ConfigError(f"{path} is not valid JSON: {error}") from error
    try:
        validated = model.model_validate(raw)
    except ValidationError as error:
        raise ConfigError(f"{path} is invalid:\n{error}") from error
    return validated.model_dump(mode="json", exclude_unset=True)


def load_pipeline_settings(path: Path | None = None) -> dict[str, Any]:
    return _load(path or CONFIG_DIR / "pipeline.json", PipelineSettings)


def load_judge_settings(path: Path | None = None) -> dict[str, Any]:
    return _load(path or CONFIG_DIR / "judge.json", JudgeSettings)


def load_sandbox_settings(path: Path | None = None) -> dict[str, Any]:
    return _load(path or CONFIG_DIR / "sandbox.json", SandboxSettings)


def load_oracle_settings(path: Path | None = None) -> dict[str, Any]:
    return _load(path or CONFIG_DIR / "oracle.json", OracleSettings)
