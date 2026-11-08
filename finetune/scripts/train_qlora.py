"""Train a completion-only QLoRA adapter for one supported model family.

Families: ``gemma4`` (Gemma 4 E4B IT, multimodal processor, thinking forced
off), ``qwen2`` (Qwen2.5 / Qwen2.5-Coder instruct), ``llama3`` (Llama 3.x
instruct) and ``seed_coder`` (ByteDance Seed-Coder instruct).  Every family uses the same loss mask, quantization and optimizer,
so the CH2 comparison differs only in base weights and chat template.

Originally designed for a single Kaggle T4.  The script deliberately avoids
``device_map='auto'`` and does not save the very large tied embeddings/LM head,
because the dataset adds no new tokens.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
from collections import Counter
from pathlib import Path
from typing import Any


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{path}:{line_number}: invalid JSON: {error}") from error
            if not isinstance(row, dict):
                raise ValueError(f"{path}:{line_number}: row must be an object")
            rows.append(row)
    return rows


def _filter_rows(
    rows: list[dict[str, Any]],
    *,
    tiers: set[str],
    tasks: set[str] | None,
    limit: int | None,
    seed: int,
) -> list[dict[str, Any]]:
    filtered = [
        row for row in rows
        if row.get("tier") in tiers
        and (tasks is None or row.get("task_type") in tasks)
    ]
    if limit is not None and len(filtered) > limit:
        rng = random.Random(seed)
        rng.shuffle(filtered)
        filtered = filtered[:limit]
    return filtered


def _validate_dataset_contract(
    train_rows: list[dict[str, Any]],
    eval_rows: list[dict[str, Any]],
) -> None:
    if not train_rows:
        raise ValueError("No training rows remain after filtering")
    if not eval_rows:
        raise ValueError("No validation rows remain after filtering")
    train_groups = {row.get("problem_group") for row in train_rows}
    eval_groups = {row.get("problem_group") for row in eval_rows}
    overlap = train_groups & eval_groups
    if overlap:
        raise ValueError(f"problem-group leakage between train/eval: {len(overlap)}")
    ids = set()
    for row in [*train_rows, *eval_rows]:
        row_id = row.get("id")
        if not isinstance(row_id, str) or not row_id:
            raise ValueError("Every row must have a non-empty id")
        if row_id in ids:
            raise ValueError(f"Duplicate dataset id: {row_id}")
        ids.add(row_id)
        prompt, completion = row.get("prompt"), row.get("completion")
        if not isinstance(prompt, list) or not prompt:
            raise ValueError(f"{row_id}: prompt must be a non-empty message list")
        if not isinstance(completion, list) or len(completion) != 1:
            raise ValueError(f"{row_id}: completion must contain exactly one message")
        message = completion[0]
        if message.get("role") != "assistant" or not isinstance(message.get("content"), str):
            raise ValueError(f"{row_id}: invalid assistant completion")
        try:
            parsed = json.loads(message["content"])
        except json.JSONDecodeError as error:
            raise ValueError(f"{row_id}: completion is not JSON: {error}") from error
        if not isinstance(parsed, dict):
            raise ValueError(f"{row_id}: completion JSON must be an object")


FAMILIES = ("gemma4", "qwen2", "llama3", "seed_coder", "deepseek_coder")


def detect_family(model_id: str) -> str:
    lowered = model_id.lower()
    if "gemma-4" in lowered or "gemma4" in lowered:
        return "gemma4"
    if "seed-coder" in lowered or "seed_coder" in lowered:
        # Seed-Coder reuses the Llama architecture but ships its own chat
        # template and pad token, so it must be matched before llama3.
        return "seed_coder"
    if "deepseek-coder" in lowered or "deepseek_coder" in lowered:
        # DeepSeek-Coder is Llama-architecture with its own chat template.
        return "deepseek_coder"
    if "qwen2" in lowered:
        return "qwen2"
    if "llama-3" in lowered or "llama3" in lowered:
        return "llama3"
    raise ValueError(
        f"cannot infer model family from {model_id!r}; pass --model-family "
        f"({', '.join(FAMILIES)})"
    )


def _render(processor, messages: list[dict[str, str]], *, generation_prompt: bool,
            family: str = "gemma4") -> str:
    if family != "gemma4":
        # Qwen2.5, Llama 3.x and Seed-Coder templates have no thinking switch.  Llama 3.1
        # injects a fixed "Today Date" into the system turn; llama-server
        # renders the same default, so training and serving still agree.
        return processor.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=generation_prompt,
        )
    try:
        return processor.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=generation_prompt,
            enable_thinking=False,
        )
    except TypeError as error:
        raise RuntimeError(
            "Installed Transformers/processor does not accept enable_thinking. "
            "Use the pinned fine-tune requirements; never silently train with "
            "thinking enabled."
        ) from error


class CompletionOnlyCollator:
    """Render chat turns and mask every token before the answer body."""

    def __init__(self, processor, max_length: int, overlong_policy: str,
                 family: str = "gemma4"):
        self.processor = processor
        self.family = family
        # Gemma 4 uses a multimodal processor; text-only families pass the
        # tokenizer itself.
        self.tokenizer = getattr(processor, "tokenizer", processor)
        self.max_length = max_length
        self.overlong_policy = overlong_policy
        self.tokenizer.padding_side = "right"

    def encode(self, example: dict[str, Any]) -> dict[str, Any] | None:
        prompt_messages = example["prompt"]
        completion_messages = example["completion"]
        prompt_text = _render(
            self.processor, prompt_messages, generation_prompt=True,
            family=self.family,
        )
        full_text = _render(
            self.processor,
            [*prompt_messages, *completion_messages],
            generation_prompt=False,
            family=self.family,
        )
        prompt_ids = self.tokenizer(
            prompt_text, add_special_tokens=False
        )["input_ids"]
        full = self.tokenizer(full_text, add_special_tokens=False)
        input_ids = full["input_ids"]
        attention_mask = full["attention_mask"]
        if input_ids[:len(prompt_ids)] != prompt_ids:
            raise ValueError(
                f"{example.get('id')}: rendered generation prompt is not a prefix "
                "of the full conversation; refusing an unsafe loss mask"
            )
        if len(input_ids) > self.max_length:
            if self.overlong_policy == "drop":
                return None
            raise ValueError(
                f"{example.get('id')}: {len(input_ids)} tokens exceeds "
                f"max_length={self.max_length}; compact data or pass "
                "--overlong-policy drop"
            )
        if len(input_ids) <= len(prompt_ids):
            raise ValueError(f"{example.get('id')}: completion contains zero tokens")
        labels = [-100] * len(prompt_ids) + input_ids[len(prompt_ids):]
        if not any(label != -100 for label in labels):
            raise ValueError(f"{example.get('id')}: assistant loss mask is empty")
        return {
            "input_ids": input_ids,
            "attention_mask": attention_mask,
            "labels": labels,
            "id": example.get("id"),
        }

    def __call__(self, examples: list[dict[str, Any]]) -> dict[str, Any]:
        import torch

        encoded = []
        for example in examples:
            item = self.encode(example)
            if item is not None:
                encoded.append(item)
        if not encoded:
            raise ValueError("The whole batch was dropped as overlong")
        batch = self.tokenizer.pad(
            {
                "input_ids": [item["input_ids"] for item in encoded],
                "attention_mask": [item["attention_mask"] for item in encoded],
            },
            padding=True,
            pad_to_multiple_of=8,
            return_tensors="pt",
        )
        labels = torch.full_like(batch["input_ids"], -100)
        for index, item in enumerate(encoded):
            length = len(item["labels"])
            labels[index, :length] = torch.tensor(item["labels"], dtype=torch.long)
        batch["labels"] = labels
        return batch


def _length_profile(rows, collator: CompletionOnlyCollator) -> tuple[list[dict], dict]:
    kept = []
    lengths = []
    dropped = []
    for row in rows:
        encoded = collator.encode(row)
        if encoded is None:
            dropped.append(row["id"])
            continue
        lengths.append(len(encoded["input_ids"]))
        kept.append(row)
    ordered = sorted(lengths)

    def percentile(value: float) -> int | None:
        if not ordered:
            return None
        index = min(len(ordered) - 1, max(0, math.ceil(value * len(ordered)) - 1))
        return ordered[index]

    return kept, {
        "count": len(kept),
        "dropped_overlong": len(dropped),
        "dropped_ids": dropped[:20],
        "total_tokens": sum(ordered),
        "min": ordered[0] if ordered else None,
        "p50": percentile(0.50),
        "p90": percentile(0.90),
        "p95": percentile(0.95),
        "p99": percentile(0.99),
        "max": ordered[-1] if ordered else None,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-file", type=Path, required=True)
    parser.add_argument("--validation-file", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--model-id", default="google/gemma-4-E4B-it")
    parser.add_argument("--model-revision", default=None)
    parser.add_argument("--model-family", choices=("auto", *FAMILIES), default="auto")
    parser.add_argument("--tiers", default="gold", help="Comma-separated tiers")
    parser.add_argument("--tasks", default=None, help="Optional comma-separated task types")
    parser.add_argument("--max-train-samples", type=int, default=None)
    parser.add_argument("--max-eval-samples", type=int, default=None)
    parser.add_argument("--max-length", type=int, default=1024)
    parser.add_argument("--overlong-policy", choices=("error", "drop"), default="error")
    parser.add_argument("--lora-r", type=int, default=8)
    parser.add_argument("--lora-alpha", type=int, default=16)
    parser.add_argument("--lora-dropout", type=float, default=0.05)
    parser.add_argument("--learning-rate", type=float, default=1e-4)
    parser.add_argument("--epochs", type=float, default=1.0)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--eval-batch-size", type=int, default=1)
    parser.add_argument("--gradient-accumulation-steps", type=int, default=16)
    parser.add_argument("--warmup-ratio", type=float, default=0.03)
    parser.add_argument("--weight-decay", type=float, default=0.01)
    parser.add_argument("--logging-steps", type=int, default=5)
    parser.add_argument("--eval-steps", type=int, default=50)
    parser.add_argument("--save-steps", type=int, default=50)
    parser.add_argument("--save-total-limit", type=int, default=2)
    parser.add_argument("--seed", type=int, default=3407)
    parser.add_argument("--gradient-checkpointing", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--prepare-kbit", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--optimizer", default="paged_adamw_8bit")
    parser.add_argument("--resume-from-checkpoint", default=None)
    parser.add_argument("--dry-run", action="store_true", help="Render/profile data without loading the model")
    args = parser.parse_args()
    if args.model_family == "auto":
        try:
            args.model_family = detect_family(args.model_id)
        except ValueError as error:
            parser.error(str(error))
    if args.max_length < 256:
        parser.error("max-length must be >= 256")
    if args.lora_r < 1 or args.lora_alpha < 1:
        parser.error("LoRA rank/alpha must be positive")
    return args


def main() -> None:
    args = parse_args()
    # Keep one Kaggle T4 as the predictable v1 execution target unless the user
    # explicitly selected devices before launching the process.
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

    try:
        import torch
        from datasets import Dataset
        from peft import LoraConfig, prepare_model_for_kbit_training
        from transformers import (
            AutoModelForCausalLM, AutoModelForMultimodalLM, AutoProcessor,
            AutoTokenizer, BitsAndBytesConfig,
        )
        from trl import SFTConfig, SFTTrainer
    except ImportError as error:
        raise SystemExit(
            "Missing fine-tune dependencies. Install requirements-finetune.txt"
        ) from error

    tiers = {value.strip() for value in args.tiers.split(",") if value.strip()}
    tasks = (
        {value.strip() for value in args.tasks.split(",") if value.strip()}
        if args.tasks else None
    )
    train_rows = _filter_rows(
        _read_jsonl(args.train_file), tiers=tiers, tasks=tasks,
        limit=args.max_train_samples, seed=args.seed,
    )
    eval_rows = _filter_rows(
        _read_jsonl(args.validation_file), tiers=tiers, tasks=tasks,
        limit=args.max_eval_samples, seed=args.seed + 1,
    )
    _validate_dataset_contract(train_rows, eval_rows)

    family = args.model_family
    if family == "gemma4":
        processor = AutoProcessor.from_pretrained(
            args.model_id, revision=args.model_revision
        )
    else:
        processor = AutoTokenizer.from_pretrained(
            args.model_id, revision=args.model_revision
        )
    tokenizer = getattr(processor, "tokenizer", processor)
    if tokenizer.pad_token is None:
        # Llama 3.1 ships a dedicated right-pad token; never pad with EOS when
        # a real pad token exists (padding is masked from the loss either way).
        vocab = tokenizer.get_vocab()
        tokenizer.pad_token = ("<|finetune_right_pad_id|>"
                               if "<|finetune_right_pad_id|>" in vocab else tokenizer.eos_token)
    collator = CompletionOnlyCollator(
        processor, args.max_length, args.overlong_policy, family
    )
    train_rows, train_profile = _length_profile(train_rows, collator)
    eval_rows, eval_profile = _length_profile(eval_rows, collator)
    if not train_rows or not eval_rows:
        raise ValueError("No rows remain after token-length validation")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    run_config = {
        "model_id": args.model_id,
        "model_revision": args.model_revision,
        "model_family": family,
        "pad_token": tokenizer.pad_token,
        "dataset_versions": sorted({str(row.get("dataset_version")) for row in train_rows}),
        "tiers": sorted(tiers),
        "tasks": sorted(tasks) if tasks else None,
        "max_length": args.max_length,
        "overlong_policy": args.overlong_policy,
        "lora": {
            "r": args.lora_r,
            "alpha": args.lora_alpha,
            "dropout": args.lora_dropout,
        },
        "train_rows": len(train_rows),
        "eval_rows": len(eval_rows),
        "train_tasks": dict(sorted(Counter(row["task_type"] for row in train_rows).items())),
        "eval_tasks": dict(sorted(Counter(row["task_type"] for row in eval_rows).items())),
        "train_length_profile": train_profile,
        "eval_length_profile": eval_profile,
        "thinking": False,
        "learning_rate": args.learning_rate,
        "epochs": args.epochs,
        "effective_batch_size": args.batch_size * args.gradient_accumulation_steps,
        "seed": args.seed,
        # Total tokens per epoch (prompt + completion); report it so equal
        # budgets across families can be checked, not assumed.
        "train_tokens_per_epoch": train_profile["total_tokens"],
        "cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
    }
    (args.output_dir / "run_config.json").write_text(
        json.dumps(run_config, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(run_config, ensure_ascii=False, indent=2))
    if args.dry_run:
        return
    if not torch.cuda.is_available():
        raise RuntimeError("QLoRA training requires a CUDA GPU")

    compute_dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    quantization_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=compute_dtype,
        bnb_4bit_quant_storage=compute_dtype,
    )
    model_class = AutoModelForMultimodalLM if family == "gemma4" else AutoModelForCausalLM
    model = model_class.from_pretrained(
        args.model_id,
        revision=args.model_revision,
        dtype=compute_dtype,
        quantization_config=quantization_config,
        device_map={"": 0},
        low_cpu_mem_usage=True,
    )
    model.config.use_cache = False
    if args.prepare_kbit:
        model = prepare_model_for_kbit_training(
            model,
            use_gradient_checkpointing=args.gradient_checkpointing,
            gradient_checkpointing_kwargs={"use_reentrant": False},
        )

    peft_config = LoraConfig(
        r=args.lora_r,
        lora_alpha=args.lora_alpha,
        lora_dropout=args.lora_dropout,
        bias="none",
        task_type="CAUSAL_LM",
        # PEFT's Gemma 4 defaults target language-model layers.  Text-only
        # families adapt every linear projection (q,k,v,o,gate,up,down) so the
        # adapter capacity is comparable across families.  No special tokens
        # are added, so saving lm_head/embed_tokens is unnecessary.
        target_modules=None if family == "gemma4" else "all-linear",
    )
    training_args = SFTConfig(
        output_dir=str(args.output_dir),
        max_length=args.max_length,
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.eval_batch_size,
        gradient_accumulation_steps=args.gradient_accumulation_steps,
        learning_rate=args.learning_rate,
        warmup_ratio=args.warmup_ratio,
        weight_decay=args.weight_decay,
        lr_scheduler_type="cosine",
        optim=args.optimizer,
        logging_steps=args.logging_steps,
        eval_strategy="steps",
        eval_steps=args.eval_steps,
        save_strategy="steps",
        save_steps=args.save_steps,
        save_total_limit=args.save_total_limit,
        load_best_model_at_end=True,
        metric_for_best_model="eval_loss",
        greater_is_better=False,
        fp16=compute_dtype == torch.float16,
        bf16=compute_dtype == torch.bfloat16,
        gradient_checkpointing=args.gradient_checkpointing,
        gradient_checkpointing_kwargs={"use_reentrant": False},
        max_grad_norm=1.0,
        seed=args.seed,
        data_seed=args.seed,
        report_to="tensorboard",
        remove_unused_columns=False,
        dataset_kwargs={"skip_prepare_dataset": True},
    )
    trainer = SFTTrainer(
        model=model,
        args=training_args,
        train_dataset=Dataset.from_list(train_rows),
        eval_dataset=Dataset.from_list(eval_rows),
        peft_config=peft_config,
        processing_class=processor,
        data_collator=collator,
    )
    trainer.train(resume_from_checkpoint=args.resume_from_checkpoint)
    final_dir = args.output_dir / "final_adapter"
    trainer.save_model(str(final_dir))
    processor.save_pretrained(final_dir)
    metrics = trainer.evaluate()
    (args.output_dir / "final_metrics.json").write_text(
        json.dumps(metrics, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
