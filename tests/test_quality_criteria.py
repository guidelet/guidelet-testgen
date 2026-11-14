"""Stop criteria and quality labels: no default case floor."""
from types import SimpleNamespace

from testgen.policies import stop_status
from testgen.reporting.report_builder import build_report

GOOD = {"tpr_label_based": 1.0, "tnr_label_based": 1.0}
COVERED = {"critical_ratio": 1.0, "normal_ratio": 1.0}


def status(case_count, survivors):
    return stop_status(GOOD, COVERED, iteration=1, iterations=2, case_count=case_count,
                       survivor_count=survivors, stalled_rounds=0, min_iterations=2,
                       min_total_cases=18, critical_coverage_target=1.0,
                       normal_coverage_target=0.9, stall_rounds_to_stop=2)


def test_there_is_no_default_case_floor():
    # Default pipeline config: min_total_cases = 1, so suite size never blocks.
    result = stop_status(GOOD, COVERED, iteration=1, iterations=2, case_count=5,
                         survivor_count=0, stalled_rounds=0, min_iterations=2,
                         min_total_cases=1, critical_coverage_target=1.0,
                         normal_coverage_target=0.9, stall_rounds_to_stop=2)
    assert result["minimum_cases"] is True and result["met"] is True


def test_explicit_floor_is_still_honoured_when_opted_in():
    assert status(case_count=5, survivors=0)["minimum_cases"] is False
    assert status(case_count=18, survivors=0)["met"] is True


def report_for(stop_met, reasons):
    refinement = SimpleNamespace(
        degradation_reasons=reasons, snapshot={"stop_criteria": {"met": stop_met}},
        iteration=1, latest={}, cases=[], quarantined=[], coverage_state={},
        stop_reason="iteration_limit", candidate_contexts={})
    pool = SimpleNamespace(candidates=[], certification_summary={})
    return build_report("p", refinement, pool, {}, {}, {}, {}, judge_workers=1,
                        compile_workers=1, batch_size=1, latency_summary={})


def test_quality_labels_separate_pipeline_failure_from_missed_targets():
    assert report_for(True, [])["quality_status"] == "qualified"
    assert report_for(False, [])["quality_status"] == "below_target"
    assert report_for(True, [{"stage": "oracle"}])["quality_status"] == "degraded"


def test_model_cannot_claim_the_reserved_official_sample_family():
    from testgen.generation.cases import CaseGenerationService as OllamaCaseGenerator
    rows = OllamaCaseGenerator._valid_rows([
        {"input": "2 7\na a\n", "family": "official-sample"},
        {"input": "1\n", "family": "Official-Sample "},
        {"input": "3\n", "family": "boundary"},
    ], 10)
    assert [row["family"] for row in rows] == ["llm", "llm", "boundary"]
