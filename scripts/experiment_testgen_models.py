"""Run and summarize the test-generation model comparison (CH2).

    # 1. reference arm first: records the frozen code side for every problem
    python scripts/experiment_testgen_models.py run --name ch2-v1 \
        --arms config/experiment/ref-gemma4-31b-cloud.json --cohort --oracle

    # 2. the compared arms replay that frozen code side
    python scripts/experiment_testgen_models.py run --name ch2-v1 \
        --arms config/experiment/local-*.json --cohort --oracle --replicates 3

    # 3. tables + bootstrap CIs (resampled by problem)
    python scripts/experiment_testgen_models.py summarize --name ch2-v1 \
        --baseline-arm local-gemma4-e4b-base

``run`` is resumable: a (arm, replicate, problem) directory that already has a
report.json is skipped.  ``summarize`` never calls a model or the judge.
"""

from __future__ import annotations

import argparse
import csv
import glob
import hashlib
import json
import random
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from testgen.experiment import ExperimentConfigError, load_arm  # noqa: E402

COHORT = ROOT / "config" / "evaluation_holdout_50.json"
KILL = {"WA", "RE", "TLE", "MLE"}
NOT_EVALUABLE = {"CE", "INFRA"}
INVALID_INPUT_REASONS = {"validator rejected", "malformed proposal"}
OUTPUT_FAILURE_REASONS = {
    "reference disagreement or unusable empty output",
    "empty expected output",
    "official sample disagreement",
}
DUPLICATE_REASON = "duplicate input"
FAILED_OUTCOMES = {"error", "neutral_after_error"}


# --------------------------------------------------------------------------- io


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    rows = []
    with path.open("r", encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def git_commit() -> str | None:
    try:
        return subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def cohort_problems(path: Path) -> list[str]:
    data = read_json(path)
    return [row["problem_id"] for row in data["problems"]]


def expand_arm_paths(patterns: list[str]) -> list[Path]:
    paths: list[Path] = []
    for pattern in patterns:
        matches = sorted(glob.glob(pattern)) or [pattern]
        paths.extend(Path(match) for match in matches)
    return list(dict.fromkeys(paths))


# -------------------------------------------------------------------------- run


def command_run(args) -> int:
    arm_paths = expand_arm_paths(args.arms)
    arms = []
    for path in arm_paths:
        try:
            arms.append((path, load_arm(path, root=ROOT)))
        except (OSError, ExperimentConfigError) as error:
            print(f"Invalid arm {path}: {error}", file=sys.stderr)
            return 2
    # Recording arms must run before replaying ones.
    arms.sort(key=lambda item: item[1].frozen_mode == "replay")
    if args.cohort:
        problems = cohort_problems(args.cohort_file)
    else:
        problems = list(args.problems)
    if not problems:
        print("No problems selected (use --cohort or --problems)", file=sys.stderr)
        return 2
    root = ROOT / "output" / "experiments" / args.name
    manifest_path = root / "manifest.json"
    manifest = (
        read_json(manifest_path)
        if manifest_path.is_file()
        else {
            "name": args.name,
            "created_at": datetime.now(UTC).isoformat(),
            "runs": [],
        }
    )
    manifest["runs"].append(
        {
            "started_at": datetime.now(UTC).isoformat(),
            "git_commit": git_commit(),
            "arms": [{"arm_id": arm.arm_id, "file": str(path), "sha256": arm.source_sha256} for path, arm in arms],
            "problems": problems,
            "problems_sha256": hashlib.sha256("\n".join(sorted(problems)).encode()).hexdigest(),
            "replicates": args.replicates,
            "oracle": args.oracle,
            "oracle_limit": args.oracle_limit,
            "judge": args.judge,
            "extra_args": args.extra,
        }
    )
    if not args.dry_run:
        write_json(manifest_path, manifest)

    failures = 0
    for path, arm in arms:
        replicates = 1 if arm.frozen_mode != "replay" and not args.replicate_reference else args.replicates
        for replicate in range(replicates):
            for problem in problems:
                run_dir = root / arm.arm_id / f"rep-{replicate}" / problem
                if (run_dir / "report.json").is_file():
                    print(f"skip {arm.arm_id} rep-{replicate} {problem}: report exists")
                    continue
                if (
                    arm.frozen_mode == "replay"
                    and not (Path(arm.frozen_code_dir) / problem / "code-responses.jsonl").is_file()
                ):
                    print(
                        f"skip {arm.arm_id} {problem}: no frozen code set; run the reference arm first", file=sys.stderr
                    )
                    failures += 1
                    continue
                command = [
                    sys.executable,
                    str(ROOT / "main.py"),
                    "--problem",
                    problem,
                    "--experiment",
                    str(path),
                    "--experiment-replicate",
                    str(replicate),
                    "--output",
                    str(run_dir),
                    "--judge",
                    args.judge,
                ]
                if args.oracle:
                    command += ["--oracle", "--oracle-limit", str(args.oracle_limit)]
                command += args.extra
                print(f"run {arm.arm_id} rep-{replicate} {problem}", flush=True)
                if args.dry_run:
                    print("  " + " ".join(command))
                    continue
                run_dir.mkdir(parents=True, exist_ok=True)
                started = time.monotonic()
                with (run_dir / "run.log").open("w", encoding="utf-8") as log:
                    completed = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=False)
                status = {
                    "returncode": completed.returncode,
                    "elapsed_seconds": round(time.monotonic() - started, 3),
                    "finished_at": datetime.now(UTC).isoformat(),
                }
                write_json(run_dir / "run-status.json", status)
                if completed.returncode != 0:
                    failures += 1
                    print(f"  failed (exit {completed.returncode}); see {run_dir / 'run.log'}", file=sys.stderr)
                    if args.fail_fast:
                        return 1
    return 1 if failures else 0


