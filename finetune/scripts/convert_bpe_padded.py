"""Run llama.cpp's convert_hf_to_gguf.py with the padded BPE vocab path.

DeepSeek-Coder 6.7B pads its embedding matrix to ``vocab_size`` (32256) while
the tokenizer defines 32022 tokens. llama.cpp's Llama converter picks
``LlamaHfVocab`` for it, which does not pad, so the GGUF fails to load
("token_embd.weight has wrong shape"). ``_set_vocab_gpt2`` pads the vocab to
``vocab_size`` with [PAD] tokens and uses the registered deepseek-coder
pre-tokenizer, which is how llama.cpp converts this family.

The pre-tokenizer is named explicitly: transformers 5 loads this tokenizer
with a Metaspace pre-tokenizer instead of the regex splits in its
tokenizer.json, so llama.cpp's hash check cannot recognise it. The caller must
place the hub's original tokenizer.json in the model directory.

Usage: convert_bpe_padded.py LLAMA_CPP_DIR PRE_TOKENIZER <convert_hf_to_gguf.py arguments>
"""
import sys
from pathlib import Path


def main() -> None:
    llama_cpp = Path(sys.argv[1]).resolve()
    sys.path[:0] = [str(llama_cpp), str(llama_cpp / "gguf-py")]
    pre_tokenizer = sys.argv[2]
    sys.argv = [str(llama_cpp / "convert_hf_to_gguf.py"), *sys.argv[3:]]
    import convert_hf_to_gguf as converter
    from conversion import base, llama

    llama.LlamaModel.set_vocab = lambda self: self._set_vocab_gpt2()
    base.TextModel.get_vocab_base_pre = lambda self, tokenizer: pre_tokenizer
    converter.main()


if __name__ == "__main__":
    main()
