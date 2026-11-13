"""Typed provider-neutral requests and classified LLM failures."""

from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from pydantic import BaseModel

from testgen.structured_output import response_model_for_task


class TaskType(str, Enum):
    GENERIC = "generic"
    GENERATE_STATEMENT = "generate_statement"
    ANALYZE = "analyze"
    BUILD_TEST_MODEL = "build_test_model"
    GENERATE_SOLUTIONS = "generate_solutions"
    REPLACE_REFERENCE = "replace_reference"
    GENERATE_VALIDATOR = "generate_validator"
    GENERATE_CHECKER = "generate_checker"
    GENERATE_MUTANTS = "generate_mutants"
    GENERATE_WITNESSES = "generate_witnesses"
    REPAIR_WITNESSES = "repair_witnesses"
    GENERATE_CASES = "generate_cases"
    GENERATE_BASELINE_CASES = "generate_baseline_cases"
    GENERATE_ADAPTIVE_CASES = "generate_adaptive_cases"
    REPAIR_COVERAGE_EVIDENCE = "repair_coverage_evidence"
    REPAIR_CASE = "repair_case"
    REPAIR_CASES = "repair_cases"
    AUDIT = "audit"
    AUDIT_BATCH = "audit_batch"


class FailurePolicy(str, Enum):
    REQUIRED = "required"
    OPTIONAL = "optional"


class LLMTransportError(RuntimeError):
    """A provider could not complete a transport request."""


class LLMEndpointUnavailableError(Exception):
    """The provider endpoint could not be reached at all (e.g. server down).

    Deliberately not an ``LLMTransportError``/``RuntimeError``: callers that
    tolerate a failed OPTIONAL task must not swallow it, because a dead server
    makes every later call fail and the run's result would be meaningless.
    """


class LLMResponseError(ValueError):
    """The provider exhausted response parsing/validation attempts."""


class LLMContractError(TypeError):
    """An invalid caller or adapter contract; never silently degraded."""


@dataclass(frozen=True)
class LLMRequest:
    task_type: TaskType
    prompt: str
    response_model: type[BaseModel] | None = None
    failure_policy: FailurePolicy = FailurePolicy.REQUIRED
    label: str = "LLM"

    def __post_init__(self):
        if not isinstance(self.task_type, TaskType) or not isinstance(self.failure_policy, FailurePolicy):
            raise LLMContractError("task_type and failure_policy must be enum values")
        if not isinstance(self.prompt, str) or not isinstance(self.label, str):
            raise LLMContractError("prompt and label must be strings")
        if self.response_model is not None and (
            not isinstance(self.response_model, type) or not issubclass(self.response_model, BaseModel)
        ):
            raise LLMContractError("response_model must be a Pydantic model class")
        if self.response_model is None:
            object.__setattr__(self, "response_model", response_model_for_task(self.task_type))


class LLMClient(Protocol):
    def ask(self, request: LLMRequest) -> dict: ...


SHAPES: dict[TaskType, dict[str, type]] = {
    TaskType.GENERATE_STATEMENT: dict(
        problem_id=str,
        title=str,
        statement=str,
        assistant_message=str,
    ),
    TaskType.BUILD_TEST_MODEL: dict(
        input_grammar=str,
        constraints=list,
        variables=list,
        relations=list,
        output_partitions=list,
        sequences=list,
        fault_model=list,
        warnings=list,
        coverage_obligations=list,
    ),
    TaskType.GENERATE_SOLUTIONS: dict(correct=list),
    TaskType.REPLACE_REFERENCE: dict(correct=list),
    TaskType.GENERATE_VALIDATOR: dict(
        validator_python=str,
        semantic_probes=list,
        warnings=list,
    ),
    TaskType.GENERATE_CHECKER: dict(
        checker_python=str,
        requires_expected_output=bool,
        reasoning=str,
    ),
    TaskType.GENERATE_MUTANTS: dict(wrong=list),
    TaskType.GENERATE_WITNESSES: dict(witnesses=list),
    TaskType.REPAIR_WITNESSES: dict(witnesses=list),
    TaskType.REPAIR_CASES: dict(repairs=list),
    TaskType.GENERATE_CASES: dict(cases=list),
    TaskType.GENERATE_BASELINE_CASES: dict(cases=list),
    TaskType.GENERATE_ADAPTIVE_CASES: dict(cases=list),
    TaskType.REPAIR_COVERAGE_EVIDENCE: dict(cases=list),
    # A repaired case may carry either a short literal input or input_parts;
    # CaseGenerationService enforces that exclusive union after transport.
    TaskType.REPAIR_CASE: dict(family=str),
    TaskType.AUDIT_BATCH: dict(audits=list),
    TaskType.AUDIT: dict(classification=str),
}

# Output tokens dominate generation latency (~70 tok/s locally), and free-text
# explanations were ~20% of them. Code, stdin and validators stay unrestricted.
BRIEF_EXPLANATIONS_INSTRUCTION = (
    "\nBrevity: keep every free-text explanation field (rationale, reasoning, "
    "approach, reason_for_difference, sample_preservation_reason, "
    "failure_condition, description, repair_notes, warnings) to one short "
    "sentence of at most 20 words. Never shorten code, inputs, or validators."
)
_VERBOSE_TASKS = {"generic", "generate_statement"}


def ask_json(client, task_type, prompt, label="LLM", response_model=None, failure_policy=None):
    """Bridge existing third-party/fake ask_json clients without inferring task from labels."""
    # Idempotent: FallbackLLMClient re-enters ask_json with the already-suffixed prompt.
    if getattr(task_type, "value", task_type) not in _VERBOSE_TASKS and not prompt.endswith(
        BRIEF_EXPLANATIONS_INSTRUCTION
    ):
        prompt = prompt + BRIEF_EXPLANATIONS_INSTRUCTION
    if failure_policy is None:
        failure_policy = (
            FailurePolicy.REQUIRED
            if task_type
            in {TaskType.GENERIC, TaskType.GENERATE_SOLUTIONS, TaskType.REPLACE_REFERENCE, TaskType.GENERATE_VALIDATOR}
            else FailurePolicy.OPTIONAL
        )
    request = LLMRequest(task_type, prompt, response_model, failure_policy, label)
    if callable(getattr(type(client), "ask", None)):
        return client.ask(request)
    kwargs = {"label": label}
    if response_model is not None:
        kwargs["response_model"] = response_model
    return client.ask_json(prompt, **kwargs)
