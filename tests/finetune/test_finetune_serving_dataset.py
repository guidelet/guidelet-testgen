"""v2 fine-tune data: training prompts must equal what the pipeline sends."""

import json
import sys
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "finetune" / "scripts"))

import collect_serving_dataset as collector  # noqa: E402
from serving_prompts import adaptive_messages, baseline_messages  # noqa: E402

from tests.infrastructure.test_ollama_json import response  # noqa: E402
from testgen.generation.cases import CaseGenerationService  # noqa: E402
from testgen.infrastructure.llm.ollama import OllamaClient  # noqa: E402

STATEMENT = "# Sum\n\n## Input\nTwo integers a b (1 <= a, b <= 100).\n\n## Output\nPrint a+b.\n"
TEST_MODEL = {
    "input_grammar": "a b",
    "constraints": ["1 <= a,b <= 100"],
    "coverage_obligations": [
        {"id": "min", "category": "boundary", "description": "a=b=1", "priority": "critical", "required": True}
    ],
}


def baseline_reply(inputs):
    return json.dumps(
        {
            "rationale": "r",
            "requested_count": len(inputs),
            "cases": [{"input_parts": [text], "family": "boundary", "coverage_tags": ["min"]} for text in inputs],
        }
    )


def run_pipeline_baseline(run_dir: Path, inputs: list[str]) -> list[dict]:
    """Drive the real service + OllamaClient; return the body sent on the wire."""
    sent = []

    def fake_urlopen(request, *args, **kwargs):
        sent.append(json.loads(request.data.decode("utf-8")))
        return response(baseline_reply(inputs))

    client = OllamaClient("http://ollama.test", "teacher", raw_output_dir=run_dir / "llm-raw")
    service = CaseGenerationService(client, 10)
    with patch("testgen.infrastructure.llm.ollama.urllib.request.urlopen", side_effect=fake_urlopen):
        service.generate_baseline(STATEMENT, TEST_MODEL, 0, len(inputs), len(inputs))
    return sent


def write_report(run_dir: Path, certified: list[str], problem_id="p1"):
    (run_dir / "statement.md").write_text(STATEMENT, encoding="utf-8")
    (run_dir / "report.json").write_text(
        json.dumps(
            {
                "problem_id": problem_id,
                "test_model": TEST_MODEL,
                "cases": [{"id": f"c{i}", "input": text} for i, text in enumerate(certified)],
            }
        ),
        encoding="utf-8",
    )


def test_serving_prompt_equals_wire_messages(tmp_path):
    sent = run_pipeline_baseline(tmp_path, ["1 1\n", "100 100\n"])
    wire = sent[0]["messages"]
    assert [(m["role"], m["content"]) for m in wire] == [
        (m["role"], m["content"]) for m in baseline_messages(STATEMENT, TEST_MODEL, 2)
    ]


def test_collector_keeps_certified_subset_and_rerenders_prompt(tmp_path):
    run = tmp_path / "run1"
    run.mkdir()
    run_pipeline_baseline(run, ["1 1\n", "100 100\n", "5 7\n"])
    write_report(run, ["1 1\n", "5 7\n"])  # "100 100" was not certified
    samples, rejections, _ = collector.collect_run(run)
    assert [r.reason for r in rejections] == []
    (sample,) = samples
    completion = json.loads(sample["completion"][0]["content"])
    assert completion["requested_count"] == 2
    assert [case["input_parts"] for case in completion["cases"]] == [["1 1\n"], ["5 7\n"]]
    assert set(completion["cases"][0]) <= {"input_parts", "family", "coverage_tags", "rationale"}
    assert sample["prompt"] == baseline_messages(STATEMENT, TEST_MODEL, 2)
    assert sample["quality"]["prompt_rerendered"] is True


def test_collector_rejects_template_drift(tmp_path):
    run = tmp_path / "run1"
    run.mkdir()
    run_pipeline_baseline(run, ["1 1\n"])
    (sidecar,) = [
        path
        for path in (run / "llm-raw").rglob("*.request.json")
        if json.loads(path.read_text(encoding="utf-8"))["task_type"] == "generate_baseline_cases"
    ]
    meta = json.loads(sidecar.read_text(encoding="utf-8"))
    meta["messages"][1]["content"] = "an older template"
    sidecar.write_text(json.dumps(meta), encoding="utf-8")
    write_report(run, ["1 1\n"])
    samples, rejections, _ = collector.collect_run(run)
    assert samples == [] and [r.reason for r in rejections] == ["template_drift"]


