"""Run on an SSH source host: export a small, deterministic AC/WA CodeNet bundle."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import tarfile
from pathlib import Path

import pyarrow.dataset as ds
import pyarrow.parquet as pq


def rank(problem_id: str, row: dict) -> str:
    return hashlib.sha256(
        f"{problem_id}:{row['submission_id']}".encode()
    ).hexdigest()


def add_bytes(archive: tarfile.TarFile, name: str, body: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(body)
    archive.addfile(info, io.BytesIO(body))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--problem")
    selection.add_argument("--problems", nargs="+")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--runtime-config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    problems = [args.problem] if args.problem else list(args.problems)
    if any(
        not problem.startswith("p")
        or len(problem) != 6
        or not problem[1:].isdigit()
        for problem in problems
    ):
        raise ValueError("Invalid problem id")
    if len(set(problems)) != len(problems):
        raise ValueError("Duplicate problem id")
    if not 1 <= args.limit <= 100:
        raise ValueError("limit must be 1..100")

    runtime_data = json.loads(
        args.runtime_config.read_text(encoding="utf-8")
    )
    extensions = {}
    for row in runtime_data["runtimes"]:
        language, extension = row["language"], row["extension"]
        if language in extensions and extensions[language] != extension:
            raise ValueError(f"Inconsistent extension for {language}")
        extensions[language] = extension

    submissions = ds.dataset(
        str(args.root / "submissions"), format="parquet"
    )
    rows = submissions.to_table(
        filter=ds.field("problem_id").isin(problems)
        & ds.field("status").isin(["Accepted", "Wrong Answer"])
        & ds.field("language").isin(sorted(extensions))
    ).to_pylist()
    selected_by_problem = {}
    for problem in problems:
        selected = []
        for label in ("Accepted", "Wrong Answer"):
            candidates = sorted(
                (
                    row for row in rows
                    if row["problem_id"] == problem and row["status"] == label
                ),
                key=lambda row: rank(problem, row),
            )
            selected.extend(candidates[: args.limit])
        selected_by_problem[problem] = selected

    ids = {
        row["submission_id"]
        for selected in selected_by_problem.values()
        for row in selected
    }
    code = ds.dataset(str(args.root / "code"), format="parquet")
    code_rows = code.to_table(
        filter=ds.field("submission_id").isin(sorted(ids))
    ).to_pylist()
    by_id = {row["submission_id"]: row for row in code_rows}
    if len(by_id) < len(ids):
        raise RuntimeError(f"Missing {len(ids) - len(by_id)} source rows")

    summaries = []
    with tarfile.open(args.output, "w:gz") as archive:
        for problem in problems:
            prefix = "" if len(problems) == 1 else f"{problem}/"
            descriptions = pq.read_table(
                args.root / "descriptions.parquet",
                filters=[("problem_id", "==", problem)],
            ).to_pylist()
            if len(descriptions) != 1:
                raise RuntimeError(
                    f"Problem statement missing or duplicated: {problem}"
                )
            add_bytes(
                archive,
                prefix + "statement.html",
                descriptions[0]["html"].encode("utf-8"),
            )
            manifest = []
            for row in selected_by_problem[problem]:
                submission_id = row["submission_id"]
                raw = by_id[submission_id].get("code_raw")
                raw = (
                    bytes(raw)
                    if raw is not None
                    else (by_id[submission_id].get("code") or "").encode("utf-8")
                )
                label = "AC" if row["status"] == "Accepted" else "WA"
                relative_name = (
                    f"sources/{label}/{row['language']}/"
                    f"{submission_id}{extensions[row['language']]}"
                )
                add_bytes(archive, prefix + relative_name, raw)
                manifest.append(
                    {
                        "id": submission_id,
                        "problem_id": problem,
                        "label": row["status"],
                        "language": row["language"],
                        "dialect": row.get("original_language") or "",
                        "source": relative_name,
                        "sha256": hashlib.sha256(raw).hexdigest(),
                    }
                )
            add_bytes(
                archive,
                prefix + "manifest.json",
                json.dumps(manifest, indent=2).encode("utf-8"),
            )
            summaries.append(
                {
                    "problem": problem,
                    "count": len(manifest),
                    "Accepted": sum(
                        row["label"] == "Accepted" for row in manifest
                    ),
                    "Wrong Answer": sum(
                        row["label"] == "Wrong Answer" for row in manifest
                    ),
                }
            )

    print(json.dumps(summaries[0] if len(summaries) == 1 else summaries))


if __name__ == "__main__":
    main()
