"""Build the v2 SFT dataset: serving-identical prompts, certified completions.

Differences from ``collect_certified_dataset.py`` (v1):

* prompts are rendered by the pipeline itself (``serving_prompts.py``) and
  every sample is cross-checked against the request the pipeline really sent
  (``llm-raw/**/*.request.json``); a sidecar whose prompt no longer matches the
  current template is rejected as ``template_drift`` instead of being trained on;
* completions contain only cases that the run certified (validator + reference
  consensus, i.e. present in ``report.json``) and are validated against the
  task's strict response schema, so the model never learns forbidden keys;
* only test-side tasks of the CH2 experiment are collected.  Witness and
  test-model tasks are on the fixed (code-model) side and are not trained.

Baseline batches keep the certified subset and re-render the prompt for that
count.  Adaptive prompts bind each case to an assignment, so an adaptive batch
is kept only when every proposed case was certified.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for path in (ROOT, Path(__file__).resolve().parent):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from pydantic import ValidationError  # noqa: E402

from collect_certified_dataset import (  # noqa: E402
    HOLDOUT_PATH, TRAIN_EXCLUSIONS_PATH, Rejection, _assign_splits, _normalize_statement, _read_json,
    _sha256_text, _write_jsonl, train_excluded_ids,
)
from dataset_isolation import Isolation  # noqa: E402
from eval_isolation import IsolationGuard  # noqa: E402
from serving_prompts import adaptive_messages, baseline_messages  # noqa: E402
from testgen.generation.cases import CaseGenerationService  # noqa: E402
from testgen.infrastructure.llm.ollama import _parse_json_locally  # noqa: E402
from testgen.input_recipe import expand_input  # noqa: E402
from testgen.llm_contract import BRIEF_EXPLANATIONS_INSTRUCTION, TaskType  # noqa: E402
from testgen.structured_output import dump_validated_response, response_model_for_task  # noqa: E402

DATASET_VERSION = "serving-sft-v3"
TASKS = (TaskType.GENERATE_BASELINE_CASES, TaskType.GENERATE_ADAPTIVE_CASES)
BASELINE_LABEL = re.compile(r"^sinh baseline theo coverage \((\d+) test\)$")
ADAPTIVE_LABEL = re.compile(r"^sinh testcase vòng (\d+) \((\d+) test\)$")


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _git_commit() -> str | None:
    try:
        return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _case_fields(task: TaskType) -> set[str]:
    model = response_model_for_task(task)
    item = model.model_fields["cases"].annotation.__args__[0]
    return set(item.model_fields)


def _certified_inputs(report: dict) -> set[str]:
    return {case["input"].strip() for case in report.get("cases", [])
            if isinstance(case.get("input"), str)}


def _raw_cases(raw: str) -> tuple[list[dict], object]:
    parsed, _mode = _parse_json_locally(raw)
    if isinstance(parsed, list):
        parsed = {"cases": parsed}
    if not isinstance(parsed, dict) or not isinstance(parsed.get("cases"), list):
        raise ValueError("response has no cases array")
    return [row for row in parsed["cases"] if isinstance(row, dict)], parsed.get("rationale", "")


def _kept_cases(task: TaskType, rows: list[dict], certified: set[str]) -> tuple[list[dict], int]:
    fields = _case_fields(task)
    kept, proposed = [], 0
    for row in rows:
        proposed += 1
        if "input_parts" not in row:
            continue  # the serving schema requires input_parts
        try:
            expanded = expand_input(row["input_parts"])
        except ValueError:
            continue
        if expanded.strip() not in certified:
            continue
        case = {key: value for key, value in row.items() if key in fields}
        if "coverage_evidence" in case:
            case["coverage_evidence"] = _canonical_evidence(case["coverage_evidence"], expanded)
        kept.append(case)
    return kept, proposed


def _canonical_evidence(evidence: Any, input_text: str) -> list[dict]:
    """Teach only evidence the pipeline would accept, in its canonical list form.

    Teachers often key evidence by tag ({"tag_id": {...}}); the pipeline drops
    that shape. Keyed objects are turned into list items, then the pipeline's
    own verifier keeps only excerpts/facts that hold on the expanded stdin.
    """
    if isinstance(evidence, dict):
        evidence = [{"tag": tag, **item} for tag, item in evidence.items() if isinstance(item, dict)]
    return CaseGenerationService._normalize_coverage_evidence(evidence, input_text)


def _single_brevity(content: Any) -> Any:
    """Collapse the brevity rule that FallbackLLMClient appended twice before the fix.

    Requests sent through the fallback client carried the suffix twice; the
    fixed pipeline sends it once, which is the prompt the adapter is served.
    """
    doubled = BRIEF_EXPLANATIONS_INSTRUCTION * 2
    while isinstance(content, str) and content.endswith(doubled):
        content = content[:-len(BRIEF_EXPLANATIONS_INSTRUCTION)]
    return content


def _normalize_sent(messages: list[dict]) -> list[dict]:
    return [{**m, "content": _single_brevity(m.get("content"))} for m in messages]


def _messages_equal(left: list[dict], right: list[dict]) -> bool:
    return [(m.get("role"), m.get("content")) for m in left] == \
        [(m.get("role"), m.get("content")) for m in right]


def _baseline_subsets(kept: list[dict], size: int, limit: int, seed: str) -> list[list[dict]]:
    """Deterministic distinct subsets of certified baseline cases (order kept).

    The baseline prompt depends only on the statement, the test model and the
    requested count, so a subset re-rendered at its own count is exactly the
    prompt the pipeline would send for that count.  Adaptive batches are never
    subset: each case is bound to an assignment in the prompt.
    """
    if limit <= 0 or size < 1 or len(kept) <= size:
        return []
    combos = sorted(itertools.combinations(range(len(kept)), size),
                    key=lambda combo: _sha256_text(f"{seed}:{combo}"))
    return [[kept[index] for index in combo] for combo in combos[:limit]]


def collect_run(run_dir: Path, *, baseline_subsets: int = 0, subset_size: int = 4,
                seed: str = "serving-sft-v2") -> tuple[list[dict], list[Rejection], tuple[str, str] | None]:
    samples: list[dict] = []
    rejections: list[Rejection] = []
    report_path = run_dir / "report.json"
    statement_path = run_dir / "statement.md"
    if not report_path.is_file() or not statement_path.is_file():
        return samples, [Rejection("missing_report_or_statement", str(run_dir))], None
    report = _read_json(report_path)
    problem_id = report.get("problem_id")
    statement = statement_path.read_text(encoding="utf-8")
    group = _sha256_text(_normalize_statement(statement))
    certified = _certified_inputs(report)
    test_model = report.get("test_model") or {}
    sidecars = sorted((run_dir / "llm-raw").rglob("*.request.json")) if (run_dir / "llm-raw").is_dir() else []
    if not sidecars:
        rejections.append(Rejection("no_request_sidecars", str(run_dir)))
    seen_prompts: set[str] = set()
    for sidecar in sidecars:
        meta = _read_json(sidecar)
        try:
            task = TaskType(meta.get("task_type"))
        except ValueError:
            continue
        if task not in TASKS:
            continue
        where = str(sidecar)
        sent = _normalize_sent(meta.get("messages") or [])
        if meta.get("attempt", 1) != 1 or len(sent) != 2:
            rejections.append(Rejection("not_first_attempt", where))
            continue
        label = meta.get("label", "")
        if task is TaskType.GENERATE_BASELINE_CASES:
            match = BASELINE_LABEL.match(label)
            if not match:
                rejections.append(Rejection("unmatched_label", where, label))
                continue
            requested = int(match.group(1))
            render = lambda count: baseline_messages(statement, test_model, count)  # noqa: E731
        else:
            match = ADAPTIVE_LABEL.match(label)
            if not match:
                rejections.append(Rejection("unmatched_label", where, label))
                continue
            iteration, requested = int(match.group(1)) - 1, int(match.group(2))
            feedback_path = run_dir / "refinement" / f"feedback-{iteration}.json"
            if not feedback_path.is_file():
                rejections.append(Rejection("missing_feedback", where))
                continue
            feedback = _read_json(feedback_path)
            render = lambda count, f=feedback, i=iteration: adaptive_messages(statement, f, i, count)  # noqa: E731
        try:
            rebuilt = render(requested)
        except Exception as error:  # noqa: BLE001 - report, never crash the batch
            rejections.append(Rejection("render_failed", where, f"{type(error).__name__}: {error}"))
            continue
        if not _messages_equal(rebuilt, sent):
            rejections.append(Rejection("template_drift", where))
            continue
        raw_path = sidecar.parent / meta.get("raw_response_file", "")
        try:
            rows, rationale = _raw_cases(raw_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            rejections.append(Rejection("unparseable_response", where, str(error)[:200]))
            continue
        kept, proposed = _kept_cases(task, rows, certified)
        if not kept:
            rejections.append(Rejection("no_certified_case", where))
            continue
        if task is TaskType.GENERATE_ADAPTIVE_CASES and len(kept) != proposed:
            rejections.append(Rejection("adaptive_partially_certified", where,
                                        f"{len(kept)}/{proposed}"))
            continue
        variants = [(kept, "full")]
        if task is TaskType.GENERATE_BASELINE_CASES:
            variants += [(subset, "subset") for subset in _baseline_subsets(
                kept, subset_size, baseline_subsets, f"{seed}:{sidecar.name}")]
        for cases, variant in variants:
            try:
                messages = sent if len(cases) == requested else render(len(cases))
            except Exception as error:  # noqa: BLE001 - reject the variant, never crash the batch
                rejections.append(Rejection("render_failed", where,
                                            f"{variant} count={len(cases)}: {type(error).__name__}: {error}"))
                continue
            completion = {"rationale": rationale if isinstance(rationale, str) else "",
                          "requested_count": len(cases), "cases": cases}
            try:
                completion = dump_validated_response(response_model_for_task(task), completion)
            except (ValidationError, ValueError) as error:
                rejections.append(Rejection("schema_invalid_completion", where, str(error)[:200]))
                continue
            completion_text = _json_text(completion)
            user = messages[1]["content"]
            identity = _sha256_text("\n".join((group, task.value, user, completion_text)))
            if identity in seen_prompts:
                continue
            seen_prompts.add(identity)
            samples.append({
                "id": f"sha256:{identity}",
                "dataset_version": DATASET_VERSION,
                "problem_id": problem_id,
                "problem_group": group,
                "task_type": task.value,
                "prompt_version": "serving",
                "tier": "gold",
                "prompt": messages,
                "completion": [{"role": "assistant", "content": completion_text}],
                "quality": {"certified_cases": len(cases), "proposed_cases": proposed,
                            "batch_certified_cases": len(kept), "variant": variant,
                            "prompt_rerendered": len(cases) != requested},
                "provenance": {
                    "source_run": str(run_dir),
                    "request_sidecar": str(sidecar),
                    "teacher_model": meta.get("model"),
                    "prompt_sha256": _sha256_text(user),
                    "completion_sha256": _sha256_text(completion_text),
                },
            })
    return samples, rejections, (group, str(problem_id))


def build_dataset(args: argparse.Namespace) -> dict:
    holdout = _read_json(HOLDOUT_PATH)
    holdout_ids = {row["problem_id"] for row in holdout["problems"]} | train_excluded_ids()
    holdout_hashes = {row["statement_sha256"] for row in holdout["problems"]}
    isolation = Isolation.load(args.isolation)
    run_dirs = sorted({path.parent for root in args.output_root for path in root.rglob("report.json")})
    samples, rejections = [], []
    near_duplicates = IsolationGuard()
    groups: dict[str, set[str]] = defaultdict(set)
    for run_dir in run_dirs:
        statement = run_dir / "statement.md"
        statement_hash = (hashlib.sha256(statement.read_text(encoding="utf-8").encode()).hexdigest()
                          if statement.is_file() else None)
        report_id = (_read_json(run_dir / "report.json") or {}).get("problem_id")
        if report_id in holdout_ids or statement_hash in holdout_hashes:
            rejections.append(Rejection("evaluation_holdout", str(run_dir), str(report_id)))
            continue
        if statement.is_file() and near_duplicates.match(statement.read_text(encoding="utf-8")):
            rejections.append(Rejection("evaluation_near_duplicate", str(run_dir), str(report_id)))
            continue
        metadata = _read_json(run_dir / "metadata.json") if (run_dir / "metadata.json").is_file() else None
        reason = isolation.blocked(report_id, statement.read_text(encoding="utf-8")
                                   if statement.is_file() else None, metadata)
        if reason:
            rejections.append(Rejection(reason, str(run_dir), str(report_id)))
            continue
        run_samples, run_rejections, group = collect_run(
            run_dir, baseline_subsets=args.baseline_subsets,
            subset_size=args.subset_size, seed=args.seed)
        samples.extend(run_samples)
        rejections.extend(run_rejections)
        if group and run_samples:
            groups[group[0]].add(group[1])

    unique = {sample["id"]: sample for sample in samples}
    buckets: dict[tuple, list[dict]] = defaultdict(list)
    for sample in unique.values():
        buckets[(sample["problem_group"], sample["task_type"])].append(sample)
    capped = []
    for key, rows in sorted(buckets.items()):
        rows.sort(key=lambda row: _sha256_text(f"{args.seed}:{row['id']}"))
        capped.extend(rows[:args.max_per_problem_task])
        rejections.extend(Rejection("per_problem_task_cap", row["provenance"]["source_run"])
                          for row in rows[args.max_per_problem_task:])
    if len(groups) < 3:
        raise SystemExit(f"only {len(groups)} problem group(s) produced samples; need >= 3")
    split_of = _assign_splits(dict(groups), seed=args.seed,
                              validation_ratio=args.validation_ratio, test_ratio=args.test_ratio)
    by_split: dict[str, list] = defaultdict(list)
    for sample in capped:
        sample["split"] = split_of[sample["problem_group"]]
        by_split[sample["split"]].append(sample)
    args.destination.mkdir(parents=True, exist_ok=True)
    for split in ("train", "validation", "test"):
        _write_jsonl(args.destination / f"{split}.jsonl",
                     sorted(by_split.get(split, []), key=lambda row: row["id"]))
    (args.destination / "splits.json").write_text(json.dumps(
        {split: {g: sorted(groups[g]) for g, s in sorted(split_of.items()) if s == split}
         for split in ("train", "validation", "test")}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    manifest = {
        "dataset_version": DATASET_VERSION,
        "git_commit": _git_commit(),
        "tasks": [task.value for task in TASKS],
        "run_count": len(run_dirs),
        "problem_group_count": len(groups),
        "sample_count": len(capped),
        "split_counts": {split: len(by_split.get(split, [])) for split in ("train", "validation", "test")},
        "task_counts": dict(sorted(Counter(row["task_type"] for row in capped).items())),
        "rerendered_baseline_prompts": sum(row["quality"]["prompt_rerendered"] for row in capped),
        "baseline_subset_samples": sum(row["quality"]["variant"] == "subset" for row in capped),
        "teacher_models": dict(Counter(str(row["provenance"]["teacher_model"]) for row in capped)),
        "rejection_counts": dict(sorted(Counter(item.reason for item in rejections).items())),
        "isolation": {
            "path": str(args.isolation),
            "sha256": hashlib.sha256(args.isolation.read_bytes()).hexdigest(),
            "blocked_ids": len(isolation.ids),
            "blocked_contests": len(isolation.contests),
            "jaccard_threshold": isolation.threshold,
        },
        "config": {
            "evaluation_holdout_sha256": hashlib.sha256(HOLDOUT_PATH.read_bytes()).hexdigest(),
            "train_exclusions_sha256": (hashlib.sha256(TRAIN_EXCLUSIONS_PATH.read_bytes()).hexdigest()
                                        if TRAIN_EXCLUSIONS_PATH.is_file() else None),
            "seed": args.seed, "validation_ratio": args.validation_ratio,
            "test_ratio": args.test_ratio, "max_per_problem_task": args.max_per_problem_task,
            "baseline_subsets": args.baseline_subsets, "subset_size": args.subset_size,
            "output_roots": [str(path) for path in args.output_root],
        },
    }
    (args.destination / "dataset_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _write_jsonl(args.destination / "rejections.jsonl", (item.__dict__ for item in rejections))
    return manifest


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, action="append", required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--isolation", type=Path, required=True,
                        help="isolation.json from dataset_isolation.py build (fail closed)")
    parser.add_argument("--seed", default="serving-sft-v2")
    parser.add_argument("--validation-ratio", type=float, default=0.1)
    parser.add_argument("--test-ratio", type=float, default=0.2)
    parser.add_argument("--max-per-problem-task", type=int, default=8)
    parser.add_argument("--baseline-subsets", type=int, default=6,
                        help="extra subset samples per certified baseline batch (0 = off)")
    parser.add_argument("--subset-size", type=int, default=4)
    manifest = build_dataset(parser.parse_args(argv))
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
