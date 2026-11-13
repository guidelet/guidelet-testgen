"""Fail-closed isolation between fine-tune data and every evaluation set.

``build`` turns one or more evaluation selections (eval-50 v4 primary +
reserves, older holdouts, extra exclusion lists) into ``isolation.json``.
``pool`` filters a problem pool into the problems the teacher may run on.
``audit`` re-scans a finished dataset.  The collector loads the same file and
rejects any run that matches, so a leak needs two independent failures.

A training problem is blocked when ANY of these matches an evaluation problem:

* the problem id (also the CodeNet/open-r1 dataset id when the selection has it);
* the normalized statement hash;
* the contest (Codeforces ``contest_id`` / AtCoder contest prefix): sibling
  problems share editorials, setters and ideas;
* any sample input or sample output (re-published / translated copies);
* word 5-gram overlap (max of Jaccard and containment of the eval statement)
  >= ``--jaccard`` (default 0.5).

Unresolved evaluation ids (no statement on disk) abort the build unless
``--allow-unresolved`` is given; ids alone still block them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

VERSION = "dataset-isolation-v1"
SHINGLE = 5
ID_KEYS = ("problem_id", "id")
ALIAS_KEYS = ("dataset_problem_id", "codenet_id", "source_problem_id")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_statement(value: str) -> str:
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"(?im)^source:\s*https?://\S+\s*$", "", value)
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def raw_statement_hash(value: str) -> str:
    return sha(value)


def words(value: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", normalize_statement(value).lower())


def shingles(value: str) -> set[int]:
    tokens = words(value)
    grams = (" ".join(tokens[i:i + SHINGLE]) for i in range(max(1, len(tokens) - SHINGLE + 1)))
    return {int(sha(gram)[:15], 16) for gram in grams if gram}


def overlap(candidate: set[int], evaluation: set[int]) -> float:
    """max(Jaccard, share of the eval statement found in the candidate text).

    Containment catches an eval statement embedded in a longer prompt."""
    if not candidate or not evaluation:
        return 0.0
    common = len(candidate & evaluation)
    return max(common / len(candidate | evaluation), common / len(evaluation))


def norm_io(value: str) -> str:
    return "\n".join(line.rstrip() for line in value.replace("\r\n", "\n").strip().split("\n"))


def contest_key(problem_id: str, metadata: dict | None) -> str | None:
    metadata = metadata or {}
    if metadata.get("contest_id") not in (None, ""):
        return f"cf:{metadata['contest_id']}"
    match = re.match(r"^cf(\d+)[a-z]\d*$", problem_id, re.I)
    if match:
        return f"cf:{match.group(1)}"
    match = re.match(r"^((?:abc|arc|agc)\d+)_[a-z]\d*$", problem_id, re.I)
    if match:
        return f"atcoder:{match.group(1).lower()}"
    url = str(metadata.get("url") or "")
    match = re.search(r"atcoder\.jp/contests/([a-z0-9]+)/", url) or re.search(
        r"codeforces\.com/(?:contest|problemset/problem)/(\d+)", url)
    if match:
        return ("atcoder:" if "atcoder" in url else "cf:") + match.group(1).lower()
    return None  # CodeNet pXXXXX ids carry no contest; other rules still apply


def extract_aliases(value: Any) -> set[str]:
    """Upstream dataset ids (e.g. open-r1 ``1500/C``): blocked, never resolved on disk."""
    found: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ALIAS_KEYS and isinstance(item, (str, int)):
                found.add(str(item))
            else:
                found |= extract_aliases(item)
    elif isinstance(value, list):
        for item in value:
            found |= extract_aliases(item)
    return found


def extract_ids(value: Any) -> set[str]:
    """Collect problem ids from any selection layout (lists, dicts, nested)."""
    found: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ALIAS_KEYS:
                continue
            if key in ID_KEYS and isinstance(item, (str, int)):
                found.add(str(item))
            elif key in {"problem_ids", "ids", "exclude", "exclusions"} and isinstance(item, list):
                found.update(str(x) for x in item if isinstance(x, (str, int)))
            else:
                found |= extract_ids(item)
    elif isinstance(value, list):
        # Bare strings count only in a top-level id list or under an id-list key;
        # elsewhere (tags, notes) they are not problem ids.
        for item in value:
            found |= extract_ids(item)
    return found


def selection_ids(selection: Any) -> set[str]:
    if isinstance(selection, list) and all(isinstance(x, str) for x in selection):
        return set(selection)
    return extract_ids(selection)


def read_problem(root: Path, problem_id: str) -> dict | None:
    directory = root / problem_id
    statement = next((p for p in (directory / "statement.md", directory / "statement.html")
                      if p.is_file()), None)
    if statement is None:
        return None
    metadata_path = directory / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.is_file() else {}
    return {"id": problem_id, "statement": statement.read_text(encoding="utf-8"), "metadata": metadata}


def fingerprint(problem_id: str, statement: str, metadata: dict | None) -> dict:
    metadata = metadata or {}
    samples = metadata.get("samples") or []
    return {
        "problem_id": problem_id,
        "statement_sha256": sha(normalize_statement(statement)),
        "raw_statement_sha256": raw_statement_hash(statement),
        "contest": contest_key(problem_id, metadata),
        "sample_hashes": sorted({sha(norm_io(str(s.get(k, "")))) for s in samples
                                 for k in ("input", "output") if len(norm_io(str(s.get(k, "")))) >= 8}),
        "shingles": sorted(shingles(statement)),
    }


class Isolation:
    def __init__(self, data: dict):
        if data.get("version") != VERSION:
            raise ValueError(f"isolation file version {data.get('version')!r} != {VERSION}")
        self.data = data
        self.threshold = float(data["jaccard_threshold"])
        self.ids = {i.lower() for i in data["blocked_ids"]}
        self.hashes = set(data["statement_hashes"])
        self.contests = set(data["contests"])
        self.samples = set(data["sample_hashes"])
        self.signatures = {row["problem_id"]: set(row["shingles"]) for row in data["fingerprints"]}

    @classmethod
    def load(cls, path: Path) -> "Isolation":
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def blocked(self, problem_id: str | None, statement: str | None,
                metadata: dict | None = None) -> str | None:
        """Return the rejection reason, or None when the problem is safe to train on."""
        if problem_id and str(problem_id).lower() in self.ids:
            return "eval_id"
        if statement is None:
            return "eval_unverifiable"  # fail closed: cannot prove it is not an eval problem
        own = fingerprint(str(problem_id or ""), statement, metadata)
        if own["statement_sha256"] in self.hashes or own["raw_statement_sha256"] in self.hashes:
            return "eval_statement"
        if own["contest"] and own["contest"] in self.contests:
            return "eval_contest"
        if self.samples.intersection(own["sample_hashes"]):
            return "eval_sample"
        mine = set(own["shingles"])
        if any(overlap(mine, other) >= self.threshold for other in self.signatures.values()):
            return "eval_near_duplicate"
        return None


def build(args: argparse.Namespace) -> dict:
    ids: set[str] = set()
    aliases: set[str] = set()
    sources = []
    for path in args.eval_set:
        selection = json.loads(path.read_text(encoding="utf-8"))
        found = selection_ids(selection)
        aliases |= extract_aliases(selection)
        ids |= found
        sources.append({"path": str(path), "sha256": sha(path.read_text(encoding="utf-8")),
                        "id_count": len(found)})
    if not ids:
        raise SystemExit("no evaluation ids found")
    fingerprints, unresolved = [], []
    for problem_id in sorted(ids):
        problem = next((p for root in args.problems_root
                        if (p := read_problem(root, problem_id))), None)
        if problem is None:
            unresolved.append(problem_id)
            continue
        fingerprints.append(fingerprint(problem_id, problem["statement"], problem["metadata"]))
    if unresolved and not args.allow_unresolved:
        raise SystemExit(f"{len(unresolved)} eval id(s) have no statement on disk "
                         f"(e.g. {unresolved[:5]}); pass --problems-root or --allow-unresolved")
    data = {
        "version": VERSION,
        "jaccard_threshold": args.jaccard,
        "sources": sources,
        "blocked_ids": sorted(ids | aliases),
        "unresolved_ids": unresolved,
        "statement_hashes": sorted({h for f in fingerprints
                                    for h in (f["statement_sha256"], f["raw_statement_sha256"])}),
        "contests": sorted({f["contest"] for f in fingerprints if f["contest"]}),
        "sample_hashes": sorted({h for f in fingerprints for h in f["sample_hashes"]}),
        "fingerprints": fingerprints,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    summary = {k: (len(v) if isinstance(v, list) else v) for k, v in data.items()
               if k not in {"fingerprints", "sources"}}
    summary["isolation_sha256"] = sha(args.output.read_text(encoding="utf-8"))
    return summary


def pool(args: argparse.Namespace) -> dict:
    isolation = Isolation.load(args.isolation)
    allowed, rejected = [], {}
    for root in args.problems_root:
        for directory in sorted(p for p in root.iterdir() if p.is_dir()):
            problem = read_problem(root, directory.name)
            reason = isolation.blocked(directory.name, problem and problem["statement"],
                                       problem and problem["metadata"])
            if reason:
                rejected[directory.name] = reason
            else:
                allowed.append(directory.name)
    allowed = sorted(set(allowed), key=lambda pid: sha(f"{args.seed}:{pid}"))
    args.output.write_text("\n".join(allowed) + "\n", encoding="utf-8")
    counts: dict[str, int] = {}
    for reason in rejected.values():
        counts[reason] = counts.get(reason, 0) + 1
    report = {"allowed": len(allowed), "rejected": counts, "rejected_ids": rejected,
              "isolation_sha256": sha(args.isolation.read_text(encoding="utf-8"))}
    args.output.with_suffix(".report.json").write_text(json.dumps(report, indent=2) + "\n",
                                                       encoding="utf-8")
    return {k: v for k, v in report.items() if k != "rejected_ids"}


def iter_jsonl(path: Path) -> Iterable[dict]:
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def audit(args: argparse.Namespace) -> dict:
    """Second line of defence: scan every sample of a built dataset."""
    isolation = Isolation.load(args.isolation)
    leaks = []
    for split in ("train", "validation", "test"):
        path = args.dataset / f"{split}.jsonl"
        if not path.is_file():
            continue
        for row in iter_jsonl(path):
            provenance = row.get("provenance") or {}
            problem_id = provenance.get("problem_id")
            prompt = "\n".join(str(m.get("content", "")) for m in row.get("prompt", []))
            reason = isolation.blocked(problem_id, prompt)
            if reason and reason != "eval_unverifiable":
                leaks.append({"split": split, "id": row.get("id"), "problem_id": problem_id,
                              "reason": reason})
    result = {"leaks": len(leaks), "examples": leaks[:20]}
    if leaks:
        print(json.dumps(result, indent=2))
        raise SystemExit(f"LEAK: {len(leaks)} sample(s) overlap the evaluation set")
    return result


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("--eval-set", type=Path, action="append", required=True)
    b.add_argument("--problems-root", type=Path, action="append", default=[])
    b.add_argument("--output", type=Path, required=True)
    b.add_argument("--jaccard", type=float, default=0.5)
    b.add_argument("--allow-unresolved", action="store_true")
    p = sub.add_parser("pool")
    p.add_argument("--isolation", type=Path, required=True)
    p.add_argument("--problems-root", type=Path, action="append", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--seed", default="teacher-pool-v1")
    a = sub.add_parser("audit")
    a.add_argument("--isolation", type=Path, required=True)
    a.add_argument("--dataset", type=Path, required=True)
    args = parser.parse_args(argv)
    result = {"build": build, "pool": pool, "audit": audit}[args.command](args)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
