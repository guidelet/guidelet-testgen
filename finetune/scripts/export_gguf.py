"""Export a base model, or base + QLoRA adapter, to one GGUF for llama-server.

Every CH2 local arm is served the same way: llama.cpp ``llama-server`` with the
same build, the same quantization (default Q8_0) and ``--jinja`` so the chat
template embedded in the GGUF (the one used in training) is applied.  Base and
fine-tuned arms of a family go through this exact script so that the only
difference between them is the adapter.

    python finetune/scripts/export_gguf.py --model-id Qwen/Qwen2.5-Coder-7B-Instruct \
        --adapter finetune/artifacts/qwen2.5-coder-7b-v2/final_adapter \
        --llama-cpp ~/llama.cpp --out finetune/gguf/qwen2.5-coder-7b-ft-q8_0.gguf

Merging is done in bf16 on the full-precision base (not on the 4-bit training
copy), then llama.cpp's converter quantizes once.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from train_qlora import FAMILIES, detect_family  # noqa: E402


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def merged_checkpoint(model_id: str, revision: str | None, adapter: Path | None,
                      family: str, destination: Path) -> Path:
    """Write an HF checkpoint (merged when an adapter is given) and return it."""
    import torch
    from transformers import (AutoModelForCausalLM, AutoModelForMultimodalLM,
                              AutoProcessor, AutoTokenizer)
    model_class = AutoModelForMultimodalLM if family == "gemma4" else AutoModelForCausalLM
    model = model_class.from_pretrained(model_id, revision=revision, dtype=torch.bfloat16,
                                        low_cpu_mem_usage=True)
    if adapter is not None:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, str(adapter)).merge_and_unload()
    model.save_pretrained(destination, safe_serialization=True)
    loader = AutoProcessor if family == "gemma4" else AutoTokenizer
    loader.from_pretrained(model_id, revision=revision).save_pretrained(destination)
    if family in BPE_PADDED_FAMILIES:
        # transformers 5 re-saves DeepSeek-Coder's tokenizer.json with a
        # Metaspace pre-tokenizer, which tokenizes differently from the hub
        # file. Keep the published tokenizer files instead.
        from huggingface_hub import hf_hub_download
        for name in ("tokenizer.json", "tokenizer_config.json"):
            original = hf_hub_download(model_id, name, revision=revision)
            (destination / name).write_bytes(Path(original).read_bytes())
    return destination


# Families whose embedding matrix is padded past the tokenizer's vocabulary and
# whose GGUF must use llama.cpp's padded BPE vocab path (see
# convert_bpe_padded.py), mapped to their llama.cpp pre-tokenizer name.
BPE_PADDED_FAMILIES = {"deepseek_coder": "deepseek-coder"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--model-revision")
    parser.add_argument("--model-family", choices=("auto", *FAMILIES), default="auto")
    parser.add_argument("--adapter", type=Path, help="final_adapter dir; omit for the base arm")
    parser.add_argument("--llama-cpp", type=Path, required=True,
                        help="llama.cpp checkout containing convert_hf_to_gguf.py")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--outtype", default="q8_0", choices=("q8_0", "bf16", "f16"))
    parser.add_argument("--work-dir", type=Path, help="keep the merged HF checkpoint here")
    args = parser.parse_args(argv)
    family = detect_family(args.model_id) if args.model_family == "auto" else args.model_family
    converter = args.llama_cpp / "convert_hf_to_gguf.py"
    if not converter.is_file():
        parser.error(f"{converter} not found")
    if args.adapter is not None and not (args.adapter / "adapter_config.json").is_file():
        parser.error(f"{args.adapter} is not a PEFT adapter directory")
    if args.out.exists():
        parser.error(f"{args.out} exists; refusing to overwrite an exported arm")
    args.out.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as temporary:
        work = args.work_dir or Path(temporary) / "merged"
        work.mkdir(parents=True, exist_ok=True)
        merged_checkpoint(args.model_id, args.model_revision, args.adapter, family, work)
        convert = [sys.executable, str(converter)]
        if family in BPE_PADDED_FAMILIES:
            convert = [sys.executable, str(Path(__file__).resolve().parent / "convert_bpe_padded.py"),
                       str(args.llama_cpp), BPE_PADDED_FAMILIES[family]]
        subprocess.run([*convert, str(work), "--outfile", str(args.out),
                        "--outtype", args.outtype], check=True)
    llama_commit = subprocess.run(["git", "-C", str(args.llama_cpp), "rev-parse", "HEAD"],
                                  capture_output=True, text=True).stdout.strip() or None
    manifest = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "model_id": args.model_id, "model_revision": args.model_revision,
        "model_family": family,
        "adapter": str(args.adapter) if args.adapter else None,
        "adapter_sha256": (sha256_file(args.adapter / "adapter_model.safetensors")
                           if args.adapter and (args.adapter / "adapter_model.safetensors").is_file()
                           else None),
        "outtype": args.outtype, "llama_cpp_commit": llama_commit,
        "gguf": str(args.out), "gguf_sha256": sha256_file(args.out),
    }
    args.out.with_suffix(".export.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
