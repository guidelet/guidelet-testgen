"""Offline summarizer: funnel, TNR@k from case verdicts, comparable-set filtering."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "experiment_testgen_models", ROOT / "scripts" / "experiment_testgen_models.py")
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


def report(kills_at: int | None, *, pool=("ac1", "wa1"), cases=4, live_misses=0):
    """One AC and one WA CodeNet submission; WA fails case index kills_at."""
    case_ids = [f"c{i}" for i in range(cases)]
    wa_rows = [{"case_id": cid, "verdict": "WA" if i == kills_at else "PASS"}
               for i, cid in enumerate(case_ids)]
    return {
        "cases": [{"id": cid} for cid in case_ids],
        "quarantined": [{"reason": "validator rejected"}, {"reason": "duplicate input"}],
        "llm_metrics": {"tnr_label_based": 1.0, "tpr_label_based": 1.0},
        "oracle_metrics": {"tnr_label_based": 1.0 if kills_at is not None else 0.0,
                           "tpr_label_based": 1.0, "negative_evaluable": 1},
        "oracle_labels": {"cn-ac": "CodeNet Accepted", "cn-wa": "CodeNet Wrong Answer",
                          "cn-ce": "CodeNet Wrong Answer"},
        "oracle_verdicts": {"cn-ac": {"verdict": "PASS"},
                            "cn-wa": {"verdict": "WA" if kills_at is not None else "PASS"},
                            "cn-ce": {"verdict": "CE"}},
        "oracle_case_verdicts": {
            "cn-ac": [{"case_id": cid, "verdict": "PASS"} for cid in case_ids],
            "cn-wa": wa_rows,
        },
        "llm_verdicts": {key: {} for key in pool},
        "experiment": {"frozen": {"live_misses": live_misses}},
    }


def write_run(root, arm, problem, data, calls=()):
    run = root / arm / "rep-0" / problem
    run.mkdir(parents=True)
    (run / "report.json").write_text(json.dumps(data), encoding="utf-8")
    (run / "llm-calls.jsonl").write_text(
        "".join(json.dumps(call) + "\n" for call in calls), encoding="utf-8")


def test_summary_tables(tmp_path, monkeypatch):
    monkeypatch.setattr(script, "ROOT", tmp_path)
    root = tmp_path / "output" / "experiments" / "demo"
    failing_call = {"side": "test", "outcome": "neutral_after_error", "json_attempts": 2,
                    "latency_seconds": 1.5, "completion_tokens": 10}
    ok_call = {"side": "test", "outcome": "ok", "json_attempts": 1,
               "latency_seconds": 0.5, "completion_tokens": 5}
    write_run(root, "base", "p1", report(3), [ok_call])
    write_run(root, "base", "p2", report(0), [ok_call])
    write_run(root, "small", "p1", report(None), [failing_call, ok_call])
    write_run(root, "small", "p2", report(1), [ok_call])
    write_run(root, "base", "p3", report(0), [ok_call])
    write_run(root, "small", "p3", report(0, pool=("ac1", "wa9")), [ok_call])  # pool differs
    write_run(root, "base", "p4", report(0), [ok_call])
    write_run(root, "small", "p4", report(0, live_misses=2), [ok_call])       # code diverged

    assert script.main(["summarize", "--name", "demo", "--baseline-arm", "base",
                        "--k", "2", "4", "--bootstrap", "200"]) == 0
    summary = json.loads((root / "summary" / "summary.json").read_text(encoding="utf-8"))
    assert summary["comparable_problems"] == ["p1", "p2"]
    assert set(summary["excluded_problems"]) == {"p3", "p4"}

    base = summary["per_arm"]["base"]["metrics"]
    small = summary["per_arm"]["small"]["metrics"]
    # base kills at index 3 (p1) and 0 (p2): TNR@2 = 0.5, TNR@4 = 1.0
    assert base["tnr_oracle_at_2"]["mean"] == 0.5
    assert base["tnr_oracle_at_4"]["mean"] == 1.0
    # small never kills p1 and kills p2 at index 1: TNR@2 = 0.5, TNR@4 = 0.5
    assert small["tnr_oracle_at_4"]["mean"] == 0.5
    assert small["tpr_oracle_at_4"]["mean"] == 1.0
    # 4 cases + 2 quarantined proposals; 1 invalid -> 5/6
    assert abs(base["valid_input_rate"]["mean"] - 5 / 6) < 1e-9
    assert small["test_call_failure_rate"]["mean"] == 0.25

    paired = summary["paired_vs_baseline"]["small"]["metrics"]["tnr_oracle_at_4"]
    assert paired["mean"] == -0.5 and paired["losses"] == 1 and paired["ties"] == 1
    markdown = (root / "summary" / "summary.md").read_text(encoding="utf-8")
    assert "TNR@4" in markdown and "mutant pool differs" in markdown


def test_problem_degraded_before_test_generation_is_excluded(tmp_path, monkeypatch):
    monkeypatch.setattr(script, "ROOT", tmp_path)
    root = tmp_path / "output" / "experiments" / "demo"
    call = {"side": "test", "outcome": "ok"}
    write_run(root, "a", "p1", report(0), [call])
    write_run(root, "b", "p1", report(0), [call])
    degraded = {**report(None, pool=()), "stop_reason": "degraded_official_samples"}
    write_run(root, "a", "p2", degraded)            # no test calls, empty pool
    write_run(root, "b", "p2", degraded)
    assert script.main(["summarize", "--name", "demo", "--bootstrap", "10"]) == 0
    summary = json.loads((root / "summary" / "summary.json").read_text(encoding="utf-8"))
    assert summary["comparable_problems"] == ["p1"]
    assert "stopped before test generation (degraded_official_samples)" in \
        summary["excluded_problems"]["p2"][0]


def test_short_suite_is_not_scored_at_larger_k():
    assert script.suite_at_k(report(0, cases=3), 5, True) == (None, 0)
