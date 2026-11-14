"""Repair imported statements whose Input/Output sections were truncated.

Usage: python scripts/repair_statements.py <problems_root> data/statement-fixes/<file>.json [--apply]

The fix file maps problem_id -> {"input": ..., "output": ...} taken verbatim from
the source dataset (open-r1/codeforces), with exponents written as 10^k. The
original statement.md is kept next to it as statement.md.orig-<date>; nothing is
deleted. Without --apply the script only prints what it would change.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from testgen.statement_integrity import statement_issues  # noqa: E402


def repaired(text: str, fix: dict) -> str:
    head, sep, rest = text.partition("## Input")
    if not sep or "## Examples" not in rest:
        raise ValueError("statement has no '## Input ... ## Examples' span to replace")
    tail = rest[rest.index("## Examples"):]
    return (f"{head}## Input\n\n{fix['input'].strip()}\n\n"
            f"## Output\n\n{fix['output'].strip()}\n\n{tail}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("problems_root", type=Path)
    parser.add_argument("fixes", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    fixes = json.loads(args.fixes.read_text(encoding="utf-8"))["problems"]
    status = 0
    for problem_id, fix in fixes.items():
        path = args.problems_root / problem_id / "statement.md"
        text = path.read_text(encoding="utf-8")
        new = repaired(text, fix)
        issues = statement_issues(new)
        print(f"{problem_id}: before={statement_issues(text)['errors']} after={issues}")
        if issues["errors"]:
            status = 1
            continue
        if args.apply and new != text:
            backup = path.with_name(f"statement.md.orig-{date.today():%Y%m%d}")
            if not backup.exists():
                backup.write_text(text, encoding="utf-8")
            path.write_text(new, encoding="utf-8")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
