"""Freeze a reproducible, non-interactive 50-problem model-comparison cohort."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED = "ktoxz-evaluation-2026-10-29-v1"
QUOTAS = {"easy": 15, "medium": 20, "hard": 15}
POOLS = {
    "easy": "p00022 p00040 p00042 p00044 p00052 p00056 p00070 p00106 p00150 p00231 p00242 p00244 p00254 p00257 p00277 p02548 p02554 p02685 p02768 p02781".split(),
    "medium": "cf107b p00116 p00118 p00120 p00121 p00200 p00202 p00203 p00212 p00223 p00240 p00243 p02555 p02574 p02580 p02596 p02614 p02623 p02629 p02642 p02661 p02678 p03286 p03575 p03862".split(),
    "hard": "cf1003c p00144 p00178 p00190 p00232 p00234 p00294 p02584 p02585 p02586 p02598 p02599 p02691 p02702 p02709 p02714 p02720 p02732 p02762 p02787 p02813 p02839 p02949 p02986 p03003 p03040 p03044 p03274".split(),
}
REQUIRED = {"cf1003c", "cf107b", "p02555", "p02599", "p02678", "p03044"}
FOCUS = {
    "p00242": "candidate-input enumeration",
    "p02768": "modular counting boundaries",
    "p02685": "coloring combinatorics",
    "p02781": "digit dynamic programming",
    "p00231": "bridge and crossing constraints",
    "p00254": "iterative digit transformation",
    "p00257": "board-game simulation",
    "p00244": "trip scheduling",
    "p00150": "twin-prime boundaries",
    "p00070": "combination counting",
    "p02642": "divisibility with duplicates",
    "p00203": "scheduling with multiple conditions",
    "p02623": "two-stack reading schedule",
    "p00212": "bus-route scheduling",
    "p00118": "connected-region counting",
    "p02720": "number sequence generation",
    "p00178": "grid-piece simulation",
    "p00294": "railway path constraints",
    "p02584": "bounded walk optimization",
    "p02839": "path balancing dynamic programming",
    "p03274": "window and interval optimization",
    "p02598": "minimax log cutting",
    "p02691": "string position constraints",
    "p02732": "frequency after each deletion",
    "p02762": "friendship graph recommendations",
    "p03003": "subsequence counting",
    "p02714": "color-constrained triplets",
    "cf12a": "small grid symmetry",
    "cf108a": "time-format boundary cases",
    "p02548": "elementary arithmetic baseline",
    "p00106": "piecewise discount calculation",
    "cf1003a": "frequency counting",
    "cf1004a": "distance and interval boundaries",
    "p00040": "character mapping and wraparound",
    "cf104a": "small combinatorial counting",
    "cf1011a": "ordered greedy choice",
    "cf1007a": "array ordering",
    "cf1352b": "constructive parity outputs",
    "p00022": "sequence maximum with multiple records",
    "cf109a": "digit construction",
    "p00044": "prime-number edge cases",
    "cf11a": "simple sequence validity",
    "cf107b": "floating probability tolerance",
    "p02555": "exact output formatting on redistribution",
    "p02580": "grid maxima and tie handling",
    "p00202": "stateful purchases",
    "cf1005b": "string suffix matching",
    "cf1009b": "ternary-string ordering",
    "cf103b": "graph component validity",
    "p00200": "path and trip conditions",
    "cf1004b": "array partition objective",
    "p02596": "modular repetition and exact output",
    "cf1000a": "multiset cancellation",
    "p00116": "geometric search",
    "p03286": "negative-base conversion",
    "p02629": "base-26 string encoding and exact output",
    "p02614": "subgrid enumeration and exact output",
    "p03575": "bridge detection in graphs",
    "cf1003b": "constructive binary strings",
    "p00120": "resource allocation",
    "p00113": "periodic decimal behavior",
    "cf1011b": "binary-search feasibility",
    "cf1003c": "floating averages and precision",
    "cf2218a": "input-aware special checker",
    "p02678": "non-unique graph output with special checker",
    "p03044": "non-unique tree labeling with special checker",
    "cf1004c": "distinct-pair counting",
    "p00243": "game-state transitions",
    "p00121": "sliding-puzzle search",
    "cf1005d": "dynamic programming on digit substrings",
    "cf2218f": "tree algorithms at larger scale",
    "p00190": "larger sliding-puzzle search",
    "p00131": "event simulation with detailed constraints",
    "p02986": "tree queries and colors",
    "p00144": "packet-routing simulation",
    "p02949": "graph paths with cycles",
    "p02599": "range-set queries and exact output",
}


def _rank(problem_id: str) -> str:
    return hashlib.sha256(f"{SEED}:{problem_id}".encode()).hexdigest()


def _entry(problem_id: str, difficulty: str) -> dict:
    root = ROOT / "data" / "problems" / problem_id
    statement = (root / "statement.md").read_text(encoding="utf-8")
    if re.search(r"\binteractive\b|\binteract with (?:the )?judge\b", statement, re.I):
        raise ValueError(f"Interactive problem in evaluation pool: {problem_id}")
    metadata_path = root / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.is_file() else {}
    checker_path = root / "checker.json"
    checker = json.loads(checker_path.read_text(encoding="utf-8")) if checker_path.is_file() else {}
    title = metadata.get("title") or statement.splitlines()[0].lstrip("# ").strip()
    checker_kind = checker.get("kind", "TOKEN")
    special = checker_kind in {"FLOAT", "EXACT", "PYTHON_SCRIPT"}
    reason = (
        f"Covers {FOCUS.get(problem_id, 'a distinct input/output pattern')} "
        f"in the {difficulty} stratum; {checker_kind} checker"
        + (" exercises a non-default judging mode" if special else " exercises the standard judging path")
        + "; fixed-seed holdout prevents fine-tuning leakage."
    )
    return {
        "problem_id": problem_id,
        "difficulty_stratum": difficulty,
        "title": title,
        "checker": checker_kind,
        "special": special,
        "source_dataset": metadata.get("dataset") or ("Codeforces" if problem_id.startswith("cf") else "CodeNet"),
        "oracle_labels_on_ktoxz_pilot_db": False,
        "oracle_available_from_codenet_staging": problem_id.startswith("p"),
        "statement_sha256": hashlib.sha256(statement.encode()).hexdigest(),
        "selection_reason": reason,
    }


def main() -> None:
    selected = []
    for difficulty, quota in QUOTAS.items():
        pool = POOLS[difficulty]
        mandatory = sorted(set(pool) & REQUIRED)
        chosen = (
            mandatory + sorted((item for item in pool if item not in mandatory), key=_rank)[: quota - len(mandatory)]
        )
        selected.extend(_entry(problem_id, difficulty) for problem_id in chosen)
    ids = [row["problem_id"] for row in selected]
    if len(ids) != 50 or len(set(ids)) != 50 or not REQUIRED <= set(ids):
        raise ValueError("Invalid holdout composition")
    payload = {
        "version": 1,
        "seed": SEED,
        "purpose": "Model comparison only; never include in fine-tuning data",
        "selection": "Fixed-seed SHA-256 rank within predeclared difficulty pools; mandatory non-default checker cases",
        "difficulty_note": "Strata are a curated complexity proxy, not official contest ratings",
        "quotas": QUOTAS,
        "problems": selected,
        "problem_ids_sha256": hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest(),
    }
    output = ROOT / "config" / "evaluation_holdout_50.json"
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{output}: {len(ids)} problems, {sum(row['special'] for row in selected)} special")


if __name__ == "__main__":
    main()
