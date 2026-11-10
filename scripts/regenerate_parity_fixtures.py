"""Regenerate refactor parity fixtures from the current pipeline behavior."""

from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

from test_refactor_parity import Pipeline, run  # noqa: E402


SCENARIOS = ("basic", "holdout", "repair")
REPORT_ONLY_KEYS = ("quality_status", "degradation_reasons", "oracle_status")


def _strip_test_injected_report_keys(payload: dict) -> None:
    for report in (payload["report"], payload["artifacts"]["report.json"]):
        for key in REPORT_ONLY_KEYS:
            report.pop(key, None)


def main() -> None:
    fixture_root = ROOT / "tests" / "fixtures" / "refactor"
    for scenario in SCENARIOS:
        payload = run(Pipeline, scenario)
        _strip_test_injected_report_keys(payload)
        target = fixture_root / f"{scenario}.json"
        target.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        execution_count = len(payload["artifacts"].get("executions-llm.jsonl", []))
        print(f"{scenario}: wrote {target.relative_to(ROOT)} ({execution_count} executions)")


if __name__ == "__main__":
    main()
