"""Contest limits from immutable problem metadata, before LLM inference."""

from __future__ import annotations

import json
from pathlib import Path


def metadata_limits(problem_dir: Path) -> dict | None:
    path = problem_dir / "metadata.json"
    if not path.is_file():
        return None
    metadata = json.loads(path.read_text(encoding="utf-8"))
    milliseconds = metadata.get("time_limit_ms")
    if milliseconds is None and metadata.get("time_limit_seconds") is not None:
        milliseconds = float(metadata["time_limit_seconds"]) * 1000
    memory_kb = metadata.get("memory_limit_kb")
    if memory_kb is None and metadata.get("memory_limit_mb") is not None:
        memory_kb = float(metadata["memory_limit_mb"]) * 1024
    if milliseconds is None or memory_kb is None:
        return None
    seconds = float(milliseconds) / 1000
    mebibytes = float(memory_kb) / 1024
    if not 0.1 <= seconds <= 60 or not 32 <= mebibytes <= 4096:
        raise ValueError(f"Unsupported resource limits in {path}: {seconds}s, {mebibytes}MiB")
    return {
        "time_limit_seconds": seconds,
        "memory_limit_mb": mebibytes,
        "source": str(path),
        "reasoning": "Explicit problem metadata",
    }