# --------------------------------------------------------------------- metrics


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def suite_at_k(report: dict, k: int, wrong: bool) -> tuple[float | None, int]:
    """Oracle rate when the suite is cut to its first k cases.

    wrong=True gives TNR@k (share of evaluable Wrong Answer submissions failing
    some of the first k cases); wrong=False gives TPR@k.  Returns (rate, n).
    Suites shorter than k give (None, 0) so they never count as a full suite.
    """
    order = [case["id"] for case in report.get("cases", [])]
    if len(order) < k:
        return None, 0
    first = set(order[:k])
    labels = report.get("oracle_labels") or {}
    final = report.get("oracle_verdicts") or {}
    per_case = report.get("oracle_case_verdicts") or {}
    hits = evaluable = 0
    for solution_id, label in labels.items():
        is_wrong = label != "CodeNet Accepted"
        if is_wrong != wrong:
            continue
        if (final.get(solution_id) or {}).get("verdict") in NOT_EVALUABLE:
            continue
        rows = [row for row in per_case.get(solution_id, []) if row.get("case_id") in first]
        if len(rows) < k:
            continue  # incomplete execution log; never guess
        failed = any(row.get("verdict") != "PASS" for row in rows)
        evaluable += 1
        hits += int(failed if wrong else not failed)
    return ratio(hits, evaluable), evaluable


def oracle_labels_from_manifest(run_dir: Path) -> dict[str, str]:
    """Fallback for reports written before oracle_labels existed."""
    manifest = run_dir / "oracle" / "manifest.json"
    if not manifest.is_file():
        return {}
    rows = read_json(manifest)
    mapping = {"accepted": "CodeNet Accepted", "wrong answer": "CodeNet Wrong Answer"}
    labels = {}
    for row in rows if isinstance(rows, list) else []:
        label = mapping.get(str(row.get("label", "")).strip().lower())
        if row.get("id") and label:
            labels[row["id"]] = label
    return labels


