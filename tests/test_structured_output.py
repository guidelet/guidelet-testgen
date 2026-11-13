import io
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from testgen.infrastructure.llm.ollama import OllamaClient
from testgen.llm_contract import SHAPES, LLMRequest, TaskType
from testgen.structured_output import (
    SCHEMA_MODELS,
    AdaptiveCasesResponse,
    BaselineCasesResponse,
    CasesResponse,
    CoverageEvidenceRepairsResponse,
    MutantsResponse,
    ReferencesResponse,
    RepairedWitnessesResponse,
    SolutionsResponse,
    ValidatorResponse,
    dump_validated_response,
)

ROOT = Path(__file__).resolve().parents[1]


def test_every_structured_task_gets_a_response_model_automatically():
    for task in TaskType:
        request = LLMRequest(task, "prompt")
        if task is TaskType.GENERIC:
            assert request.response_model is None
        else:
            assert request.response_model is SCHEMA_MODELS[task.value]


def test_validator_transport_shape_matches_required_schema_fields():
    assert set(SHAPES[TaskType.GENERATE_VALIDATOR]) == {
        "validator_python",
        "semantic_probes",
        "warnings",
    }


def test_checked_in_schemas_match_runtime_contracts():
    for task_name, model in SCHEMA_MODELS.items():
        path = ROOT / "schemas" / "llm" / f"{task_name}.schema.json"
        assert json.loads(path.read_text(encoding="utf-8")) == model.model_json_schema()


def test_case_dump_requires_one_canonical_recipe_representation():
    result = dump_validated_response(
        CasesResponse,
        {
            "cases": [
                {
                    "input_parts": ["1\n"],
                    "family": "minimum",
                    "coverage_tags": [],
                    "target_solution_ids": [],
                    "hypothesis_id": "",
                    "predicted_expected": "",
                    "predicted_candidate_output": "",
                    "reason_for_difference": "",
                }
            ]
        },
    )
    assert result["cases"][0]["input_parts"] == ["1\n"]
    assert "input" not in result["cases"][0]


def test_case_schema_rejects_extra_fields_and_runaway_literal_input():
    with pytest.raises(ValidationError):
        CasesResponse.model_validate({"cases": [], "unexpected": True})
    with pytest.raises(ValidationError):
        CasesResponse.model_validate({"cases": [{"input": "x" * 2001}]})


def test_validator_probe_requires_compact_recipe_even_for_short_input():
    base = {
        "validator_python": "raise SystemExit(0)",
        "warnings": [],
    }
    recipe = ValidatorResponse.model_validate(
        {
            **base,
            "semantic_probes": [
                {
                    "input_parts": ["4000\n", {"text": "R", "repeat": 4000}, "\n"],
                    "rule": "maximum boundary",
                    "expected_valid": True,
                }
            ],
        }
    )
    assert recipe.semantic_probes[0].input_parts[1].repeat == 4000

    with pytest.raises(ValidationError):
        ValidatorResponse.model_validate(
            {
                **base,
                "semantic_probes": [
                    {
                        "input": "1\n",
                        "rule": "literal input is no longer part of the contract",
                        "expected_valid": True,
                    }
                ],
            }
        )


def test_top_level_case_schema_is_closed_and_requires_cases():
    schema = CasesResponse.model_json_schema()
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["cases"]
    case_schema = schema["$defs"]["GeneratedCase"]
    assert set(case_schema["required"]) >= {
        "input_parts",
        "family",
        "coverage_tags",
        "target_solution_ids",
        "hypothesis_id",
        "predicted_expected",
        "predicted_candidate_output",
        "reason_for_difference",
    }
    # Inline evidence is required (possibly empty) and re-verified locally.
    assert "coverage_evidence" in case_schema["required"]
    assert "input" not in case_schema["properties"]


@pytest.mark.parametrize("model", [SolutionsResponse, ReferencesResponse])
def test_reference_generation_requires_complete_source_inside_json(model):
    valid = {
        "correct": [
            {
                "language": "Python",
                "code": "print(0)",
                "strategy_id": "direct",
                "approach": "Print the result.",
                "time_complexity": "O(1)",
                "space_complexity": "O(1)",
            }
        ],
    }
    assert model.model_validate(valid).correct[0].code == "print(0)"
    missing_code = {
        "correct": [{key: value for key, value in valid["correct"][0].items() if key != "code"}],
    }
    with pytest.raises(ValidationError):
        model.model_validate(missing_code)


