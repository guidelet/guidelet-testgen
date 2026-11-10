"""Reproducibility metadata recorded with every finished pipeline report."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path


def _command(*args: str) -> str | None:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=8, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def _hash_file(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _source_tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    paths = [root / "main.py", root / "scripts" / "remote_judge_worker.py"]
    paths.extend((root / "src" / "testgen").rglob("*.py"))
    paths.extend((root / "docker").glob("Dockerfile*"))
    for path in sorted(path for path in paths if path.is_file()):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def capture_provenance(root: Path, run_config: dict, *, judge_host: str | None = None) -> dict:
    root = root.resolve()
    commit = _command("git", "-C", str(root), "rev-parse", "HEAD")
    dirty = _command("git", "-C", str(root), "status", "--porcelain")
    paths = {
        "pipeline.json": Path(run_config["pipeline_config"]),
        "judge.json": Path(run_config["judge_config"]),
        "runtimes.json": Path(run_config["runtime_config"]),
        "sandbox.json": Path(run_config["sandbox_config"]),
    }
    runtime_path = paths["runtimes.json"]
    image_tag = None
    if runtime_path.is_file():
        catalog = json.loads(runtime_path.read_text(encoding="utf-8"))
        image_tag = catalog.get("images", {}).get("main", {}).get("tag")
    image_id = None
    repo_digest = None
    if image_tag:
        prefix = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", judge_host] if judge_host else []
        image_id = _command(*prefix, "docker", "image", "inspect", "--format", "{{.Id}}", image_tag)
        repo_digest = _command(
            *prefix, "docker", "image", "inspect", "--format", '{{join .RepoDigests ","}}', image_tag
        )
        if repo_digest in {"<no value>", "[]", ""}:
            repo_digest = None
    deterministic_backend = run_config.get("model") in {"ollama", "task-router", "llama-server"}
    experiment = run_config.get("experiment")
    provenance = {
        "git_commit": commit,
        "git_dirty": bool(dirty) if dirty is not None else None,
        "source_tree_sha256": _source_tree_hash(root),
        "config_sha256": {name: _hash_file(path) for name, path in paths.items()},
        "model": {
            "backend": run_config.get("model"),
            "name": run_config.get("ollama_model")
            or run_config.get("llama_server_model")
            or run_config.get("claude_model")
            or run_config.get("chatgpt_model"),
            "code_model": run_config.get("code_model"),
            "task_routing": run_config.get("task_routing"),
            "temperature": 0 if deterministic_backend else None,
            "source_generation_temperature": 0.15 if deterministic_backend else None,
            "source_generation_top_p": 0.9 if deterministic_backend else None,
            "source_generation_repeat_penalty": 1.12 if deterministic_backend else None,
            "seed": run_config.get("llm_seed"),
            "max_output_tokens": run_config.get("ollama_max_tokens")
            if run_config.get("model") == "ollama"
            else run_config.get("llama_server_max_tokens") or run_config.get("claude_max_tokens"),
        },
        "options": {
            key: run_config.get(key)
            for key in (
                "iterations",
                "cases_per_round",
                "min_iterations",
                "min_total_cases",
                "top_up_rounds",
                "correct_candidates",
                "wrong_candidates",
                "oracle",
                "oracle_limit",
                "judge",
                "batch_size",
                "judge_workers",
            )
        },
        "judge_image": {"tag": image_tag, "image_id_sha256": image_id, "repo_digest": repo_digest},
    }
    if experiment:
        arm = experiment["arm"]
        # The generic block above describes CLI flags that an arm overrides;
        # replace it so the report cannot show a model that never ran.
        provenance["model"] = {
            "backend": "experiment",
            "arm_id": arm["arm_id"],
            "arm_file": arm.get("source_path"),
            "arm_file_sha256": arm.get("source_sha256"),
            "replicate": experiment.get("replicate", 0),
            "code_provider": arm["code_provider"],
            "test_provider": arm["test_provider"],
            "code_tasks": arm["code_tasks"],
            "test_tasks": arm["test_tasks"],
            "code_decoding": arm["code_decoding"],
            "test_decoding": experiment.get("effective_test_decoding", arm["test_decoding"]),
            "budget": arm["budget"],
            "frozen_mode": arm["frozen_mode"],
            "frozen_code_dir": arm["frozen_code_dir"],
            "fallback": False,
        }
    return provenance
