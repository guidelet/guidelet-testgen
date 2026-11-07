"""Technical check of an evaluation problem set before it is frozen.

For every problem: the official samples must parse from ``statement.md``; every C++/Python
oracle source in ``data/problems/<id>/oracle`` is compiled and run on those samples in the
Docker judge with the problem's own time/memory limits, and compared with the token
checker. Accepted sources should pass every sample; Wrong Answer sources that also pass
every sample are the ones only a generated test can catch (the useful part of the pool).

This only reads problems and writes one JSON report; it never edits problem data.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from testgen.checkers.token import TokenChecker  # noqa: E402
from testgen.docker_judge import DockerJudge  # noqa: E402
from testgen.domain import Solution  # noqa: E402
from testgen.problem import samples  # noqa: E402

LANGUAGES = {"C++", "Python"}


def check_problem(problem_dir: Path, build_root: Path) -> dict:
    started = time.monotonic()
    metadata = json.loads((problem_dir / "metadata.json").read_text(encoding="utf-8"))
    pairs = samples((problem_dir / "statement.md").read_text(encoding="utf-8"))
    report: dict = {"problem_id": problem_dir.name, "samples": len(pairs)}
    if len(pairs) < 2:
        return {**report, "status": "fail", "reasons": ["fewer_than_2_samples"]}
    judge = DockerJudge(build_root / problem_dir.name)
    judge.apply_sandbox_spec({
        "time_limit_seconds": metadata["time_limit_ms"] / 1000,
        "memory_limit_mb": metadata["memory_limit_kb"] // 1024,
    })
    checker = TokenChecker()
    oracle = problem_dir / "oracle"
    rows = json.loads((oracle / "manifest.json").read_text(encoding="utf-8"))
    verdicts: dict[str, dict[str, int]] = {"Accepted": {}, "Wrong Answer": {}}
    failing_ac: list[dict] = []
    for row in rows:
        if row["language"] not in LANGUAGES:
            continue
        solution = Solution(row["id"], row["label"], row["language"],
                            oracle / row["source"], dialect=row["dialect"])
        compiled = judge.compile(solution)
        if compiled.verdict != "PASS":
            verdict = compiled.verdict
        else:
            results = judge.execute_many(
                solution, [(f"sample-{i}", given) for i, (given, _) in enumerate(pairs, 1)])
            verdict = "PASS"
            for result, (_, expected) in zip(results, pairs):
                if result.verdict != "PASS":
                    verdict = result.verdict
                    break
                if not checker.accepts(result.actual, expected):
                    verdict = "WA"
                    break
        bucket = verdicts[row["label"]]
        bucket[verdict] = bucket.get(verdict, 0) + 1
        if row["label"] == "Accepted" and verdict != "PASS":
            failing_ac.append({"id": row["id"], "dialect": row.get("original_dialect"),
                               "verdict": verdict})
    ac, wa = verdicts["Accepted"], verdicts["Wrong Answer"]
    ac_total, wa_total = sum(ac.values()), sum(wa.values())
    infra = ac.get("INFRA", 0) + wa.get("INFRA", 0)
    reasons = []
    if infra:
        reasons.append("judge_infra_errors")
    if ac_total and ac.get("PASS", 0) < 0.9 * ac_total:
        reasons.append("accepted_fail_samples_over_10pct")
    if ac.get("PASS", 0) < 30:
        reasons.append("fewer_than_30_accepted_pass_samples")
    if wa.get("PASS", 0) < 5:
        reasons.append("fewer_than_5_wrong_pass_samples")
    return {
        **report,
        "status": "fail" if reasons else "ok",
        "reasons": reasons,
        "accepted": ac,
        "wrong_answer": wa,
        "accepted_total": ac_total,
        "wrong_total": wa_total,
        "wrong_pass_samples": wa.get("PASS", 0),
        "failing_accepted": failing_ac,
        "seconds": round(time.monotonic() - started, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("problems", nargs="+")
    parser.add_argument("--problems-root", type=Path, default=ROOT / "data" / "problems")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit(f"{args.output} exists; refusing to overwrite")
    with tempfile.TemporaryDirectory(prefix="eval-check-") as tmp:
        def one(problem: str) -> dict:
            try:
                result = check_problem(args.problems_root / problem, Path(tmp))
            except Exception as error:  # report and continue with the other problems
                result = {"problem_id": problem, "status": "fail",
                          "reasons": [f"error: {type(error).__name__}: {error}"]}
            print(json.dumps({k: result.get(k) for k in
                              ("problem_id", "status", "reasons", "wrong_pass_samples",
                               "seconds")}), flush=True)
            return result
        with ThreadPoolExecutor(args.workers) as pool:
            results = list(pool.map(one, args.problems))
    args.output.write_text(json.dumps({"problems": results}, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    failed = [r["problem_id"] for r in results if r["status"] != "ok"]
    print(json.dumps({"checked": len(results), "failed": failed}))


if __name__ == "__main__":
    main()
