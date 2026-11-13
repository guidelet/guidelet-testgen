"""Model-family handling of the QLoRA trainer, without loading any model."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "finetune" / "scripts"))
import train_qlora  # noqa: E402


@pytest.mark.parametrize("model_id, family", [
    ("google/gemma-4-E4B-it", "gemma4"),
    ("Qwen/Qwen2.5-Coder-7B-Instruct", "qwen2"),
    ("meta-llama/Llama-3.1-8B-Instruct", "llama3"),
    ("ByteDance-Seed/Seed-Coder-8B-Instruct", "seed_coder"),
    ("deepseek-ai/deepseek-coder-6.7b-instruct", "deepseek_coder"),
])
def test_detect_family(model_id, family):
    assert train_qlora.detect_family(model_id) == family


def test_unknown_family_is_rejected():
    with pytest.raises(ValueError, match="--model-family"):
        train_qlora.detect_family("org/some-model")


class FakeTokenizer:
    """Plain-text chat template: role tags, generation prompt is a prefix."""

    def __init__(self):
        self.calls = []
        self.padding_side = "left"

    def apply_chat_template(self, messages, tokenize, add_generation_prompt, **kwargs):
        self.calls.append(kwargs)
        text = "".join(f"<{m['role']}>{m['content']}</{m['role']}>" for m in messages)
        return text + ("<assistant>" if add_generation_prompt else "")

    def __call__(self, text, add_special_tokens=False):
        ids = [ord(ch) for ch in text]
        return {"input_ids": ids, "attention_mask": [1] * len(ids)}


def test_text_family_masks_prompt_and_passes_no_thinking_kwarg():
    tokenizer = FakeTokenizer()
    collator = train_qlora.CompletionOnlyCollator(tokenizer, 4096, "error", "qwen2")
    assert collator.tokenizer is tokenizer and tokenizer.padding_side == "right"
    item = collator.encode(
        {
            "id": "x",
            "prompt": [{"role": "user", "content": "q"}],
            "completion": [{"role": "assistant", "content": "{}"}],
        }
    )
    assert all(kwargs == {} for kwargs in tokenizer.calls)
    supervised = "".join(chr(t) for t, label in zip(item["input_ids"], item["labels"], strict=False) if label != -100)
    assert supervised == "{}</assistant>"


def test_seed_coder_is_its_own_family_and_masks_like_text_families():
    assert "seed_coder" in train_qlora.FAMILIES
    tokenizer = FakeTokenizer()
    collator = train_qlora.CompletionOnlyCollator(tokenizer, 4096, "error", "seed_coder")
    item = collator.encode({
        "id": "x",
        "prompt": [{"role": "user", "content": "q"}],
        "completion": [{"role": "assistant", "content": "{}"}],
    })
    assert all(kwargs == {} for kwargs in tokenizer.calls)
    supervised = "".join(chr(t) for t, label in zip(item["input_ids"], item["labels"]) if label != -100)
    assert supervised == "{}</assistant>"
