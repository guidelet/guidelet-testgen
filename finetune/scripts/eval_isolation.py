"""Content-level isolation of the evaluation problems from finetune data.

ID exclusion (config/train_exclusions.json) misses a held-out problem that
re-enters under another ID: a Codeforces Div.1/Div.2 twin, a CodeNet mirror, a
lightly edited statement. This module stores a MinHash signature of every
held-out statement (no statement text is stored) and rejects any training
statement whose estimated 5-gram Jaccard similarity to one of them reaches
NEAR_DUPLICATE_THRESHOLD, or whose normalized text hashes identically.

    python finetune/scripts/eval_isolation.py build --problems-root <dir with <id>/statement.md>
    python finetune/scripts/eval_isolation.py audit <train.jsonl>... --problems-root <dir>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FINGERPRINTS_PATH = ROOT / "config" / "eval_isolation_fingerprints.json"
EXCLUSIONS_PATH = ROOT / "config" / "train_exclusions.json"
HOLDOUT_PATH = ROOT / "config" / "evaluation_holdout_50.json"
SHINGLE = 5
PERMUTATIONS = 128
NEAR_DUPLICATE_THRESHOLD = 0.5
_MERSENNE = (1 << 61) - 1


def normalize(text: str) -> str:
    text = re.sub(r"(?im)^source:\s*https?://\S+\s*$", "", text)
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def shingles(text: str) -> set[str]:
    words = normalize(text).split()
    return {" ".join(words[i:i + SHINGLE]) for i in range(max(len(words) - SHINGLE + 1, 1))}


def _coefficients() -> list[tuple[int, int]]:
    out = []
    for i in range(PERMUTATIONS):
        digest = hashlib.sha256(f"eval-isolation-{i}".encode()).digest()
        out.append((int.from_bytes(digest[:8], "big") % _MERSENNE | 1,
                    int.from_bytes(digest[8:16], "big") % _MERSENNE))
    return out


_COEF = _coefficients()


def minhash(text: str) -> list[int]:
    hashed = [int.from_bytes(hashlib.sha1(s.encode()).digest()[:8], "big") for s in shingles(text)]
    return [min((a * h + b) % _MERSENNE for h in hashed) for a, b in _COEF]


def similarity(left: list[int], right: list[int]) -> float:
    return sum(x == y for x, y in zip(left, right)) / PERMUTATIONS


def text_sha256(text: str) -> str:
    return hashlib.sha256(normalize(text).encode()).hexdigest()


class IsolationGuard:
    """Decides whether a statement is too close to a held-out evaluation problem."""

    def __init__(self, fingerprints: dict | None = None):
        if fingerprints is None:
            fingerprints = (json.loads(FINGERPRINTS_PATH.read_text(encoding="utf-8"))
                            if FINGERPRINTS_PATH.is_file() else {"problems": []})
        self.rows = fingerprints["problems"]
        self.hashes = {row["normalized_sha256"]: row["problem_id"] for row in self.rows}

    def match(self, statement: str) -> tuple[str, float] | None:
        """Return (held-out problem id, similarity) when the statement collides."""
        digest = text_sha256(statement)
        if digest in self.hashes:
            return self.hashes[digest], 1.0
        signature = minhash(statement)
        best = max(((row["problem_id"], similarity(signature, row["minhash"])) for row in self.rows),
                   key=lambda item: item[1], default=None)
        if best and best[1] >= NEAR_DUPLICATE_THRESHOLD:
            return best
        return None


def held_out_ids() -> set[str]:
    ids = set(json.loads(EXCLUSIONS_PATH.read_text(encoding="utf-8"))["problem_ids"])
    ids |= {row["problem_id"] for row in
            json.loads(HOLDOUT_PATH.read_text(encoding="utf-8"))["problems"]}
    return ids


def build(problems_root: list[Path]) -> dict:
    ids = held_out_ids()
    rows, missing = [], []
    for pid in sorted(ids):
        path = next((root / pid / "statement.md" for root in problems_root
                     if (root / pid / "statement.md").is_file()), None)
        if path is None:
            missing.append(pid)
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        rows.append({"problem_id": pid, "normalized_sha256": text_sha256(text), "minhash": minhash(text)})
    return {"purpose": "MinHash signatures of held-out evaluation statements; finetune data "
                       "whose statement matches one of them is rejected as a near duplicate.",
            "shingle_words": SHINGLE, "permutations": PERMUTATIONS,
            "threshold": NEAR_DUPLICATE_THRESHOLD,
            "train_exclusions_sha256": hashlib.sha256(EXCLUSIONS_PATH.read_bytes()).hexdigest(),
            "missing_statements": missing, "problems": rows}


def audit(files: list[Path], problems_root: list[Path]) -> list[dict]:
    excluded = held_out_ids()
    guard, findings, seen = IsolationGuard(), [], set()
    for file in files:
        for line in file.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            meta = row.get("metadata") or row
            pid = meta.get("problem_id") or meta.get("problem")
            if not pid or pid in seen:
                continue
            seen.add(pid)
            if pid in excluded:
                findings.append({"file": str(file), "problem_id": pid, "reason": "excluded_id"})
                continue
            path = next((root / pid / "statement.md" for root in problems_root
                         if (root / pid / "statement.md").is_file()), None)
            if path is None:
                findings.append({"file": str(file), "problem_id": pid, "reason": "statement_missing"})
                continue
            hit = guard.match(path.read_text(encoding="utf-8", errors="replace"))
            if hit:
                findings.append({"file": str(file), "problem_id": pid, "reason": "near_duplicate",
                                 "held_out": hit[0], "similarity": round(hit[1], 3)})
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("--problems-root", type=Path, action="append", required=True)
    a = sub.add_parser("audit")
    a.add_argument("files", type=Path, nargs="+")
    a.add_argument("--problems-root", type=Path, action="append", required=True)
    args = parser.parse_args(argv)
    if args.command == "build":
        data = build(args.problems_root)
        FINGERPRINTS_PATH.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
        print(f"{len(data['problems'])} signatures, {len(data['missing_statements'])} missing")
        return 0
    findings = audit(args.files, args.problems_root)
    for finding in findings:
        print(json.dumps(finding, ensure_ascii=False))
    print(f"{len(findings)} finding(s)", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
