import importlib.util
import json
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "analyze_checker_tpcr",
    Path(__file__).resolve().parents[1] / "scripts" / "analyze_checker_tpcr.py",
)
tool = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(tool)


def _report():
    return {
        "oracle_labels": {"a1": "CodeNet Accepted", "a2": "CodeNet Accepted",
                          "w1": "CodeNet Wrong Answer"},
        "oracle_case_verdicts": {
            "a1": [{"case_id": "c1", "verdict": "PASS"}, {"case_id": "c2", "verdict": "WA"}],
            "a2": [{"case_id": "c1", "verdict": "PASS"}, {"case_id": "c2", "verdict": "TLE"}],
            "w1": [{"case_id": "c1", "verdict": "WA"}],
        },
        "output_checker": {"checker": {"kind": "GENERATED_PYTHON_SCRIPT"}},
    }


def test_tpcr_counts_only_clean_ac_runs():
    row = tool.tpcr(_report())
    assert (row["ac_cases"], row["ac_accepted"], row["ac_rejected"]) == (3, 2, 1)
    assert row["ac_sources_with_reject"] == 1
    assert row["checker_kind"] == "GENERATED_PYTHON_SCRIPT"


def test_cli_flags_low_tpcr(tmp_path, capsys):
    run = tmp_path / "p1"
    run.mkdir()
    (run / "report.json").write_text(json.dumps(_report()))
    out = tmp_path / "s.json"
    assert tool.main([str(tmp_path), "--json", str(out)]) == 0
    summary = json.loads(out.read_text())
    assert summary["flagged_generated"] == [str(run / "report.json")]
    assert abs(summary["generated_tpcr_pooled"] - 2 / 3) < 1e-9