def test_adaptive_messages_render_with_real_service():
    feedback = {"test_model": TEST_MODEL, "surviving_wrong_candidates": []}
    messages = adaptive_messages(STATEMENT, feedback, 1, 3)
    assert messages[0]["role"] == "system" and "Iteration: 1" in messages[1]["content"]
    assert "exactly 3" in messages[1]["content"]


def _isolation(tmp_path, statement="# Unrelated\n\nCount the vowels of the string s and print it.\n",
               problem_id="evalA"):
    import dataset_isolation

    problems = tmp_path / "eval-problems"
    (problems / problem_id).mkdir(parents=True, exist_ok=True)
    (problems / problem_id / "statement.md").write_text(statement, encoding="utf-8")
    selection = tmp_path / "eval.json"
    selection.write_text(json.dumps({"primary": [{"problem_id": problem_id}]}), encoding="utf-8")
    out = tmp_path / "isolation.json"
    dataset_isolation.main(["build", "--eval-set", str(selection),
                            "--problems-root", str(problems), "--output", str(out)])
    return out


def test_build_dataset_excludes_holdout_and_splits_by_group(tmp_path):
    roots = tmp_path / "output"
    for index in range(5):
        run = roots / f"run{index}"
        run.mkdir(parents=True)
        run_pipeline_baseline(run, ["1 1\n"])
        write_report(run, ["1 1\n"], problem_id="p02768" if index == 4 else f"x{index}")
        # distinct statements -> distinct problem groups
        (run / "statement.md").write_text(STATEMENT + f"\nid {index}\n", encoding="utf-8")
    args = type(
        "A",
        (),
        dict(
            output_root=[roots],
            destination=tmp_path / "ds",
            seed="s",
            validation_ratio=0.25,
            test_ratio=0.25,
            max_per_problem_task=8,
            baseline_subsets=6,
            subset_size=4,
            isolation=_isolation(tmp_path),
        ),
    )()
    manifest = collector.build_dataset(args)
    assert manifest["rejection_counts"].get("evaluation_holdout") == 1
    assert manifest["problem_group_count"] == 4
    assert sum(manifest["split_counts"].values()) == manifest["sample_count"]
    assert all(manifest["split_counts"][split] >= 1 for split in ("train", "validation", "test"))


def test_baseline_subsets_are_rendered_at_their_own_count(tmp_path):
    run = tmp_path / "run1"
    run.mkdir()
    inputs = ["1 1\n", "2 2\n", "3 3\n", "4 4\n", "5 5\n"]
    run_pipeline_baseline(run, inputs)
    write_report(run, inputs)
    samples, rejections, _ = collector.collect_run(run, baseline_subsets=3, subset_size=4)
    assert rejections == []
    full = [s for s in samples if s["quality"]["variant"] == "full"]
    subsets = [s for s in samples if s["quality"]["variant"] == "subset"]
    assert len(full) == 1 and len(subsets) == 3
    for sample in subsets:
        completion = json.loads(sample["completion"][0]["content"])
        assert completion["requested_count"] == 4 and len(completion["cases"]) == 4
        assert sample["prompt"] == baseline_messages(STATEMENT, TEST_MODEL, 4)
        order = [inputs.index(case["input_parts"][0]) for case in completion["cases"]]
        assert order == sorted(order)
    assert len({s["id"] for s in samples}) == 4


def test_collector_rejects_variant_whose_prompt_cannot_be_rerendered(tmp_path):
    run = tmp_path / "run1"
    run.mkdir()
    run_pipeline_baseline(run, ["1 1\n", "100 100\n", "5 7\n"])
    write_report(run, ["1 1\n", "5 7\n"])          # re-render needed at count=2

    def refuse(statement, test_model, count):
        raise ValueError("count must be within the per-request case limit")

    with patch.object(collector, "baseline_messages", side_effect=refuse):
        samples, rejections, _ = collector.collect_run(run)
    assert samples == []
    assert rejections and {r.reason for r in rejections} == {"render_failed"}


