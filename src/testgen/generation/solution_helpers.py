"""Pure helpers for solution generation: prompt shaping, payload checks, language names.

Split out of ``solutions.py`` (P11). ``SolutionGenerationService`` exposes each one under
its original static-method name, so existing callers are unchanged.
"""

from __future__ import annotations

import io
import json
import re
import tokenize
from collections import Counter

from testgen.input_recipe import (
    expand_input,
)


def _as_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _prompt_json(value) -> str:
    """Serialize prompt data without readability-only whitespace."""
    return json.dumps(value, ensure_ascii=False)


def _compact_analysis(analysis: dict) -> dict:
    """Keep the complete bounded pipeline model used for code generation."""
    if analysis.get("analysis_source") == "pipeline_test_model":
        keys: tuple[str, ...] = (
            "model_version",
            "checker",
            "sandbox",
            "input_grammar",
            "constraints",
            "variables",
            "relations",
            "output_partitions",
            "sequences",
            "fault_model",
            "coverage_obligations",
            "warnings",
        )
    else:
        keys = (
            "interpretation",
            "constraints",
            "correct_strategies",
            "validator_requirements",
            "warnings",
        )
    return {key: analysis[key] for key in keys if key in analysis}


def _normalize_semantic_probes(value: object) -> list[dict]:
    probes = value if isinstance(value, list) else []
    normalized = []
    for probe in probes[:20]:
        if not isinstance(probe, dict):
            continue
        input_text = probe.get("input")
        has_literal = isinstance(input_text, str) and bool(input_text.strip())
        has_recipe = "input_parts" in probe and probe.get("input_parts") is not None
        if has_literal == has_recipe:
            continue
        if has_recipe:
            try:
                input_text = expand_input(probe["input_parts"])
            except (TypeError, ValueError):
                continue
        if (
            isinstance(input_text, str)
            and input_text.strip()
            and len(input_text) <= 8000
            and isinstance(probe.get("rule"), str)
            and probe["rule"].strip()
            and isinstance(probe.get("expected_valid"), bool)
        ):
            normalized.append(
                {
                    "input": input_text.rstrip() + "\n",
                    "rule": probe["rule"].strip()[:600],
                    "expected_valid": probe["expected_valid"],
                }
            )
    return normalized


def _semantic_rules(analysis: dict) -> list[str]:
    return [
        item
        for key in ("constraints", "relations", "validator_requirements")
        for item in (analysis.get(key, []) if isinstance(analysis.get(key), list) else [analysis.get(key)])
        if isinstance(item, str) and item.strip()
    ]


def _accepted_candidate_summary(payload: dict) -> dict:
    """Describe accepted candidates without resending their complete source."""
    rows = []
    for row in payload.get("correct", []):
        if not isinstance(row, dict):
            continue
        rows.append(
            {
                key: row.get(key)
                for key in (
                    "language",
                    "strategy_id",
                    "approach",
                    "time_complexity",
                    "space_complexity",
                )
                if key in row
            }
        )
    return {
        "correct": rows,
        "validator_already_available": bool(str(payload.get("validator_python", "")).strip()),
        "warnings": payload.get("warnings", [])[-5:],
    }


def _compact_mutant_rejection(item: dict) -> dict:
    """Retain actionable failure evidence while dropping source/sample blobs."""
    keys = (
        "solution_id",
        "strategy_id",
        "bug_class",
        "failure_condition",
        "witness_input",
        "reason",
        "validator_verdict",
        "reference_expected",
        "candidate_verdict",
        "candidate_actual",
        "generation_batch",
        "bug_origin",
        "parent_ac_id",
        "mutation_operator",
        "target_behavior",
        "sample_preservation_reason",
    )
    compact = {key: item.get(key) for key in keys if key in item}
    samples = item.get("official_samples", [])
    if isinstance(samples, list):
        compact_samples = []
        for sample in samples:
            if not isinstance(sample, dict) or sample.get("accepted", True):
                continue
            compact_samples.append(
                {
                    key: sample.get(key)
                    for key in (
                        "sample",
                        "input",
                        "expected",
                        "verdict",
                        "actual",
                    )
                    if key in sample
                }
            )
        if compact_samples:
            compact["failed_official_samples"] = compact_samples[:2]
    attempts = item.get("witness_attempts", [])
    if isinstance(attempts, list) and attempts:
        compact["recent_witness_attempts"] = [
            {
                key: attempt.get(key)
                for key in (
                    "witness_input",
                    "reason",
                    "validator_verdict",
                    "reference_expected",
                    "candidate_verdict",
                    "candidate_actual",
                )
                if key in attempt
            }
            for attempt in attempts[-2:]
            if isinstance(attempt, dict)
        ]
    return compact


