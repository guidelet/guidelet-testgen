"""Download many CodeNet oracle bundles once into problem-local caches.

One SSH workspace, one PyArrow environment, and one archive are shared by the
whole selection.  Normal pipeline runs then discover
``data/problems/<id>/oracle/manifest.json`` and perform no SSH work.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from testgen.codenet import LocalCodeNetSource, validate_codenet_request

REMOTE_TEMP = re.compile(r"/tmp/testgen-export\.[A-Za-z0-9]{8}")


def call(args: list[str], *, timeout: int = 1_800) -> str:
    print("+ " + " ".join(args[:2]) + (" ..." if len(args) > 2 else ""), flush=True)
    done = subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    if done.returncode:
        raise RuntimeError(done.stderr.strip() or done.stdout.strip())
    return done.stdout.strip()


def cached_count(bundle: Path, label: str) -> int:
    manifest = bundle / "manifest.json"
    if not manifest.is_file():
        return 0
    try:
        rows = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return 0
    if not isinstance(rows, list):
        return 0
    return sum(isinstance(row, dict) and row.get("label") == label for row in rows)


def safe_extract(archive: Path, output: Path, expected: set[str]) -> None:
    with tarfile.open(archive, "r:gz") as package:
        members = package.getmembers()
        for member in members:
            parts = Path(member.name).parts
            if (
                not member.isfile()
                or member.name.startswith("/")
                or ".." in parts
                or not parts
                or parts[0] not in expected
            ):
                raise ValueError(f"Unsafe oracle archive member: {member.name!r}")
        package.extractall(output, filter="data")


def main() -> None:
    oracle_settings = json.loads((ROOT / "config" / "oracle.json").read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--problems", nargs="+", required=True)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--host", default=oracle_settings["host"])
    parser.add_argument("--root", default=oracle_settings["staging_root"])
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    problems = list(dict.fromkeys(args.problems))
    for problem in problems:
        validate_codenet_request(problem, args.limit, oracle_settings["max_per_label"])

    missing = []
    for problem in problems:
        bundle = ROOT / "data" / "problems" / problem / "oracle"
        complete = cached_count(bundle, "Accepted") >= args.limit and cached_count(bundle, "Wrong Answer") >= args.limit
        if args.force or not complete:
            missing.append(problem)
        else:
            print(f"SKIP {problem}: local oracle already has {args.limit}+{args.limit}")
    if not missing:
        print("All requested oracle bundles are already cached locally.")
        return

    remote = call(
        [
            "ssh",
            "-o",
            "BatchMode=yes",
            args.host,
            "mktemp -d /tmp/testgen-export.XXXXXXXX",
        ]
    )
    if not REMOTE_TEMP.fullmatch(remote):
        raise RuntimeError(f"Unexpected remote temp path: {remote!r}")

    with tempfile.TemporaryDirectory(prefix="testgen-oracles-") as temp_name:
        temp = Path(temp_name)
        archive = temp / "oracles.tar.gz"
        extracted = temp / "extracted"
        extracted.mkdir()
        try:
            call(
                [
                    "scp",
                    "-o",
                    "BatchMode=yes",
                    str(ROOT / "scripts" / "export_codenet.py"),
                    f"{args.host}:{remote}/export.py",
                ]
            )
            call(
                [
                    "scp",
                    "-o",
                    "BatchMode=yes",
                    str(ROOT / "config" / "runtimes.json"),
                    f"{args.host}:{remote}/runtimes.json",
                ]
            )
            problem_args = " ".join(shlex.quote(item) for item in missing)
            command = (
                f"python3 -m venv {shlex.quote(remote)}/venv && "
                f"{shlex.quote(remote)}/venv/bin/pip -q install "
                f"pyarrow=={shlex.quote(oracle_settings['pyarrow_version'])} && "
                f"{shlex.quote(remote)}/venv/bin/python "
                f"{shlex.quote(remote)}/export.py "
                f"--root {shlex.quote(args.root)} "
                f"--problems {problem_args} --limit {args.limit} "
                f"--runtime-config {shlex.quote(remote)}/runtimes.json "
                f"--output {shlex.quote(remote)}/oracles.tar.gz"
            )
            summary = call(
                ["ssh", "-o", "BatchMode=yes", args.host, command],
                timeout=3_600,
            )
            print(summary)
            call(
                [
                    "scp",
                    "-o",
                    "BatchMode=yes",
                    f"{args.host}:{remote}/oracles.tar.gz",
                    str(archive),
                ]
            )
        finally:
            call(
                [
                    "ssh",
                    "-o",
                    "BatchMode=yes",
                    args.host,
                    f"rm -r -- {remote}",
                ]
            )

        safe_extract(archive, extracted, set(missing))
        installed = []
        for problem in missing:
            source = extracted / problem
            # Validate hashes, labels, ownership, and requested cardinality before
            # anything is copied into the persistent problem cache.
            solutions = LocalCodeNetSource(source).fetch(problem, source, args.limit)
            accepted = sum(item.label == "CodeNet Accepted" for item in solutions)
            wrong = sum(item.label == "CodeNet Wrong Answer" for item in solutions)
            if accepted < args.limit or wrong < args.limit:
                raise RuntimeError(f"{problem}: remote bundle has only AC={accepted}, WA={wrong}")
            destination = ROOT / "data" / "problems" / problem / "oracle"
            destination.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, destination, dirs_exist_ok=True)
            installed.append(
                {
                    "problem": problem,
                    "accepted": accepted,
                    "wrong_answer": wrong,
                    "path": str(destination),
                }
            )
            print(f"CACHED {problem}: AC={accepted}, WA={wrong}")

    print(json.dumps({"cached": installed}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
