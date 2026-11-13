"""Upload or download the data kept out of Git to a Hugging Face dataset repo.

Usage:
    python scripts/data_sync.py upload   --repo <user>/<dataset>
    python scripts/data_sync.py download --repo <user>/<dataset>

Log in first with ``huggingface-cli login`` (or set ``HF_TOKEN``); the token is
never read or printed here. ``--repo`` can also come from ``TESTGEN_HF_DATASET``.
Upload creates a private dataset repo if it does not exist.
"""

from __future__ import annotations

import argparse
import os

from testgen.project_paths import PROJECT_ROOT

# Paths relative to the repo root; mirrored 1:1 in the dataset repo.
SYNCED = ["data", "reports"]
# Stay in Git; never uploaded twice, never overwritten by download.
IGNORE = [
    "data/problem-sets/**",
    "data/*.json",
    "reports/*.md",
    "reports/**/build_*.py",
    "**/__pycache__/**",
    "**/~$*",
    "data/cache_hf/**",
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("upload", "download"))
    parser.add_argument("--repo", default=os.environ.get("TESTGEN_HF_DATASET"))
    parser.add_argument("--revision", default=None, help="Branch, tag or commit to download")
    args = parser.parse_args()
    if not args.repo:
        parser.error("--repo or TESTGEN_HF_DATASET is required")

    from huggingface_hub import HfApi, snapshot_download

    if args.action == "upload":
        api = HfApi()
        api.create_repo(args.repo, repo_type="dataset", private=True, exist_ok=True)
        for folder in SYNCED:
            api.upload_large_folder(
                repo_id=args.repo,
                repo_type="dataset",
                folder_path=PROJECT_ROOT,
                allow_patterns=[f"{folder}/**"],
                ignore_patterns=IGNORE,
            )
    else:
        snapshot_download(
            repo_id=args.repo,
            repo_type="dataset",
            revision=args.revision,
            local_dir=PROJECT_ROOT,
            allow_patterns=[f"{folder}/**" for folder in SYNCED],
            ignore_patterns=IGNORE,
        )


if __name__ == "__main__":
    main()
