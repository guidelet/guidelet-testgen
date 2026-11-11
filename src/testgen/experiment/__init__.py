"""Controlled model-comparison runs (CH2): fixed code model, variable test model."""

from testgen.experiment.config import (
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
from testgen.experiment.factory import build_experiment_router
from testgen.experiment.frozen import FrozenResponseStore
from testgen.experiment.router import ExperimentRouter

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
