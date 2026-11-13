"""Stop criteria and quality labels: case floor vs. tiny input spaces."""

from types import SimpleNamespace

from testgen.policies import stop_status
from testgen.reporting.report_builder import build_report

GOOD = {"tpr_label_based": 1.0, "tnr_label_based": 1.0}
COVERED = {"critical_ratio": 1.0, "normal_ratio": 1.0}


def status(case_count, survivors):
    return stop_status(
        GOOD,
        COVERED,
        iteration=1,
        iterations=2,
        case_count=case_count,
        survivor_count=survivors,
        stalled_rounds=0,
        min_iterations=2,
        min_total_cases=18,
        critical_coverage_target=1.0,
        normal_coverage_target=0.9,
        stall_rounds_to_stop=2,
    )


def test_small_suite_that_kills_every_mutant_meets_the_case_floor():
    assert status(case_count=5, survivors=0)["met"] is True


def test_small_suite_with_survivors_still_misses_the_case_floor():
    result = status(case_count=5, survivors=2)
    assert result["minimum_cases"] is False and result["met"] is False


def report_for(stop_met, reasons):
    refinement = SimpleNamespace(
        degradation_reasons=reasons,
        snapshot={"stop_criteria": {"met": stop_met}},
        iteration=1,
        latest={},
        cases=[],
        quarantined=[],
        coverage_state={},
        stop_reason="iteration_limit",
        candidate_contexts={},
    )
    pool = SimpleNamespace(candidates=[], certification_summary={})
    return build_report(
        "p", refinement, pool, {}, {}, {}, {}, judge_workers=1, compile_workers=1, batch_size=1, latency_summary={}
    )


def test_quality_labels_separate_pipeline_failure_from_missed_targets():
    assert report_for(True, [])["quality_status"] == "qualified"
    assert report_for(False, [])["quality_status"] == "below_target"
    assert report_for(True, [{"stage": "oracle"}])["quality_status"] == "degraded"


def test_model_cannot_claim_the_reserved_official_sample_family():
    from testgen.generation.cases import CaseGenerationService as OllamaCaseGenerator

    rows = OllamaCaseGenerator._valid_rows(
        [
            {"input": "2 7\na a\n", "family": "official-sample"},
            {"input": "1\n", "family": "Official-Sample "},
            {"input": "3\n", "family": "boundary"},
        ],
        10,
    )
    assert [row["family"] for row in rows] == ["llm", "llm", "boundary"]
