"""Strict, provider-neutral response contracts for every structured LLM task.

The contracts deliberately use a conservative JSON Schema subset: objects,
arrays, primitive types, enums, bounds, and small unions needed by the safe
input-recipe format.  Provider-side constrained decoding enforces syntax while
Pydantic validation remains the independent post-generation check.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .coverage import TestModelResponse


Text = Annotated[str, StringConstraints(max_length=4_000)]
ShortText = Annotated[str, StringConstraints(max_length=1_000)]
MetadataText = Annotated[str, StringConstraints(max_length=500)]
LiteralInput = Annotated[str, StringConstraints(max_length=2_000)]
PredictionText = Annotated[str, StringConstraints(max_length=256)]
SourceText = Annotated[str, StringConstraints(max_length=120_000)]


class StrictOutputModel(BaseModel):
    """Base marker used to dump only fields that the provider returned."""

    model_config = ConfigDict(extra="forbid")


class StatementDraftResponse(StrictOutputModel):
    problem_id: Annotated[
        str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    ]
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    statement: Annotated[str, StringConstraints(strip_whitespace=True, min_length=80, max_length=120_000)]
    assistant_message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1_000)]


class RepeatedInputPart(StrictOutputModel):
    text: Annotated[str, StringConstraints(max_length=2_000)] = Field(
        description="Exact text block to concatenate; include required spaces/newlines"
    )
    repeat: int = Field(
        ge=0, le=2_000_000,
        description="Number of exact repetitions of text; this adds no separator",
    )


class SequenceInputPart(StrictOutputModel):
    start: int = Field(ge=-(10**18), le=10**18)
    step: int = Field(ge=-(10**18), le=10**18)
    count: int = Field(ge=0, le=200_000)
    separator: Annotated[str, StringConstraints(max_length=16)] = Field(
        description="Text inserted only between consecutive generated integers"
    )


InputPart = LiteralInput | RepeatedInputPart | SequenceInputPart


class InputFact(StrictOutputModel):
    kind: Literal[
        "nonempty_line_count",
        "token_count",
        "character_count",
        "first_nonempty_line",
        "last_nonempty_line",
    ]
    value: int | Annotated[str, StringConstraints(max_length=240)]


class CoverageEvidence(StrictOutputModel):
    tag: MetadataText
    rationale: Annotated[str, StringConstraints(max_length=600)]
    input_excerpt: Annotated[str, StringConstraints(max_length=240)] | None = None
    input_fact: InputFact | None = None


class RecipeCase(StrictOutputModel):
    """Small generation contract: stdin recipe plus test intent only.

    Coverage evidence may be supplied inline; it is re-verified against the
    locally expanded stdin, and unverified tags fall back to a separate
    metadata-only repair request.
    """

    input_parts: list[InputPart] = Field(
        min_length=1, max_length=64,
        description=(
            "The complete stdin as concatenated safe parts. Even short inputs use a "
            "one-element string array. Repeated text must use {text,repeat}; "
            "arithmetic integers must use {start,step,count,separator}."
        ),
    )
    family: MetadataText
    coverage_tags: list[MetadataText] = Field(max_length=80)
    rationale: MetadataText = ""
    # First-pass evidence (may be empty). Invalid rows are dropped individually by
    # the case normalizer (never the testcase), and the separate metadata-only
    # repair still runs for any tag whose evidence does not verify.
    coverage_evidence: list[CoverageEvidence] = Field(default_factory=list, max_length=80)

    # Required on the wire so constrained decoding always emits the field;
    # validation stays lenient so cached/older responses without it still load.
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra=lambda schema, _model: schema.setdefault(
            "required", []).append("coverage_evidence")
        if "coverage_evidence" not in schema.get("required", []) else None,
    )


class BaselineCase(RecipeCase):
    """Specification-only testcase; no candidate-derived metadata."""


class AdaptiveCase(RecipeCase):
    """Testcase aimed at a supplied candidate or falsifiable hypothesis."""

    target_solution_ids: list[MetadataText] = Field(max_length=40)
    hypothesis_id: MetadataText | None
    predicted_expected: PredictionText
    predicted_candidate_output: PredictionText
    reason_for_difference: MetadataText
    assignment_index: int | None = Field(default=None, ge=0, le=1000)


class GeneratedCase(AdaptiveCase):
    """Backward-compatible default contract for generic case generation."""


class RepairedCase(AdaptiveCase):
    repair_notes: MetadataText = ""
    case_index: int | None = Field(default=None, ge=0, le=1000)
    proposal_index: int | None = Field(default=None, ge=0, le=1000)


class CasesResponse(StrictOutputModel):
    rationale: Text = ""
    requested_count: int | None = Field(default=None, ge=0, le=10)
    cases: list[GeneratedCase] = Field(max_length=10)


class BaselineCasesResponse(StrictOutputModel):
    rationale: Text = ""
    requested_count: int | None = Field(default=None, ge=0, le=10)
    cases: list[BaselineCase] = Field(max_length=10)


class AdaptiveCasesResponse(StrictOutputModel):
    rationale: Text = ""
    requested_count: int | None = Field(default=None, ge=0, le=10)
    cases: list[AdaptiveCase] = Field(max_length=10)


class CoverageEvidenceRepair(StrictOutputModel):
    case_index: int = Field(ge=0, le=1000)
    coverage_evidence: list[CoverageEvidence] = Field(default_factory=list, max_length=80)

    # Required on the wire so constrained decoding always emits the field;
    # validation stays lenient so cached/older responses without it still load.
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra=lambda schema, _model: schema.setdefault(
            "required", []).append("coverage_evidence")
        if "coverage_evidence" not in schema.get("required", []) else None,
    )


class CoverageEvidenceRepairsResponse(StrictOutputModel):
    cases: list[CoverageEvidenceRepair] = Field(max_length=10)


class RepairCasesResponse(StrictOutputModel):
    repairs: list[RepairedCase] = Field(max_length=10)


class SemanticProbe(StrictOutputModel):
    input_parts: list[InputPart] = Field(min_length=1, max_length=64)
    rule: Annotated[str, StringConstraints(max_length=600)]
    expected_valid: bool


class ValidatorResponse(StrictOutputModel):
    validator_python: Annotated[str, StringConstraints(max_length=80_000)]
    semantic_probes: list[SemanticProbe] = Field(max_length=20)
    warnings: list[Text] = Field(max_length=20)


class CheckerResponse(StrictOutputModel):
    checker_python: Annotated[str, StringConstraints(max_length=80_000)]
    requires_expected_output: bool
    reasoning: Text


class SourceEdit(StrictOutputModel):
    old: Annotated[str, StringConstraints(max_length=20_000)]
    new: Annotated[str, StringConstraints(max_length=20_000)]


class SolutionCandidate(StrictOutputModel):
    language: MetadataText
    code: SourceText | None = None
    source_code: SourceText | None = None
    code_edits: list[SourceEdit] | None = Field(default=None, min_length=1, max_length=4)
    strategy_id: MetadataText = ""
    approach: ShortText = ""
    time_complexity: MetadataText = ""
    space_complexity: MetadataText = ""
    bug_class: MetadataText = ""
    bug_origin: Literal["intentional", "accidental", "near_correct"] | None = None
    failure_condition: MetadataText = ""
    witness_input: LiteralInput | None = None
    witness_input_parts: list[InputPart] | None = Field(default=None, min_length=1, max_length=64)
    parent_ac_id: MetadataText = ""
    mutation_operator: MetadataText = ""
    target_behavior: MetadataText = ""
    sample_preservation_reason: MetadataText = ""


class ReferenceSolutionCandidate(StrictOutputModel):
    """Complete source contract used only for trusted reference generation."""

    language: MetadataText
    code: SourceText
    strategy_id: MetadataText = ""
    approach: ShortText = ""
    time_complexity: MetadataText = ""
    space_complexity: MetadataText = ""


class SolutionsResponse(StrictOutputModel):
    correct: list[ReferenceSolutionCandidate] = Field(max_length=10)
    wrong: list[SolutionCandidate] = Field(default_factory=list, max_length=20)
    validator_python: Annotated[str, StringConstraints(max_length=80_000)] = ""
    semantic_probes: list[SemanticProbe] = Field(default_factory=list, max_length=20)
    warnings: list[Text] = Field(default_factory=list, max_length=20)


class ReferencesResponse(StrictOutputModel):
    correct: list[ReferenceSolutionCandidate] = Field(max_length=10)
    warnings: list[Text] = Field(default_factory=list, max_length=20)


class MutantsResponse(StrictOutputModel):
    wrong: list[SolutionCandidate] = Field(max_length=20)


class WitnessCandidate(StrictOutputModel):
    input: LiteralInput | None = None
    input_parts: list[InputPart] | None = Field(default=None, min_length=1, max_length=64)
    reasoning: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)
    ]


class WitnessRow(StrictOutputModel):
    index: int | None = Field(default=None, ge=0, le=1000)
    solution_id: MetadataText = ""
    input: LiteralInput | None = None
    input_parts: list[InputPart] | None = Field(default=None, min_length=1, max_length=64)
    candidates: list[WitnessCandidate] = Field(default_factory=list, max_length=2)


class WitnessesResponse(StrictOutputModel):
    witnesses: list[WitnessRow] = Field(max_length=20)


class RepairedWitnessRow(StrictOutputModel):
    solution_id: MetadataText
    candidates: list[WitnessCandidate] = Field(min_length=1, max_length=2)


class RepairedWitnessesResponse(StrictOutputModel):
    witnesses: list[RepairedWitnessRow] = Field(max_length=20)


class Counterexample(StrictOutputModel):
    input: LiteralInput
    predicted_expected: PredictionText = ""
    predicted_candidate_output: PredictionText = ""
    why_outputs_differ: MetadataText = ""


AuditClassification = Literal[
    "counterexample_found",
    "likely_equivalent",
    "nondeterministic_ub",
    "insufficient_evidence",
]


class AuditResponse(StrictOutputModel):
    classification: AuditClassification
    revised_bug_hypothesis: Text
    reasoning: Text
    confidence: float = Field(ge=0.0, le=1.0)
    failed_hypotheses: list[Text] = Field(max_length=20)
    counterexample: Counterexample | None


class AuditRow(AuditResponse):
    solution_id: MetadataText


class AuditBatchResponse(StrictOutputModel):
    audits: list[AuditRow] = Field(max_length=10)


class Strategy(StrictOutputModel):
    strategy_id: MetadataText
    explanation: Text = ""
    complexity: MetadataText = ""
    applicability: Text = ""
    pitfalls: list[Text] = Field(default_factory=list, max_length=20)
    bug_class: MetadataText = ""
    failure_condition: Text = ""
    witness_input: LiteralInput = ""


class AnalysisResponse(StrictOutputModel):
    interpretation: Text
    constraints: list[Text] = Field(max_length=80)
    correct_strategies: list[Strategy] = Field(max_length=20)
    wrong_strategies: list[Strategy] = Field(max_length=30)
    validator_requirements: list[Text] = Field(max_length=80)
    warnings: list[Text] = Field(max_length=20)


class InputGenerator(StrictOutputModel):
    """GEN-Base: one input-generator program (seed on stdin -> one stdin payload)."""
    name: MetadataText
    family: MetadataText = ""
    coverage_tags: list[MetadataText] = Field(default_factory=list, max_length=12)
    count: int = Field(default=1, ge=1, le=200)
    generator_python: Annotated[str, StringConstraints(min_length=1, max_length=12_000)]


class InputGeneratorsResponse(StrictOutputModel):
    """GEN-Base payload for generate_baseline_cases / generate_adaptive_cases.

    Passed explicitly as response_model, so the LLM-Base case schemas for the
    same task types are untouched.
    """
    rationale: Text = ""
    requested_count: int | None = Field(default=None, ge=0, le=200)
    cases: list[InputGenerator] = Field(max_length=8)


SCHEMA_MODELS: dict[str, type[BaseModel]] = {
    "generate_statement": StatementDraftResponse,
    "analyze": AnalysisResponse,
    "build_test_model": TestModelResponse,
    "generate_solutions": SolutionsResponse,
    "replace_reference": ReferencesResponse,
    "generate_validator": ValidatorResponse,
    "generate_checker": CheckerResponse,
    "generate_mutants": MutantsResponse,
    "generate_witnesses": WitnessesResponse,
    "repair_witnesses": RepairedWitnessesResponse,
    "generate_cases": CasesResponse,
    "generate_baseline_cases": BaselineCasesResponse,
    "generate_adaptive_cases": AdaptiveCasesResponse,
    "repair_coverage_evidence": CoverageEvidenceRepairsResponse,
    "repair_case": RepairedCase,
    "repair_cases": RepairCasesResponse,
    "audit": AuditResponse,
    "audit_batch": AuditBatchResponse,
}


def response_model_for_task(task_type: object) -> type[BaseModel] | None:
    value = getattr(task_type, "value", task_type)
    return SCHEMA_MODELS.get(str(value))


def dump_validated_response(model: type[BaseModel], value: object) -> dict:
    validated = model.model_validate(value)
    # Optional fields in the shared case/source contracts must remain absent;
    # materializing defaults would turn one-of representations into two keys.
    exclude_unset = issubclass(model, StrictOutputModel)
    return validated.model_dump(mode="json", exclude_unset=exclude_unset)


def schema_output_path(root: Path, task_name: str) -> Path:
    return root / "schemas" / "llm" / f"{task_name}.schema.json"