def run_row(arm_id: str, replicate: int, problem: str, run_dir: Path, ks: list[int]) -> dict:
    row = {"arm_id": arm_id, "replicate": replicate, "problem_id": problem, "status": "missing"}
    report_path = run_dir / "report.json"
    status_path = run_dir / "run-status.json"
    if status_path.is_file():
        row["returncode"] = read_json(status_path).get("returncode")
    if not report_path.is_file():
        row["status"] = "failed" if status_path.is_file() else "missing"
        return row
    report = read_json(report_path)
    if not report.get("oracle_labels"):
        report["oracle_labels"] = oracle_labels_from_manifest(run_dir)
    row["status"] = "ok"
    row["quality_status"] = report.get("quality_status")
    row["stop_reason"] = report.get("stop_reason")
    row["oracle_status"] = report.get("oracle_status")
    cases = report.get("cases", [])
    row["cases"] = len(cases)

    reasons: dict[str, int] = {}
    for item in report.get("quarantined", []):
        reason = item.get("reason", "other")
        reasons[reason] = reasons.get(reason, 0) + 1
    invalid = sum(reasons.get(reason, 0) for reason in INVALID_INPUT_REASONS)
    output_fail = sum(reasons.get(reason, 0) for reason in OUTPUT_FAILURE_REASONS)
    duplicate = reasons.get(DUPLICATE_REASON, 0)
    proposed = len(cases) + sum(reasons.values())
    row.update(
        {
            "proposals": proposed,
            "rejected_invalid_input": invalid,
            "rejected_output": output_fail,
            "rejected_duplicate": duplicate,
            "rejected_other": sum(reasons.values()) - invalid - output_fail - duplicate,
            # Per proposal attempt; a repaired input that is proposed again counts twice.
            "valid_input_rate": ratio(proposed - invalid, proposed),
            "certified_output_rate": ratio(len(cases), len(cases) + output_fail),
            "duplicate_rate": ratio(duplicate, proposed),
            "acceptance_rate": ratio(len(cases), proposed),
        }
    )

    def metric(block, key):
        value = (report.get(block) or {}).get(key)
        return value

    row.update(
        {
            "tnr_mutant_dev": metric("llm_metrics", "tnr_label_based"),
            "tpr_mutant_dev": metric("llm_metrics", "tpr_label_based"),
            "tnr_mutant_holdout": metric("llm_holdout_metrics", "tnr_label_based"),
            "tpr_oracle": metric("oracle_metrics", "tpr_label_based"),
            "tnr_oracle": metric("oracle_metrics", "tnr_label_based"),
            "oracle_negative_evaluable": metric("oracle_metrics", "negative_evaluable"),
            "coverage_critical": (report.get("coverage") or {}).get("critical_ratio"),
            "coverage_normal": (report.get("coverage") or {}).get("normal_ratio"),
            "generation_seconds": (report.get("generation_latency") or {}).get("elapsed_seconds"),
        }
    )
    for k in ks:
        row[f"tnr_oracle_at_{k}"], row[f"tnr_oracle_at_{k}_n"] = suite_at_k(report, k, True)
        row[f"tpr_oracle_at_{k}"], _ = suite_at_k(report, k, False)

    pool_ids = sorted(set(report.get("llm_verdicts", {})) | set(report.get("llm_holdout_verdicts", {})))
    row["mutant_pool_fingerprint"] = hashlib.sha256("\n".join(pool_ids).encode()).hexdigest()[:16]
    row["suite_sha256"] = (report.get("test_suite_lock") or {}).get("sha256")

    experiment = report.get("experiment") or {}
    frozen = experiment.get("frozen") or {}
    row["frozen_live_misses"] = frozen.get("live_misses")
    row["frozen_prompt_changed"] = frozen.get("prompt_changed")
    row["frozen_replayed_errors"] = frozen.get("replayed_errors")

    calls = read_jsonl(run_dir / "llm-calls.jsonl")
    test_calls = [call for call in calls if call.get("side") == "test"]
    row["test_calls"] = len(test_calls)
    row["test_call_failures"] = sum(call.get("outcome") in FAILED_OUTCOMES for call in test_calls)
    row["test_call_failure_rate"] = ratio(row["test_call_failures"], len(test_calls))
    row["test_json_retry_rate"] = ratio(
        sum((call.get("json_attempts") or 1) > 1 for call in test_calls), len(test_calls)
    )
    row["test_salvaged_rate"] = ratio(
        sum(call.get("outcome") in {"salvaged", "runaway_empty"} for call in test_calls), len(test_calls)
    )
    row["test_latency_seconds"] = round(sum(call.get("latency_seconds") or 0 for call in test_calls), 3)
    row["test_completion_tokens"] = sum(call.get("completion_tokens") or 0 for call in test_calls)
    pool_size = len(set(report.get("llm_verdicts", {})) | set(report.get("llm_holdout_verdicts", {})))
    row["mutant_pool_size"] = pool_size
    # A run that degraded before any test-side call never exercised the test
    # model: comparing it would credit every arm with the same empty result.
    row["test_side_exercised"] = bool(test_calls) and pool_size > 0
    row["code_live_calls"] = sum(
        call.get("side") == "code" and call.get("source") in {"live", "frozen_record"} for call in calls
    )
    return row


