"""Controlled model-comparison runs (CH2): fixed code model, variable test model."""

from .config import (
    DEFAULT_CODE_TASKS,
    DEFAULT_TEST_TASKS,
    BudgetConfig,
    DecodingConfig,
    ExperimentArm,
    ExperimentConfigError,
    ProviderSpec,
    arm_from_dict,
    load_arm,
)
from .factory import build_experiment_router
from .frozen import FrozenResponseStore
from .router import ExperimentRouter

__all__ = [
    "BudgetConfig",
    "DecodingConfig",
    "ExperimentArm",
    "ExperimentConfigError",
    "ProviderSpec",
    "load_arm",
    "arm_from_dict",
    "DEFAULT_CODE_TASKS",
    "DEFAULT_TEST_TASKS",
    "build_experiment_router",
    "FrozenResponseStore",
    "ExperimentRouter",
]
