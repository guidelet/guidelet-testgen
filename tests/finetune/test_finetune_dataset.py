from __future__ import annotations

import json

import pytest
from finetune.scripts.collect_certified_dataset import (
    _assign_splits,
    _clean_plan_case,
    _stable_trials,
    collect_run,
)
from finetune.scripts.train_qlora import (
    CompletionOnlyCollator,
    _validate_dataset_contract,
)


def _test_model() -> dict:
    return {
        "model_version": 1,
        "input_grammar": "N followed by N integers",
        "constraints": ["1 <= N <= 10"],
        "variables": [
            {
                "name": "N",
                "description": "number of integers",
                "domain": "integer in [1, 10]",
            }
        ],
        "relations": ["Exactly N integers follow"],
        "output_partitions": ["one integer"],
        "sequences": ["one record"],
        "fault_model": ["off-by-one"],
        "warnings": [],
        "coverage_obligations": [
            {
                "id": "minimum-n",
                "category": "boundary",
                "description": "exercise N = 1",
                "priority": "critical",
                "required": True,
            }
        ],
    }


def test_collect_run_keeps_only_execution_certified_cases(tmp_path) -> None:
    run = tmp_path / "run"
    refinement = run / "refinement"
    refinement.mkdir(parents=True)
    (run / "statement.md").write_text("Given N integers, print their sum.\n", encoding="utf-8")
    (run / "test-model.json").write_text(json.dumps(_test_model()), encoding="utf-8")
    (run / "report.json").write_text(
        json.dumps(
            {
                "problem_id": "toy-sum",
                "cases": [
                    {
                        "id": "generated-1",
                        "input": "1\n7\n",
                        "expected": "7\n",
                        "family": "minimum",
                        "iteration": 0,
                        "coverage_tags": ["minimum-n"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (refinement / "case-plan-0.json").write_text(
        json.dumps(
            {
                "requested_count": 2,
                "rationale": "boundaries",
                "cases": [
                    {"input": "1\n7\n", "family": "minimum", "coverage_tags": ["minimum-n"]},
                    {"input": "2\n1 2\n", "family": "uncertified", "coverage_tags": []},
                ],
            }
        ),
        encoding="utf-8",
    )

    samples, rejections, group = collect_run(
        run / "report.json",
        problems_root=tmp_path / "problems",
        max_cases_per_sample=4,
        max_literal_chars=4000,
    )

    assert group is not None
    assert [sample["task_type"] for sample in samples] == [
        "BUILD_TEST_MODEL",
        "GENERATE_CASES_BASELINE",
    ]
    assert [sample["tier"] for sample in samples] == ["silver", "gold"]
    completion = json.loads(samples[1]["completion"][0]["content"])
    assert completion["requested_count"] == 1
    assert completion["cases"][0]["input"] == "1\n7\n"
    assert {rejection.reason for rejection in rejections} == {"case_not_certified"}


def test_case_cleaning_rejects_uncertified_and_oversized_literals() -> None:
    accepted = {"input": "1\n", "family": "minimum", "coverage_tags": []}
    cleaned, error = _clean_plan_case(
        {"input": "1\n", "family": "minimum", "coverage_tags": []},
        accepted,
        adaptive=False,
        max_literal_chars=10,
    )
    assert error is None
    assert cleaned == {"input": "1\n", "family": "minimum", "coverage_tags": []}

    cleaned, error = _clean_plan_case(
        {"input": "12345678901", "family": "large", "coverage_tags": []},
        accepted,
        adaptive=False,
        max_literal_chars=10,
    )
    assert cleaned is None
    assert "oversized literal" in error


def test_split_is_group_level_and_deterministic() -> None:
    groups = {f"group-{index}": {f"p{index}"} for index in range(20)}
    first = _assign_splits(groups, seed="fixed", validation_ratio=0.1, test_ratio=0.2)
    second = _assign_splits(groups, seed="fixed", validation_ratio=0.1, test_ratio=0.2)
    assert first == second
    assert set(first) == set(groups)
    assert set(first.values()) == {"train", "validation", "test"}


def test_stable_trials_requires_two_identical_results() -> None:
    stable = {
        "candidate_trials": [
            {"verdict": "WA", "actual": "0"},
            {"verdict": "WA", "actual": "0"},
        ]
    }
    assert _stable_trials(stable)
    assert not _stable_trials({"candidate_trials": stable["candidate_trials"][:1]})
    assert not _stable_trials({"candidate_trials": [*stable["candidate_trials"][:1], {"verdict": "TLE", "actual": ""}]})


def test_training_contract_rejects_problem_group_leakage() -> None:
    def row(row_id: str, group: str) -> dict:
        return {
            "id": row_id,
            "problem_group": group,
            "prompt": [{"role": "system", "content": "Return JSON"}],
            "completion": [{"role": "assistant", "content": '{"ok":true}'}],
        }

    with pytest.raises(ValueError, match="problem-group leakage"):
        _validate_dataset_contract([row("train-1", "same")], [row("eval-1", "same")])

    _validate_dataset_contract([row("train-1", "a")], [row("eval-1", "b")])


def test_completion_collator_masks_prompt_and_disables_thinking() -> None:
    class FakeTokenizer:
        padding_side = "left"

        def __call__(self, text, add_special_tokens=False):
            assert add_special_tokens is False
            ids = [ord(character) for character in text]
            return {"input_ids": ids, "attention_mask": [1] * len(ids)}

    class FakeProcessor:
        tokenizer = FakeTokenizer()

        def __init__(self):
            self.thinking_flags = []

        def apply_chat_template(self, messages, *, tokenize, add_generation_prompt, enable_thinking):
            assert tokenize is False
            self.thinking_flags.append(enable_thinking)
            rendered = "".join(f"<{message['role']}>{message['content']}" for message in messages)
            if add_generation_prompt:
                rendered += "<assistant>"
            return rendered

    processor = FakeProcessor()
    collator = CompletionOnlyCollator(processor, max_length=1024, overlong_policy="error")
    encoded = collator.encode(
        {
            "id": "row-1",
            "prompt": [
                {"role": "system", "content": "JSON only"},
                {"role": "user", "content": "solve"},
            ],
            "completion": [{"role": "assistant", "content": '{"ok":true}'}],
        }
    )

    assert encoded is not None
    first_supervised = encoded["labels"].index(next(label for label in encoded["labels"] if label != -100))
    assert all(label == -100 for label in encoded["labels"][:first_supervised])
    assert encoded["labels"][first_supervised:] == encoded["input_ids"][first_supervised:]
    assert processor.thinking_flags == [False, False]