# ------------------------------------------------------------------ statistics


def bootstrap_mean(values: list[float], *, iterations: int, rng: random.Random):
    values = [value for value in values if value is not None]
    if not values:
        return {"n": 0, "mean": None, "ci95": [None, None]}
    mean = statistics.fmean(values)
    if len(values) == 1 or iterations <= 0:
        return {"n": len(values), "mean": mean, "ci95": [None, None]}
    samples = sorted(statistics.fmean(rng.choices(values, k=len(values))) for _ in range(iterations))
    low = samples[int(0.025 * (iterations - 1))]
    high = samples[int(0.975 * (iterations - 1))]
    return {"n": len(values), "mean": mean, "ci95": [low, high]}


SUMMARY_METRICS = [
    "tnr_oracle",
    "tpr_oracle",
    "tnr_mutant_dev",
    "tnr_mutant_holdout",
    "valid_input_rate",
    "certified_output_rate",
    "duplicate_rate",
    "acceptance_rate",
    "cases",
    "coverage_critical",
    "test_call_failure_rate",
    "test_json_retry_rate",
    "test_salvaged_rate",
    "test_latency_seconds",
    "test_completion_tokens",
]


def per_problem_means(rows: list[dict], metric: str) -> dict[str, float]:
    """Average replicates first: the problem is the resampling unit."""
    grouped: dict[str, list[float]] = {}
    for row in rows:
        value = row.get(metric)
        if row.get("status") == "ok" and value is not None:
            grouped.setdefault(row["problem_id"], []).append(value)
    return {problem: statistics.fmean(values) for problem, values in grouped.items()}