def test_mutant_contract_still_allows_source_edits_without_full_code():
    response = MutantsResponse.model_validate(
        {
            "wrong": [
                {
                    "language": "Python",
                    "code_edits": [{"old": "print(1)", "new": "print(0)"}],
                }
            ],
        }
    )
    assert response.wrong[0].code is None


def test_repaired_witness_contract_places_short_reasoning_only_on_candidate():
    response = RepairedWitnessesResponse.model_validate(
        {
            "witnesses": [
                {
                    "solution_id": "wrong-01",
                    "candidates": [
                        {
                            "input": "1\n",
                            "reasoning": "Exercises the incorrect minimum-boundary branch.",
                        }
                    ],
                }
            ],
        }
    )
    assert response.witnesses[0].candidates[0].reasoning.startswith("Exercises")
    with pytest.raises(ValidationError):
        RepairedWitnessesResponse.model_validate(
            {
                "witnesses": [
                    {
                        "solution_id": "wrong-01",
                        "reason": "wrong level and wrong field name",
                        "candidates": [{"input": "1\n", "reasoning": "short"}],
                    }
                ],
            }
        )
    with pytest.raises(ValidationError):
        RepairedWitnessesResponse.model_validate(
            {
                "witnesses": [
                    {
                        "solution_id": "wrong-01",
                        "candidates": [{"input": "1\n", "reasoning": "x" * 161}],
                    }
                ],
            }
        )


def test_generation_contracts_separate_baseline_from_adaptive_metadata():
    baseline = BaselineCasesResponse.model_validate(
        {
            "cases": [
                {
                    "input_parts": ["1\n"],
                    "family": "minimum",
                    "coverage_tags": ["minimum"],
                }
            ],
        }
    )
    assert baseline.cases[0].family == "minimum"
    assert baseline.cases[0].coverage_evidence == []
    with pytest.raises(ValidationError):
        BaselineCasesResponse.model_validate(
            {
                "cases": [
                    {
                        "input_parts": ["1\n"],
                        "family": "minimum",
                        "coverage_tags": [],
                        "target_solution_ids": [],
                    }
                ],
            }
        )
    assert AdaptiveCasesResponse.model_validate(
        {
            "cases": [
                {
                    "input_parts": ["1\n"],
                    "family": "counterexample",
                    "coverage_tags": [],
                    "target_solution_ids": ["wrong-01"],
                    "hypothesis_id": "hyp-01",
                    "predicted_expected": "1",
                    "predicted_candidate_output": "0",
                    "reason_for_difference": "boundary error",
                }
            ],
        }
    )


def test_coverage_evidence_repair_has_a_metadata_only_contract():
    payload = {
        "cases": [
            {
                "case_index": 0,
                "coverage_evidence": [
                    {
                        "tag": "minimum",
                        "rationale": "the first line is one",
                        "input_excerpt": "1",
                    }
                ],
            }
        ],
    }
    assert CoverageEvidenceRepairsResponse.model_validate(payload)
    with pytest.raises(ValidationError):
        CoverageEvidenceRepairsResponse.model_validate(
            {
                "cases": [{**payload["cases"][0], "input": "changed"}],
            }
        )


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()


@patch("testgen.infrastructure.llm.ollama.urllib.request.urlopen")
def test_auto_selected_schema_is_sent_to_ollama(mock_urlopen):
    envelope = {"message": {"content": '{"cases":[]}'}}
    mock_urlopen.return_value = _Response(json.dumps(envelope).encode("utf-8"))
    client = OllamaClient("http://ollama.test", "model")

    assert client.ask(LLMRequest(TaskType.GENERATE_CASES, "prompt")) == {"cases": []}

    payload = json.loads(mock_urlopen.call_args.args[0].data)
    assert payload["format"] == CasesResponse.model_json_schema()
