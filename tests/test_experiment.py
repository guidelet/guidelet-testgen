"""Experiment mode: arm validation, no-fallback routing, frozen code side, fixed budget."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from testgen.checker import checker_from_profile
from testgen.experiment import (
    ExperimentConfigError, ExperimentRouter, FrozenResponseStore, arm_from_dict, load_arm,
)
from testgen.experiment.frozen import FrozenReplayedError
from testgen.llm_contract import (
    FailurePolicy, LLMRequest, LLMTransportError, TaskType,
)
from testgen.application.run_pipeline import RunPipeline as Pipeline

from test_pipeline import FakeJudge, FakeSolutions, FakeCases

ROOT = Path(__file__).resolve().parents[1]


def provider(name, model="m"):
    return {"name": name, "backend": "ollama", "url": "http://x", "model": model}


def arm_dict(**overrides):
    raw = {
        "arm_id": "t", "code_provider": provider("code", "gemma4:31b-cloud"),
        "test_provider": provider("test", "small"), "frozen_mode": "off",
        "locked_code_model": "gemma4:31b-cloud",
    }
    raw.update(overrides)
    return raw


class Client:
    def __init__(self, name, result=None, error=None):
        self.name, self.result, self.error, self.calls = name, result, error, []

    def ask(self, request):
        self.calls.append(request)
        if self.error:
            raise self.error
        return dict(self.result or {"from": self.name})

    def pop_call_stats(self):
        return {"outcome": "ok", "json_attempts": 1, "completion_tokens": 7}


def read_log(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# ---- arm validation ---------------------------------------------------------

def test_shipped_arms_are_valid_and_keep_gemma_as_code_model():
    arms = [load_arm(path, root=ROOT)
            for path in sorted((ROOT / "config" / "experiment").glob("*.json"))]
    assert arms
    for arm in arms:
        assert arm.code_provider.model == "gemma4:31b-cloud"
        assert arm.fallback is False
        assert arm.budget.early_stop is False and arm.budget.fixed_case_quota


@pytest.mark.parametrize("overrides, message", [
    ({"fallback": True}, "fallback"),
    ({"code_provider": provider("code", "other")}, "must stay"),
    ({"test_tasks": ["generate_cases"]}, "no side"),
    ({"code_tasks": ["generate_cases"], "test_tasks": ["generate_cases"]}, "both sides"),
    ({"frozen_mode": "replay"}, "frozen_code_dir"),
    ({"budget": {"iterations": 7}}, "iterations"),
    ({"surprise": 1}, "unknown arm keys"),
])
def test_invalid_arms_are_rejected(overrides, message):
    with pytest.raises(ExperimentConfigError, match=message):
        arm_from_dict(arm_dict(**overrides))


def test_build_test_model_is_fixed_by_default():
    arm = arm_from_dict(arm_dict())
    assert arm.task_side(TaskType.BUILD_TEST_MODEL) == "code"
    assert arm.task_side(TaskType.GENERATE_MUTANTS) == "code"
    assert arm.task_side(TaskType.GENERATE_BASELINE_CASES) == "test"


# ---- router -----------------------------------------------------------------

def test_failed_optional_test_call_is_not_answered_by_code_model(tmp_path):
    code = Client("code")
    test = Client("test", error=LLMTransportError("down"))
    router = ExperimentRouter(arm_from_dict(arm_dict()), code, test,
                              call_log=tmp_path / "calls.jsonl")
    result = router.ask(LLMRequest(TaskType.GENERATE_ADAPTIVE_CASES, "p",
                                   failure_policy=FailurePolicy.OPTIONAL, label="cases"))
    assert result["cases"] == []
    assert code.calls == []
    row, = read_log(tmp_path / "calls.jsonl")
    assert (row["side"], row["outcome"], row["provider"]) == ("test", "neutral_after_error", "test")
    summary = router.summary()
    assert summary["by_side"]["test"]["failed"] == 1


def test_failed_required_call_raises_without_fallback(tmp_path):
    code = Client("code", error=LLMTransportError("down"))
    router = ExperimentRouter(arm_from_dict(arm_dict()), code, Client("test"),
                              call_log=tmp_path / "calls.jsonl")
    with pytest.raises(LLMTransportError, match="code model"):
        router.ask(LLMRequest(TaskType.GENERATE_SOLUTIONS, "p", label="ac"))
    assert read_log(tmp_path / "calls.jsonl")[0]["outcome"] == "error"


def test_calls_are_routed_by_side_and_logged(tmp_path):
    code, test = Client("code"), Client("test")
    router = ExperimentRouter(arm_from_dict(arm_dict()), code, test,
                              call_log=tmp_path / "calls.jsonl")
    assert router.ask(LLMRequest(TaskType.GENERATE_MUTANTS, "p"))["from"] == "code"
    assert router.ask(LLMRequest(TaskType.REPAIR_CASES, "p"))["from"] == "test"
    rows = read_log(tmp_path / "calls.jsonl")
    assert [row["side"] for row in rows] == ["code", "test"]
    assert rows[0]["completion_tokens"] == 7


# ---- frozen code side -------------------------------------------------------

def test_frozen_store_replays_by_ordinal_even_when_prompt_changes(tmp_path):
    live = Client("gemma", result={"wrong": ["first"]})
    store = FrozenResponseStore(tmp_path, "p1", "replay_or_record", "gemma4:31b-cloud")
    result, source, _ = store.ask(LLMRequest(TaskType.GENERATE_MUTANTS, "prompt A"), live)
    assert (result, source) == ({"wrong": ["first"]}, "frozen_record")

    other = Client("gemma", result={"wrong": ["different"]})
    replay = FrozenResponseStore(tmp_path, "p1", "replay", "gemma4:31b-cloud")
    result, source, details = replay.ask(
        LLMRequest(TaskType.GENERATE_MUTANTS, "prompt B"), other)
    assert (result, source) == ({"wrong": ["first"]}, "frozen_replay")
    assert details["prompt_changed"] is True
    assert other.calls == []


def test_frozen_store_replays_recorded_failures(tmp_path):
    failing = Client("gemma", error=LLMTransportError("timeout"))
    store = FrozenResponseStore(tmp_path, "p1", "record", "gemma4:31b-cloud")
    with pytest.raises(LLMTransportError):
        store.ask(LLMRequest(TaskType.GENERATE_SOLUTIONS, "p"), failing)
    replay = FrozenResponseStore(tmp_path, "p1", "replay", "gemma4:31b-cloud")
    with pytest.raises(FrozenReplayedError):
        replay.ask(LLMRequest(TaskType.GENERATE_SOLUTIONS, "p"), Client("gemma"))


def test_frozen_store_guards_mode_and_code_model(tmp_path):
    with pytest.raises(ExperimentConfigError, match="replay mode needs"):
        FrozenResponseStore(tmp_path, "p1", "replay", "gemma4:31b-cloud")
    store = FrozenResponseStore(tmp_path, "p1", "record", "gemma4:31b-cloud")
    store.ask(LLMRequest(TaskType.ANALYZE, "p"), Client("gemma"))
    with pytest.raises(ExperimentConfigError, match="never overwrites"):
        FrozenResponseStore(tmp_path, "p1", "record", "gemma4:31b-cloud")
    with pytest.raises(ExperimentConfigError, match="recorded with code model"):
        FrozenResponseStore(tmp_path, "p1", "replay", "another-model")


def test_live_miss_is_counted_only_against_an_existing_set(tmp_path):
    store = FrozenResponseStore(tmp_path, "p1", "replay_or_record", "g")
    store.ask(LLMRequest(TaskType.ANALYZE, "p"), Client("g"))
    store.ask(LLMRequest(TaskType.ANALYZE, "p"), Client("g"))
    assert store.summary()["live_misses"] == 0
    again = FrozenResponseStore(tmp_path, "p1", "replay_or_record", "g")
    for _ in range(3):
        again.ask(LLMRequest(TaskType.ANALYZE, "p"), Client("g"))
    assert again.summary()["replayed"] == 2
    assert again.summary()["live_misses"] == 1


# ---- fixed budget -----------------------------------------------------------

class QuotaCases(FakeCases):
    cases_per_round = 4

    def __init__(self):
        self.bounds = []

    def generate(self, statement, feedback, iteration, min_cases, max_cases):
        self.bounds.append((min_cases, max_cases))
        return {"requested_count": 1, "rationale": "fake",
                "cases": [{"input": f"1 {iteration + 2}\n", "family": "f"}]}


def run_fixture(**kwargs):
    cases = QuotaCases()
    with TemporaryDirectory(dir=ROOT) as temp:
        report = Pipeline(
            FakeSolutions(), cases, FakeJudge(), checker_from_profile({"kind": "TOKEN"}),
            min_iterations=1, min_total_cases=1, top_up_rounds=0, **kwargs,
        ).run("p00004", "statement", Path(temp), iterations=2)
    return report, cases


def test_default_policy_still_stops_early():
    report, cases = run_fixture()
    assert report["stop_reason"] == "all_quality_criteria_met"
    assert report["iterations_used"] == 1


def test_fixed_budget_runs_every_round_with_constant_quota():
    report, cases = run_fixture(fixed_case_quota=True, early_stop=False)
    assert report["iterations_used"] == 2
    assert report["stop_reason"] == "iteration_limit"
    assert cases.bounds == [(4, 4), (4, 4)]


# ---- decoding ---------------------------------------------------------------

def test_decoding_per_task_defaults_match_production_sampling():
    from testgen.experiment import DecodingConfig
    from testgen.infrastructure.llm.ollama import OllamaClient
    production = OllamaClient("http://x", "m")
    faithful = OllamaClient("http://x", "m", decoding=DecodingConfig(seed=7))
    uniform = OllamaClient("http://x", "m",
                           decoding=DecodingConfig(per_task_defaults=False))
    for flags in [(True, True), (False, True), (False, False)]:
        assert faithful._sampling(*flags) == production._sampling(*flags)
    assert faithful.seed == 7
    assert uniform._sampling(False, False)["repeat_penalty"] == 1.12
    assert "repeat_penalty" not in production._sampling(False, False)


def test_unreachable_endpoint_fails_optional_call_instead_of_degrading(tmp_path):
    import urllib.error
    from testgen.llm_contract import LLMEndpointUnavailableError
    down = urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))
    router = ExperimentRouter(arm_from_dict(arm_dict()), Client("code"),
                              Client("test", error=down), call_log=tmp_path / "calls.jsonl")
    with pytest.raises(LLMEndpointUnavailableError, match="unreachable"):
        router.ask(LLMRequest(TaskType.GENERATE_ADAPTIVE_CASES, "p",
                              failure_policy=FailurePolicy.OPTIONAL, label="cases"))
    row, = read_log(tmp_path / "calls.jsonl")
    assert row["outcome"] == "error"
    # Callers that tolerate a failed optional task must not swallow it.
    assert not isinstance(LLMEndpointUnavailableError("x"), (LLMTransportError, RuntimeError))


def test_bad_request_from_live_endpoint_still_degrades_optional_call(tmp_path):
    import urllib.error
    bad = urllib.error.HTTPError("u", 400, "Bad Request", {}, None)
    router = ExperimentRouter(arm_from_dict(arm_dict()), Client("code"),
                              Client("test", error=bad), call_log=tmp_path / "calls.jsonl")
    result = router.ask(LLMRequest(TaskType.GENERATE_ADAPTIVE_CASES, "p",
                                   failure_policy=FailurePolicy.OPTIONAL, label="cases"))
    assert result["cases"] == []
