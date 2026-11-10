"""Compatibility API for existing pipeline callers."""

from testgen.application.run_pipeline import RunPipeline as Pipeline
from testgen.evaluation.metrics import metrics
from testgen.policies import dynamic_case_bounds
from testgen.problem import requires_input_aware_checker, samples
from testgen.suite import case_record, merge_certified_coverage, suite_lock

__all__ = [
    "Pipeline",
    "case_record",
    "dynamic_case_bounds",
    "merge_certified_coverage",
    "metrics",
    "requires_input_aware_checker",
    "samples",
    "suite_lock",
]
