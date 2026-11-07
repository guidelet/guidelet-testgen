"""Validate and package a certified JSONL dataset for Kaggle upload."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
HOLDOUT_PATH = ROOT / "config" / "evaluation_holdout_50.json"
TRAIN_EXCLUSIONS_PATH = ROOT / "config" / "train_exclusions.json"
REQUIRED_FILES = (
    "train.jsonl",
    "validation.jsonl",
    "test.jsonl",
    "dataset_manifest.json",
    "splits.json",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_rows(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{path}:{line_number}: invalid JSON") from error
            if not isinstance(row, dict):
                raise ValueError(f"{path}:{line_number}: row must be an object")
            rows.append(row)
    return rows


def train_excluded_ids() -> set[str]:
    if not TRAIN_EXCLUSIONS_PATH.is_file():
        return set()
    return set(json.loads(TRAIN_EXCLUSIONS_PATH.read_text(encoding="utf-8"))["problem_ids"])


def _validate_source(source: Path) -> dict[str, Any]:
    holdout = json.loads(HOLDOUT_PATH.read_text(encoding="utf-8"))
    holdout_ids = {row["problem_id"] for row in holdout["problems"]} | train_excluded_ids()
    missing = [name for name in REQUIRED_FILES if not (source / name).is_file()]
    if missing:
        raise FileNotFoundError("Missing dataset files: " + ", ".join(missing))

    split_rows = {
        split: _read_rows(source / f"{split}.jsonl")
        for split in ("train", "validation", "test")
    }
    ids: set[str] = set()
    groups: dict[str, set[str]] = {}
    tier_counts: Counter[str] = Counter()
    task_counts: Counter[str] = Counter()
    for split, rows in split_rows.items():
        groups[split] = set()
        for row in rows:
            if row.get("problem_id") in holdout_ids:
                raise ValueError(f"Evaluation holdout leaked into {split}: {row['problem_id']}")
            row_id = row.get("id")
            group = row.get("problem_group")
            if not isinstance(row_id, str) or not row_id:
                raise ValueError(f"{split}: row without a valid id")
            if row_id in ids:
                raise ValueError(f"Duplicate id across package: {row_id}")
            ids.add(row_id)
            if not isinstance(group, str) or not group:
                raise ValueError(f"{row_id}: missing problem_group")
            groups[split].add(group)
            if row.get("split") != split:
                raise ValueError(f"{row_id}: split field does not match {split}")
            prompt = row.get("prompt")
            completion = row.get("completion")
            if not isinstance(prompt, list) or not isinstance(completion, list):
                raise ValueError(f"{row_id}: invalid prompt/completion messages")
            if len(completion) != 1:
                raise ValueError(f"{row_id}: expected exactly one completion")
            content = completion[0].get("content")
            if not isinstance(content, str):
                raise ValueError(f"{row_id}: completion content is not text")
            parsed = json.loads(content)
            if not isinstance(parsed, dict):
                raise ValueError(f"{row_id}: completion JSON root is not an object")
            tier_counts[str(row.get("tier"))] += 1
            task_counts[str(row.get("task_type"))] += 1

    for left, right in (("train", "validation"), ("train", "test"), ("validation", "test")):
        overlap = groups[left] & groups[right]
        if overlap:
            raise ValueError(
                f"Problem-group leakage between {left} and {right}: {len(overlap)}"
            )
    return {
        "row_counts": {split: len(rows) for split, rows in split_rows.items()},
        "problem_group_counts": {
            split: len(values) for split, values in groups.items()
        },
        "tier_counts": dict(sorted(tier_counts.items())),
        "task_counts": dict(sorted(task_counts.items())),
    }


def _slug(value: str, field: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,48}[a-z0-9]", value):
        raise ValueError(
            f"{field} must be 3-50 lowercase letters, digits, or hyphens"
        )
    return value


def package(args: argparse.Namespace) -> tuple[Path, Path, dict[str, Any]]:
    summary = _validate_source(args.source)
    dataset_slug = _slug(args.slug, "slug")
    owner = _slug(args.owner, "owner") if args.owner else None

    if args.staging.exists():
        if not args.force:
            raise FileExistsError(
                f"{args.staging} already exists; use --force to rebuild it"
            )
        shutil.rmtree(args.staging)
    args.staging.mkdir(parents=True)
    for name in REQUIRED_FILES:
        shutil.copy2(args.source / name, args.staging / name)

    metadata: dict[str, Any] = {
        "title": args.title,
        "subtitle": "Execution-certified JSONL for completion-only Gemma QLoRA training",
        "description": (
            "Leakage-safe programming-contest test-engineering SFT data. "
            "Gold rows are execution-certified; silver rows are schema-valid "
            "test models and should be audited before training."
        ),
        "licenses": [{"name": "other"}],
        "keywords": ["llm", "fine-tuning", "gemma", "jsonl"],
    }
    if owner:
        metadata["id"] = f"{owner}/{dataset_slug}"
        (args.staging / "dataset-metadata.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    (args.staging / "README.md").write_text(
        "# Certified Gemma test-engineering SFT data\n\n"
        "Files are JSONL chat examples with `prompt` and `completion` message "
        "arrays. The default training phase should filter `tier == \"gold\"`.\n\n"
        "The train/validation/test split is performed by normalized problem "
        "statement hash; no problem group appears in two splits. See "
        "`dataset_manifest.json` and `splits.json` for provenance statistics.\n\n"
        "This package uses Kaggle's `other` license marker. Review the terms of "
        "the underlying problem statements before making the dataset public.\n",
        encoding="utf-8",
    )

    packaged_files = sorted(path for path in args.staging.iterdir() if path.is_file())
    package_manifest = {
        "dataset_id": metadata.get("id"),
        "kaggle_cli_ready": owner is not None,
        **summary,
        "files": {
            path.name: {"bytes": path.stat().st_size, "sha256": _sha256(path)}
            for path in packaged_files
        },
    }
    manifest_path = args.staging / "package_manifest.json"
    manifest_path.write_text(
        json.dumps(package_manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    args.zip_path.parent.mkdir(parents=True, exist_ok=True)
    if args.zip_path.exists() and not args.force:
        raise FileExistsError(f"{args.zip_path} already exists; use --force")
    with zipfile.ZipFile(args.zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(args.staging.iterdir()):
            if path.is_file():
                archive.write(path, arcname=path.name)
    return args.staging, args.zip_path, package_manifest


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=ROOT / "finetune" / "data" / "processed" / "v1",
    )
    parser.add_argument(
        "--owner",
        help=(
            "Kaggle username or organization slug. When omitted, the ZIP is "
            "ready for web upload but the staging folder has no CLI metadata."
        ),
    )
    parser.add_argument("--slug", default="gemma4-e4b-certified-sft-v1")
    parser.add_argument("--title", default="Gemma 4 E4B Certified SFT v1")
    parser.add_argument(
        "--staging",
        type=Path,
        default=ROOT / "finetune" / "kaggle_upload" / "gemma4-e4b-certified-sft-v1",
    )
    parser.add_argument(
        "--zip-path",
        type=Path,
        default=ROOT / "finetune" / "dist" / "gemma4-e4b-certified-sft-v1.zip",
    )
    parser.add_argument("--force", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    staging, zip_path, manifest = package(args)
    print(json.dumps({
        "staging": str(staging),
        "zip": str(zip_path),
        "dataset_id": manifest["dataset_id"],
        "row_counts": manifest["row_counts"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