def test_build_dataset_excludes_train_exclusion_ids(tmp_path):
    """Eval problems added after the holdout froze must not become training rows."""
    roots = tmp_path / "output"
    for index, problem_id in enumerate(["x0", "x1", "x2", "cf306a"]):
        run = roots / f"run{index}"
        run.mkdir(parents=True)
        run_pipeline_baseline(run, ["1 1\n"])
        write_report(run, ["1 1\n"], problem_id=problem_id)
        (run / "statement.md").write_text(STATEMENT + f"\nid {index}\n", encoding="utf-8")
    exclusions = tmp_path / "train_exclusions.json"
    exclusions.write_text(json.dumps({"problem_ids": ["cf306a"]}), encoding="utf-8")
    args = type("A", (), dict(output_root=[roots], destination=tmp_path / "ds", seed="s", isolation=_isolation(tmp_path),
                              validation_ratio=0.25, test_ratio=0.25,
                              max_per_problem_task=8, baseline_subsets=6,
                              subset_size=4))()
    import collect_certified_dataset as certified
    with patch.object(certified, "TRAIN_EXCLUSIONS_PATH", exclusions), \
            patch.object(collector, "TRAIN_EXCLUSIONS_PATH", exclusions):
        manifest = collector.build_dataset(args)
    assert manifest["rejection_counts"].get("evaluation_holdout") == 1
    assert manifest["problem_group_count"] == 3
    assert manifest["config"]["train_exclusions_sha256"]


def test_repo_train_exclusions_cover_eval50_v4():
    data = json.loads((ROOT / "config" / "train_exclusions.json").read_text(encoding="utf-8"))
    selection = json.loads((ROOT / "data" / "problem-sets" / "ch2-eval50-v4-selection.json")
                           .read_text(encoding="utf-8"))
    ids = set(data["problem_ids"])
    for row in selection["primary"] + selection["reserves"]:
        assert (row.get("problem_id") or row.get("id")) in ids
    assert set(selection["additional_train_exclusions"]) <= ids
    assert data["count"] == len(ids)


def test_fallback_client_sends_brevity_once():
    from testgen.fallback import FallbackLLMClient
    from testgen.llm_contract import BRIEF_EXPLANATIONS_INSTRUCTION, TaskType, ask_json

    class Capture:
        prompts = []

        def ask_json(self, prompt, **kwargs):
            self.prompts.append(prompt)
            return {"requested_count": 0, "rationale": "", "cases": []}

    inner = Capture()
    ask_json(FallbackLLMClient([("a", inner)]), TaskType.GENERATE_BASELINE_CASES, "p")
    assert inner.prompts == ["p" + BRIEF_EXPLANATIONS_INSTRUCTION]


def test_collector_accepts_request_with_doubled_brevity(tmp_path):
    """Runs before the fix sent the brevity rule twice through FallbackLLMClient."""
    run = tmp_path / "run1"
    run.mkdir()
    run_pipeline_baseline(run, ["1 1\n"])
    for sidecar in (run / "llm-raw").rglob("*.request.json"):
        meta = json.loads(sidecar.read_text(encoding="utf-8"))
        meta["messages"][-1]["content"] += collector.BRIEF_EXPLANATIONS_INSTRUCTION
        sidecar.write_text(json.dumps(meta), encoding="utf-8")
    write_report(run, ["1 1\n"])
    samples, rejections, _ = collector.collect_run(run)
    assert [r.reason for r in rejections] == []
    sample, = samples
    assert sample["prompt"] == baseline_messages(STATEMENT, TEST_MODEL, 1)


def test_tag_keyed_evidence_becomes_verified_list():
    evidence = {"min": {"input_excerpt": "1 1", "rationale": "smallest"},
                "max": {"input_excerpt": "99 99", "rationale": "not in input"}}
    assert collector._canonical_evidence(evidence, "1 1\n") == [
        {"tag": "min", "rationale": "smallest", "input_excerpt": "1 1"}]