def command_summarize(args) -> int:
    root = ROOT / "output" / "experiments" / args.name
    if not root.is_dir():
        print(f"No experiment at {root}", file=sys.stderr)
        return 2
    ks = sorted(set(args.k))
    rows = []
    for arm_dir in sorted(path for path in root.iterdir() if path.is_dir()):
        for rep_dir in sorted(arm_dir.glob("rep-*")):
            replicate = int(rep_dir.name.split("-", 1)[1])
            for run_dir in sorted(path for path in rep_dir.iterdir() if path.is_dir()):
                rows.append(run_row(arm_dir.name, replicate, run_dir.name, run_dir, ks))
    if not rows:
        print("No runs found", file=sys.stderr)
        return 2
    arms = sorted({row["arm_id"] for row in rows})
    metrics = SUMMARY_METRICS + [f"tnr_oracle_at_{k}" for k in ks] + [f"tpr_oracle_at_{k}" for k in ks]

    # Comparable set: every arm finished the problem, the code side was replayed
    # without divergence and the mutant pool matches across arms.
    by_problem: dict[str, dict[str, list[dict]]] = {}
    for row in rows:
        by_problem.setdefault(row["problem_id"], {}).setdefault(row["arm_id"], []).append(row)
    comparable, excluded = [], {}
    for problem, per_arm in sorted(by_problem.items()):
        reasons = []
        if set(per_arm) != set(arms):
            reasons.append("missing arm(s): " + ", ".join(sorted(set(arms) - set(per_arm))))
        ok_rows = [row for arm_rows in per_arm.values() for row in arm_rows]
        if any(row["status"] != "ok" for row in ok_rows):
            reasons.append("failed run(s)")
        if any(row["status"] == "ok" and not row.get("test_side_exercised") for row in ok_rows):
            stops = sorted(
                {
                    str(row.get("stop_reason"))
                    for row in ok_rows
                    if row["status"] == "ok" and not row.get("test_side_exercised")
                }
            )
            reasons.append("pipeline stopped before test generation (" + ", ".join(stops) + ")")
        if any((row.get("frozen_live_misses") or 0) > 0 for row in ok_rows):
            reasons.append("code side diverged from frozen set")
        fingerprints = {row.get("mutant_pool_fingerprint") for row in ok_rows if row["status"] == "ok"}
        if len(fingerprints) > 1:
            reasons.append("mutant pool differs between arms")
        if reasons:
            excluded[problem] = reasons
        else:
            comparable.append(problem)

    rng = random.Random(args.seed)
    summary = {
        "name": args.name,
        "generated_at": datetime.now(UTC).isoformat(),
        "arms": arms,
        "problems_total": len(by_problem),
        "comparable_problems": comparable,
        "excluded_problems": excluded,
        "bootstrap_iterations": args.bootstrap,
        "bootstrap_seed": args.seed,
        "resampling_unit": "problem (replicates averaged first)",
        "per_arm": {},
        "paired_vs_baseline": {},
    }
    for arm in arms:
        arm_rows = [row for row in rows if row["arm_id"] == arm and row["problem_id"] in comparable]
        summary["per_arm"][arm] = {
            "runs": sum(row["arm_id"] == arm for row in rows),
            "runs_ok": sum(row["arm_id"] == arm and row["status"] == "ok" for row in rows),
            "metrics": {
                metric: bootstrap_mean(
                    list(per_problem_means(arm_rows, metric).values()), iterations=args.bootstrap, rng=rng
                )
                for metric in metrics
            },
        }
    if args.baseline_arm:
        if args.baseline_arm not in arms:
            print(f"Baseline arm {args.baseline_arm} has no runs", file=sys.stderr)
            return 2
        base_rows = [row for row in rows if row["arm_id"] == args.baseline_arm and row["problem_id"] in comparable]
        for arm in arms:
            if arm == args.baseline_arm:
                continue
            arm_rows = [row for row in rows if row["arm_id"] == arm and row["problem_id"] in comparable]
            paired = {}
            for metric in metrics:
                base = per_problem_means(base_rows, metric)
                other = per_problem_means(arm_rows, metric)
                diffs = [other[p] - base[p] for p in sorted(set(base) & set(other))]
                result = bootstrap_mean(diffs, iterations=args.bootstrap, rng=rng)
                result["wins"] = sum(diff > 0 for diff in diffs)
                result["ties"] = sum(diff == 0 for diff in diffs)
                result["losses"] = sum(diff < 0 for diff in diffs)
                paired[metric] = result
            summary["paired_vs_baseline"][arm] = {"baseline": args.baseline_arm, "metrics": paired}

    out = root / "summary"
    write_json(out / "summary.json", summary)
    fields = sorted(
        {key for row in rows for key in row},
        key=lambda key: (key not in ("arm_id", "replicate", "problem_id", "status"), key),
    )
    with (out / "rows.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    (out / "summary.md").write_text(render_markdown(summary, ks), encoding="utf-8")
    print(f"Wrote {out / 'summary.md'} ({len(comparable)} comparable / {len(by_problem)} problems)")
    return 0


def fmt(stat: dict, percent: bool = True) -> str:
    if stat["mean"] is None:
        return "—"
    scale = 100 if percent else 1
    digits = 1 if percent else 1
    text = f"{stat['mean'] * scale:.{digits}f}"
    low, high = stat["ci95"]
    if low is not None:
        text += f" [{low * scale:.{digits}f}, {high * scale:.{digits}f}]"
    return text


def render_markdown(summary: dict, ks: list[int]) -> str:
    lines = [
        f"# {summary['name']} — so sánh mô hình sinh test",
        "",
        f"Bài so sánh được: **{len(summary['comparable_problems'])}/"
        f"{summary['problems_total']}**. Khoảng tin cậy 95% bootstrap "
        f"({summary['bootstrap_iterations']} lần, lấy mẫu lại theo đề, "
        "trung bình replicate trước).",
        "",
    ]
    rate_columns = (
        [("tnr_oracle", "TNR CodeNet"), ("tpr_oracle", "TPR CodeNet")]
        + [(f"tnr_oracle_at_{k}", f"TNR@{k}") for k in ks]
        + [
            ("tnr_mutant_holdout", "TNR mutant kín"),
            ("valid_input_rate", "Input hợp lệ"),
            ("certified_output_rate", "Output chứng nhận"),
            ("duplicate_rate", "Trùng"),
            ("test_call_failure_rate", "Gọi LLM lỗi"),
            ("test_json_retry_rate", "JSON retry"),
        ]
    )
    lines.append("## Theo nhánh (%)")
    lines.append("")
    lines.append("| Nhánh | " + " | ".join(title for _, title in rate_columns) + " |")
    lines.append("|---" * (len(rate_columns) + 1) + "|")
    for arm, data in summary["per_arm"].items():
        cells = [fmt(data["metrics"][metric]) for metric, _ in rate_columns]
        lines.append(f"| {arm} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "## Chi phí",
        "",
        "| Nhánh | Số test | Thời gian LLM test (s/đề) | Token sinh (đề) |",
        "|---|---|---|---|",
    ]
    for arm, data in summary["per_arm"].items():
        m = data["metrics"]
        lines.append(
            f"| {arm} | {fmt(m['cases'], False)} | "
            f"{fmt(m['test_latency_seconds'], False)} | "
            f"{fmt(m['test_completion_tokens'], False)} |"
        )
    if summary["paired_vs_baseline"]:
        lines += [
            "",
            "## Chênh lệch ghép cặp so với baseline (điểm %)",
            "",
            "| Nhánh | Chỉ số | Δ trung bình [CI95] | thắng/hòa/thua |",
            "|---|---|---|---|",
        ]
        for arm, data in summary["paired_vs_baseline"].items():
            for metric in ["tnr_oracle", "tpr_oracle", "valid_input_rate", "certified_output_rate"] + [
                f"tnr_oracle_at_{k}" for k in ks
            ]:
                stat = data["metrics"][metric]
                lines.append(
                    f"| {arm} − {data['baseline']} | {metric} | {fmt(stat)} | "
                    f"{stat['wins']}/{stat['ties']}/{stat['losses']} |"
                )
    if summary["excluded_problems"]:
        lines += ["", "## Bài bị loại khỏi so sánh", ""]
        for problem, reasons in summary["excluded_problems"].items():
            lines.append(f"- `{problem}`: " + "; ".join(reasons))
    lines += [
        "",
        "Ghi chú: tỷ lệ phễu tính trên mỗi lần đề xuất (input sửa lại được "
        "đề xuất lại sẽ được đếm lại). TNR@k cắt bộ test về k case đầu theo thứ tự "
        "suite; đề có ít hơn k case bị bỏ khỏi chỉ số đó.",
        "",
    ]
    return "\n".join(lines)


# ------------------------------------------------------------------------- cli


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run arms over problems")
    run.add_argument("--name", required=True)
    run.add_argument("--arms", nargs="+", required=True)
    selection = run.add_mutually_exclusive_group(required=True)
    selection.add_argument("--cohort", action="store_true", help="use the frozen 50-problem cohort")
    selection.add_argument("--problems", nargs="+")
    run.add_argument("--cohort-file", type=Path, default=COHORT)
    run.add_argument("--replicates", type=int, default=1)
    run.add_argument("--replicate-reference", action="store_true", help="also replicate recording arms (default: once)")
    run.add_argument("--oracle", action="store_true")
    run.add_argument("--oracle-limit", type=int, default=100)
    run.add_argument("--judge", default="local", choices=("auto", "local", "remote"))
    run.add_argument("--dry-run", action="store_true")
    run.add_argument("--fail-fast", action="store_true")
    run.add_argument("extra", nargs=argparse.REMAINDER, help="arguments after -- are passed to main.py")
    summarize = sub.add_parser("summarize", help="build tables from finished runs")
    summarize.add_argument("--name", required=True)
    summarize.add_argument("--baseline-arm")
    summarize.add_argument("--k", type=int, nargs="+", default=[5, 10, 18])
    summarize.add_argument("--bootstrap", type=int, default=2000)
    summarize.add_argument("--seed", type=int, default=20261104)
    args = parser.parse_args(argv)
    if args.command == "run":
        if args.replicates < 1:
            parser.error("--replicates must be >= 1")
        args.extra = [item for item in args.extra if item != "--"]
        return command_run(args)
    return command_summarize(args)


if __name__ == "__main__":
    raise SystemExit(main())
