"""Compare base and fine-tuned Gemma generations on held-out JSON tasks.

The evaluator deliberately uses deterministic greedy decoding and sends the
exact prompt stored in the test split.  It reports syntax/contract metrics in
addition to exact match, because several different testcase sets may be valid.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any


DEFAULT_IDS = (
    "sha256:4ab0fa1946ae73df5d368ac275d87ce8cf24550b75f4d25059764ebb989f9bec",
    "sha256:66b6bae65f83a72e46362d4d676e8e0f0ace0e0e55f2ab10141a1f8e00634d71",
    "sha256:5ba2d43b694b64e44e687b2d4bb69b4b48fcc9282daf0ebbf4466a60b7257cb0",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-file", type=Path, default=os.environ.get("EVAL_TEST_FILE"))
    parser.add_argument("--adapter-dir", type=Path, default=os.environ.get("EVAL_ADAPTER_DIR"))
    parser.add_argument("--output-file", type=Path, default=os.environ.get("EVAL_OUTPUT_FILE"))
    parser.add_argument("--model-id", default="google/gemma-4-E4B-it")
    parser.add_argument("--ids", nargs="*", default=list(DEFAULT_IDS))
    parser.add_argument("--max-new-tokens", type=int, default=1024)
    # ``colab exec`` evaluates the file inside an IPython kernel whose own
    # ``-f kernel.json`` arguments remain in sys.argv.
    args, _unknown = parser.parse_known_args()
    missing = [
        name for name in ("test_file", "adapter_dir", "output_file")
        if getattr(args, name) is None
    ]
    if missing:
        parser.error(
            "missing required paths (pass flags or matching EVAL_* environment variables): "
            + ", ".join(missing)
        )
    return args


def read_rows(path: Path, selected_ids: list[str]) -> list[dict[str, Any]]:
    selected = set(selected_ids)
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if row.get("id") in selected:
                rows.append(row)
    by_id = {row["id"]: row for row in rows}
    missing = [row_id for row_id in selected_ids if row_id not in by_id]
    if missing:
        raise ValueError(f"Missing selected test IDs: {missing}")
    return [by_id[row_id] for row_id in selected_ids]


def render_prompt(processor: Any, messages: list[dict[str, str]]) -> str:
    return processor.apply_chat_template(
        messages,
        tokenize=False,
        add_generation_prompt=True,
        enable_thinking=False,
    )


def extract_json(text: str) -> tuple[dict[str, Any] | None, str | None]:
    cleaned = text.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", cleaned, re.DOTALL)
    if fenced:
        cleaned = fenced.group(1).strip()
    decoder = json.JSONDecoder()
    starts = [match.start() for match in re.finditer(r"\{", cleaned)]
    for start in starts:
        try:
            value, end = decoder.raw_decode(cleaned[start:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and not cleaned[start + end :].strip():
            return value, None
    return None, "No single complete JSON object found"


def _valid_input_parts(parts: Any) -> bool:
    if not isinstance(parts, list) or not parts:
        return False
    for part in parts:
        if isinstance(part, str):
            continue
        if not isinstance(part, dict):
            return False
        if set(part) == {"text", "repeat"}:
            if not (
                isinstance(part["text"], str)
                and isinstance(part["repeat"], int)
                and not isinstance(part["repeat"], bool)
                and 1 <= part["repeat"] <= 200_000
            ):
                return False
        elif set(part) == {"start", "step", "count", "separator"}:
            if not (
                all(isinstance(part[key], int) and not isinstance(part[key], bool)
                    for key in ("start", "step", "count"))
                and 1 <= part["count"] <= 200_000
                and isinstance(part["separator"], str)
            ):
                return False
        else:
            return False
    return True


def _valid_case(case: Any, adaptive: bool) -> bool:
    if not isinstance(case, dict):
        return False
    has_input = isinstance(case.get("input"), str)
    has_parts = _valid_input_parts(case.get("input_parts"))
    base_ok = (
        has_input != has_parts
        and isinstance(case.get("family"), str)
        and isinstance(case.get("coverage_tags"), list)
        and all(isinstance(tag, str) for tag in case.get("coverage_tags", []))
        and not any(key in case for key in ("output", "expected", "expected_output"))
    )
    if not adaptive:
        return base_ok
    return base_ok and (
        isinstance(case.get("target_solution_ids"), list)
        and all(isinstance(item, str) for item in case.get("target_solution_ids", []))
        and all(isinstance(case.get(key), str) for key in (
            "hypothesis_id",
            "predicted_expected",
            "predicted_candidate_output",
            "reason_for_difference",
        ))
    )


def contract_checks(task: str, value: dict[str, Any] | None) -> dict[str, bool]:
    if value is None:
        return {"json_valid": False, "top_level_contract": False, "contract_valid": False}
    checks: dict[str, bool] = {"json_valid": True}
    if task in {"GENERATE_CASES_BASELINE", "GENERATE_CASES_ADAPTIVE"}:
        cases = value.get("cases")
        requested = value.get("requested_count")
        checks.update({
            "top_level_contract": set(value) == {"requested_count", "rationale", "cases"},
            "requested_count_integer": isinstance(requested, int) and not isinstance(requested, bool),
            "rationale_string": isinstance(value.get("rationale"), str),
            "cases_array": isinstance(cases, list),
            "case_count_matches": isinstance(cases, list) and len(cases) == requested,
            "case_objects_valid": isinstance(cases, list) and all(
                _valid_case(case, task == "GENERATE_CASES_ADAPTIVE") for case in cases
            ),
            "cases_distinct": isinstance(cases, list) and len({
                json.dumps(case.get("input", case.get("input_parts")), sort_keys=True)
                for case in cases if isinstance(case, dict)
            }) == len(cases),
        })
    elif task == "REPAIR_WITNESSES":
        witnesses = value.get("witnesses")
        valid_witnesses = isinstance(witnesses, list) and all(
            isinstance(item, dict)
            and isinstance(item.get("solution_id"), str)
            and isinstance(item.get("candidates"), list)
            and all(
                isinstance(candidate, dict)
                and isinstance(candidate.get("input"), str)
                and isinstance(candidate.get("reasoning"), str)
                for candidate in item.get("candidates", [])
            )
            for item in witnesses
        )
        checks.update({
            "top_level_contract": set(value) == {"witnesses"},
            "witnesses_array": isinstance(witnesses, list),
            "witness_objects_valid": valid_witnesses,
        })
    else:
        checks["top_level_contract"] = False
    checks["contract_valid"] = all(checks.values())
    return checks


def generate(model: Any, tokenizer: Any, prompt: str, max_new_tokens: int, enabled: bool) -> dict[str, Any]:
    import torch

    encoded = tokenizer(prompt, add_special_tokens=False, return_tensors="pt")
    encoded = {key: value.to(model.device) for key, value in encoded.items()}
    adapter_context = contextlib.nullcontext() if enabled else model.disable_adapter()
    torch.cuda.synchronize()
    started = time.perf_counter()
    with torch.inference_mode(), adapter_context:
        output = model.generate(
            **encoded,
            do_sample=False,
            max_new_tokens=max_new_tokens,
            pad_token_id=tokenizer.pad_token_id or tokenizer.eos_token_id,
            eos_token_id=tokenizer.eos_token_id,
        )
    torch.cuda.synchronize()
    elapsed = time.perf_counter() - started
    generated_ids = output[0, encoded["input_ids"].shape[1] :]
    text = tokenizer.decode(generated_ids, skip_special_tokens=True)
    count = int(generated_ids.numel())
    return {
        "text": text,
        "generated_tokens": count,
        "latency_seconds": round(elapsed, 4),
        "tokens_per_second": round(count / elapsed, 3) if elapsed else None,
    }


def save_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    args = parse_args()
    import torch
    from peft import PeftModel
    from transformers import AutoModelForMultimodalLM, AutoProcessor, BitsAndBytesConfig

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU is required")
    rows = read_rows(args.test_file, args.ids)
    processor = AutoProcessor.from_pretrained(args.model_id)
    tokenizer = processor.tokenizer
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    quantization = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=dtype,
        bnb_4bit_quant_storage=dtype,
    )
    base = AutoModelForMultimodalLM.from_pretrained(
        args.model_id,
        dtype=dtype,
        quantization_config=quantization,
        device_map={"": 0},
        low_cpu_mem_usage=True,
    )
    model = PeftModel.from_pretrained(base, str(args.adapter_dir), is_trainable=False)
    model.eval()

    report: dict[str, Any] = {
        "model_id": args.model_id,
        "adapter_dir": str(args.adapter_dir),
        "decoding": {"strategy": "greedy", "max_new_tokens": args.max_new_tokens, "thinking": False},
        "gpu": torch.cuda.get_device_name(0),
        "samples": [],
    }
    save_report(args.output_file, report)
    for index, row in enumerate(rows, 1):
        task = row["task_type"]
        prompt = render_prompt(processor, row["prompt"])
        target = json.loads(row["completion"][0]["content"])
        sample: dict[str, Any] = {
            "id": row["id"],
            "problem_id": row.get("problem_id"),
            "task_type": task,
            "prompt": row["prompt"],
            "target": target,
            "results": {},
        }
        for label, enabled in (("base", False), ("fine_tuned", True)):
            print(f"[{index}/{len(rows)}] {task} {label}", flush=True)
            result = generate(model, tokenizer, prompt, args.max_new_tokens, enabled)
            parsed, parse_error = extract_json(result["text"])
            checks = contract_checks(task, parsed)
            result.update({
                "parsed": parsed,
                "parse_error": parse_error,
                "checks": checks,
                "exact_json_match": parsed == target,
            })
            sample["results"][label] = result
            report["samples"] = [*report["samples"], sample] if label == "base" else [
                *report["samples"][:-1], sample
            ]
            save_report(args.output_file, report)

    summary: dict[str, Any] = {}
    for label in ("base", "fine_tuned"):
        results = [sample["results"][label] for sample in report["samples"]]
        summary[label] = {
            "samples": len(results),
            "json_valid": sum(result["checks"]["json_valid"] for result in results),
            "contract_valid": sum(result["checks"]["contract_valid"] for result in results),
            "exact_json_match": sum(result["exact_json_match"] for result in results),
            "mean_latency_seconds": round(sum(result["latency_seconds"] for result in results) / len(results), 4),
            "mean_tokens_per_second": round(sum(result["tokens_per_second"] for result in results) / len(results), 3),
        }
    report["summary"] = summary
    save_report(args.output_file, report)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
