"""Declarative description of one model-comparison arm.

An *arm* fixes everything except the test-generation model: the code model,
which TaskTypes belong to which side, decoding parameters, generation budget
and where the frozen code-side responses live.  Every value is recorded in
``run-config.json`` so a report can always be traced back to its arm.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from testgen.llm_contract import TaskType

# Default split.  The "code" side is the *fixed* side: it holds every task
# that produces programs or that can change which programs form the mutant
# pool (the TNR denominator).  It stays on the fixed code model and is frozen.
#
# BUILD_TEST_MODEL is on the fixed side on purpose: the pipeline applies the
# test model's checker and sandbox limits *before* mutant certification, so a
# variable test model could change TLE/MLE verdicts and therefore the pool.
# REPAIR_WITNESSES / GENERATE_WITNESSES decide which mutants are verified, so
# they are fixed for the same reason.  To study end-to-end test design, write
# a second arm that moves BUILD_TEST_MODEL to test_tasks and report it as a
# separate experiment.
#
# The "test" side (the experimental variable) generates, repairs and audits
# testcases.
DEFAULT_CODE_TASKS: tuple[str, ...] = (
    TaskType.GENERIC.value,
    TaskType.GENERATE_STATEMENT.value,
    TaskType.ANALYZE.value,
    TaskType.BUILD_TEST_MODEL.value,
    TaskType.GENERATE_SOLUTIONS.value,
    TaskType.REPLACE_REFERENCE.value,
    TaskType.GENERATE_VALIDATOR.value,
    TaskType.GENERATE_CHECKER.value,
    TaskType.GENERATE_MUTANTS.value,
    TaskType.GENERATE_WITNESSES.value,
    TaskType.REPAIR_WITNESSES.value,
)
DEFAULT_TEST_TASKS: tuple[str, ...] = (
    TaskType.GENERATE_CASES.value,
    TaskType.GENERATE_BASELINE_CASES.value,
    TaskType.GENERATE_ADAPTIVE_CASES.value,
    TaskType.REPAIR_COVERAGE_EVIDENCE.value,
    TaskType.REPAIR_CASE.value,
    TaskType.REPAIR_CASES.value,
    TaskType.AUDIT.value,
    TaskType.AUDIT_BATCH.value,
)

BACKENDS = {"ollama", "openai"}
FROZEN_MODES = {"off", "record", "replay", "replay_or_record"}


class ExperimentConfigError(ValueError):
    """The arm file is inconsistent; never run a partially valid arm."""


@dataclass(frozen=True)
class DecodingConfig:
    """Sampling parameters sent to every request of one side."""

    temperature: float = 0.0
    source_temperature: float = 0.15
    top_p: float | None = 0.9
    repeat_penalty: float | None = 1.12
    repeat_last_n: int | None = 256
    num_ctx: int | None = None
    seed: int = 42
    # True: keep the pipeline's per-task rules (top_p / repeat_penalty only on
    # source- and witness-generation tasks, as in production) while still
    # using this config's temperatures, seed and num_ctx.  False: apply the
    # sampler fields to every task of the side.
    per_task_defaults: bool = True

    def validate(self, where: str) -> None:
        if not 0 <= self.temperature <= 2 or not 0 <= self.source_temperature <= 2:
            raise ExperimentConfigError(f"{where}: temperature must be in [0, 2]")
        if self.top_p is not None and not 0 < self.top_p <= 1:
            raise ExperimentConfigError(f"{where}: top_p must be in (0, 1]")
        if self.repeat_penalty is not None and self.repeat_penalty <= 0:
            raise ExperimentConfigError(f"{where}: repeat_penalty must be > 0")
        if self.repeat_last_n is not None and self.repeat_last_n < 0:
            raise ExperimentConfigError(f"{where}: repeat_last_n must be >= 0")
        if self.num_ctx is not None and self.num_ctx < 512:
            raise ExperimentConfigError(f"{where}: num_ctx must be >= 512")

    def with_seed_offset(self, offset: int) -> DecodingConfig:
        return DecodingConfig(**{**asdict(self), "seed": self.seed + offset})


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    backend: str
    url: str
    model: str
    max_output_tokens: int = 16384
    timeout_seconds: int = 120
    api_key_env: str | None = None
    post_request_cooldown_seconds: float = 0.0
    timeout_cooldown_seconds: float = 10.0
    # Descriptive metadata only; reported, never used for routing.
    parameters_b: float | None = None
    quantization: str | None = None
    hardware: str | None = None
    finetuned_from: str | None = None
    adapter: str | None = None

    def validate(self, where: str) -> None:
        if not self.name.strip() or not self.model.strip() or not self.url.strip():
            raise ExperimentConfigError(f"{where}: name, url and model are required")
        if self.backend not in BACKENDS:
            raise ExperimentConfigError(f"{where}: backend must be one of {sorted(BACKENDS)}")
        if self.max_output_tokens < 256:
            raise ExperimentConfigError(f"{where}: max_output_tokens must be >= 256")
        if self.timeout_seconds < 1:
            raise ExperimentConfigError(f"{where}: timeout_seconds must be >= 1")


@dataclass(frozen=True)
class BudgetConfig:
    """Fixed generation budget; identical across arms of one comparison."""

    iterations: int = 2
    cases_per_round: int = 10
    top_up_rounds: int = 1
    input_repair_attempts: int = 1
    mutant_replacement_rounds: int = 4
    fixed_case_quota: bool = True
    early_stop: bool = False

    def validate(self) -> None:
        if self.iterations not in (1, 2, 3):
            raise ExperimentConfigError("budget.iterations must be 1, 2 or 3")
        if self.cases_per_round < 1:
            raise ExperimentConfigError("budget.cases_per_round must be >= 1")
        if not 0 <= self.top_up_rounds <= 4:
            raise ExperimentConfigError("budget.top_up_rounds must be 0..4")
        if not 0 <= self.input_repair_attempts <= 2:
            raise ExperimentConfigError("budget.input_repair_attempts must be 0..2")
        if not 0 <= self.mutant_replacement_rounds <= 4:
            raise ExperimentConfigError("budget.mutant_replacement_rounds must be 0..4")


@dataclass(frozen=True)
class ExperimentArm:
    arm_id: str
    code_provider: ProviderSpec
    test_provider: ProviderSpec
    code_tasks: tuple[str, ...] = DEFAULT_CODE_TASKS
    test_tasks: tuple[str, ...] = DEFAULT_TEST_TASKS
    code_decoding: DecodingConfig = field(default_factory=DecodingConfig)
    test_decoding: DecodingConfig = field(default_factory=DecodingConfig)
    budget: BudgetConfig = field(default_factory=BudgetConfig)
    frozen_code_dir: str | None = None
    frozen_mode: str = "replay_or_record"
    locked_code_model: str | None = None
    fallback: bool = False
    description: str = ""
    source_path: str | None = None
    source_sha256: str | None = None

    def task_side(self, task: TaskType) -> str:
        if task.value in self.code_tasks:
            return "code"
        if task.value in self.test_tasks:
            return "test"
        raise ExperimentConfigError(f"task {task.value} is assigned to no side")

    def validate(self) -> None:
        if not self.arm_id or not all(ch.isalnum() or ch in "-_." for ch in self.arm_id):
            raise ExperimentConfigError("arm_id must be a non-empty safe identifier")
        self.code_provider.validate("code_provider")
        self.test_provider.validate("test_provider")
        self.code_decoding.validate("code_decoding")
        self.test_decoding.validate("test_decoding")
        self.budget.validate()
        known = {task.value for task in TaskType}
        code, test = set(self.code_tasks), set(self.test_tasks)
        unknown = (code | test) - known
        if unknown:
            raise ExperimentConfigError(f"unknown task types: {sorted(unknown)}")
        overlap = code & test
        if overlap:
            raise ExperimentConfigError(f"tasks assigned to both sides: {sorted(overlap)}")
        missing = known - code - test
        if missing:
            raise ExperimentConfigError(f"tasks assigned to no side: {sorted(missing)}")
        if self.frozen_mode not in FROZEN_MODES:
            raise ExperimentConfigError(f"frozen_mode must be one of {sorted(FROZEN_MODES)}")
        if self.frozen_mode != "off" and not self.frozen_code_dir:
            raise ExperimentConfigError("frozen_code_dir is required unless frozen_mode is off")
        if self.locked_code_model and self.code_provider.model != self.locked_code_model:
            raise ExperimentConfigError(
                f"code model must stay {self.locked_code_model!r}; arm uses {self.code_provider.model!r}"
            )

    def to_record(self) -> dict:
        """JSON-safe description stored in run-config.json and reports."""
        record = asdict(self)
        record["code_tasks"] = list(self.code_tasks)
        record["test_tasks"] = list(self.test_tasks)
        return record


def _provider(raw: object, where: str) -> ProviderSpec:
    if not isinstance(raw, dict):
        raise ExperimentConfigError(f"{where} must be an object")
    try:
        return ProviderSpec(**raw)
    except TypeError as error:
        raise ExperimentConfigError(f"{where}: {error}") from None


def _section(cls, raw: object, where: str):
    if raw is None:
        return cls()
    if not isinstance(raw, dict):
        raise ExperimentConfigError(f"{where} must be an object")
    try:
        return cls(**raw)
    except TypeError as error:
        raise ExperimentConfigError(f"{where}: {error}") from None


def arm_from_dict(
    raw: dict, *, source_path: str | None = None, source_sha256: str | None = None, root: Path | None = None
) -> ExperimentArm:
    if not isinstance(raw, dict):
        raise ExperimentConfigError("arm file must contain one JSON object")
    allowed = {
        "arm_id",
        "description",
        "code_provider",
        "test_provider",
        "code_tasks",
        "test_tasks",
        "code_decoding",
        "test_decoding",
        "budget",
        "frozen_code_dir",
        "frozen_mode",
        "locked_code_model",
        "fallback",
        "$comment",
    }
    extra = set(raw) - allowed
    if extra:
        raise ExperimentConfigError(f"unknown arm keys: {sorted(extra)}")
    frozen_dir = raw.get("frozen_code_dir")
    if frozen_dir and root is not None and not Path(frozen_dir).is_absolute():
        frozen_dir = str((root / frozen_dir).resolve())
    arm = ExperimentArm(
        arm_id=raw.get("arm_id", ""),
        description=raw.get("description", ""),
        code_provider=_provider(raw.get("code_provider"), "code_provider"),
        test_provider=_provider(raw.get("test_provider"), "test_provider"),
        code_tasks=tuple(raw.get("code_tasks", DEFAULT_CODE_TASKS)),
        test_tasks=tuple(raw.get("test_tasks", DEFAULT_TEST_TASKS)),
        code_decoding=_section(DecodingConfig, raw.get("code_decoding"), "code_decoding"),
        test_decoding=_section(DecodingConfig, raw.get("test_decoding"), "test_decoding"),
        budget=_section(BudgetConfig, raw.get("budget"), "budget"),
        frozen_code_dir=frozen_dir,
        frozen_mode=raw.get("frozen_mode", "replay_or_record"),
        locked_code_model=raw.get("locked_code_model"),
        fallback=bool(raw.get("fallback", False)),
        source_path=source_path,
        source_sha256=source_sha256,
    )
    if arm.fallback:
        raise ExperimentConfigError(
            "fallback=true is not allowed in an experiment arm: a failed test-model "
            "call must be counted, not silently answered by another model"
        )
    arm.validate()
    return arm


def load_arm(path: Path, *, root: Path | None = None) -> ExperimentArm:
    data = path.read_bytes()
    try:
        raw = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ExperimentConfigError(f"{path}: invalid JSON: {error}") from None
    return arm_from_dict(
        raw,
        source_path=str(path),
        source_sha256=hashlib.sha256(data).hexdigest(),
        root=root,
    )