def _fingerprint(language: str, code: str) -> tuple[str, str]:
    # Ignore comments in Python so the same mutation cannot bypass duplicate
    # detection merely by adding a comment. Preserve significant indentation.
    if language == "Python":
        try:
            tokens = tokenize.generate_tokens(io.StringIO(code).readline)
            code = tokenize.untokenize(
                (token.type, token.string) for token in tokens if token.type not in {tokenize.COMMENT, tokenize.NL}
            )
        except (IndentationError, tokenize.TokenError):
            pass
    # Ignore trailing whitespace and surrounding blank lines.
    normalized = "\n".join(line.rstrip() for line in code.strip().splitlines())
    return language, normalized


def _source_quality_error(language: str, code: str) -> str | None:
    """Reject obvious decoder loops before spending compile/sample slots."""
    stripped_lines = [line.strip() for line in code.splitlines() if line.strip()]
    substantive = [
        line for line in stripped_lines if len(line) >= 20 and line not in {"public:", "private:", "protected:"}
    ]
    if substantive:
        repeated_line, occurrences = Counter(substantive).most_common(1)[0]
        if occurrences >= 8:
            excerpt = repeated_line[:100]
            return f"decoder repetition loop: one substantive line appears {occurrences} times ({excerpt!r})"

    longest_run = 1
    current_run = 1
    for previous, current in zip(stripped_lines, stripped_lines[1:], strict=False):
        if current == previous:
            current_run += 1
            longest_run = max(longest_run, current_run)
        else:
            current_run = 1
    if longest_run >= 5:
        return f"decoder repetition loop: {longest_run} identical consecutive lines"

    if language == "Python":
        try:
            compile(code, "<generated-solution>", "exec")
        except (SyntaxError, ValueError, TypeError) as error:
            if isinstance(error, SyntaxError):
                return f"invalid Python syntax: {error.msg} at line {error.lineno}"
            return f"invalid Python source: {error}"
    return None


def _canonical_language(value: object) -> object:
    aliases = {
        "c": "C",
        "c11": "C",
        "gnu11": "C",
        "cpp": "C++",
        "cxx": "C++",
        "c++": "C++",
        "c++11": "C++",
        "c++14": "C++",
        "c++17": "C++",
        "c++20": "C++",
        "java": "Java",
        "java17": "Java",
        "java 17": "Java",
        "python": "Python",
        "python3": "Python",
        "python 3": "Python",
        "py": "Python",
    }
    return aliases.get(str(value).strip().casefold(), value)


def _validator_syntax_error(source: str) -> str | None:
    """Return a concise error when generated validator code is not Python 3."""
    try:
        compile(source, "<generated-validator>", "exec")
    except (SyntaxError, ValueError, TypeError) as error:
        if isinstance(error, SyntaxError):
            location = f"line {error.lineno}"
            if error.offset is not None:
                location += f", column {error.offset}"
            return f"{error.msg} ({location})"
        return str(error)
    return None


def _input_contract(statement: str) -> str:
    """Return the input-format section without resending the whole problem."""
    headings = list(re.finditer(r"(?m)^[ \t]*#{1,6}[ \t]+([^\r\n]+)", statement))
    sections = []
    for index, match in enumerate(headings):
        label = " ".join(match.group(1).strip().casefold().split())
        if label not in {"input", "đầu vào", "dữ liệu vào", "constraints", "ràng buộc", "giới hạn"}:
            continue
        end = headings[index + 1].start() if index + 1 < len(headings) else len(statement)
        sections.append(statement[match.start() : end].strip())
    return "\n\n".join(sections)[:6000] if sections else statement[:4000]


def _problem_core(statement: str) -> str:
    """Drop examples/explanations already exercised by certification."""
    sample_heading = re.search(
        r"(?im)^[ \t]*#{1,6}[ \t]+(?:ví dụ|examples?|samples?)\b",
        statement,
    )
    core = statement[: sample_heading.start()] if sample_heading else statement
    return core.strip()[:6000]
