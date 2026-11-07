"""Offline checker TPCR (true-positive checker rate) from finished run reports.

For every ``report.json`` under the given roots, count the (CodeNet Accepted
solution, test case) runs that finished cleanly and ask how many the checker
accepted. An AC solution's output on a valid input is a correct answer, so each
checker WA there is a checker false reject (or an invalid input: report it next
to the valid-input rate). RE/TLE/MLE cases are excluded: the checker never saw
an output. Reads reports only; never re-runs or edits anything.

TNCR has no ground truth on the oracle (a WA solution can be right on a given
case), so it is deliberately not computed here.

Usage: python scripts/analyze_checker_tpcr.py <root>... [--threshold 0.99] [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ACCEPTED = "CodeNet Accepted"


def tpcr(report: dict) -> dict:
    labels = report.get("oracle_labels") or {}
    per_case = report.get("oracle_case_verdicts") or {}
    passed = rejected = 0
    rejecting_sources = set()
    for solution_id, rows in per_case.items():
        if labels.get(solution_id) != ACCEPTED:
            continue
        for row in rows:
            verdict = row.get("verdict")
            if verdict == "PASS":
                passed += 1
            elif verdict == "WA":
                rejected += 1
                rejecting_sources.add(solution_id)
    total = passed + rejected
    checker = (report.get("output_checker") or {}).get("checker") or {}
    return {
        "checker_kind": checker.get("kind", "TOKEN"),
        "ac_cases": total,
        "ac_accepted": passed,
        "ac_rejected": rejected,
        "ac_sources_with_reject": len(rejecting_sources),
        "tpcr": passed / total if total else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("roots", nargs="+", type=Path)
    parser.add_argument("--threshold", type=float, default=0.99)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args(argv)
    rows = []
    for root in args.roots:
        for path in sorted(root.rglob("report.json")):
            try:
                report = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                print(f"skip {path}: {error}", file=sys.stderr)
                continue
            if "oracle_case_verdicts" not in report:
                continue
            row = {"report": str(path), **tpcr(report)}
            row["flagged"] = row["tpcr"] is not None and row["tpcr"] < args.threshold
            rows.append(row)
    generated = [r for r in rows if r["checker_kind"] == "GENERATED_PYTHON_SCRIPT"]
    accepted = sum(r["ac_accepted"] for r in generated)
    total = sum(r["ac_cases"] for r in generated)
    summary = {
        "reports": len(rows),
        "generated_checker_reports": len(generated),
        "generated_tpcr_pooled": accepted / total if total else None,
        "flagged_generated": [r["report"] for r in generated if r["flagged"]],
        "threshold": args.threshold,
        "rows": rows,
    }
    for r in rows:
        value = "n/a" if r["tpcr"] is None else f"{r['tpcr']:.4f}"
        mark = "  FLAG" if r["flagged"] else ""
        print(f"{value}  {r['ac_accepted']}/{r['ac_cases']}  {r['checker_kind']:<24} "
              f"{r['report']}{mark}")
    pooled = summary["generated_tpcr_pooled"]
    print(f"generated-checker TPCR pooled: "
          f"{'n/a' if pooled is None else f'{pooled:.4f}'} ({accepted}/{total})")
    if args.json:
        args.json.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
