import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "finetune" / "scripts"))

import eval_isolation as iso  # noqa: E402

HELD_OUT = (
    "Vasya has a string s of length n consisting of lowercase letters. In one move he may "
    "swap two adjacent characters. Find the minimum number of moves needed to make s a "
    "palindrome, or print -1 if it is impossible. The first line contains n, the second s."
)


def _guard(text: str) -> iso.IsolationGuard:
    return iso.IsolationGuard(
        {
            "problems": [
                {"problem_id": "cf999z", "normalized_sha256": iso.text_sha256(text), "minhash": iso.minhash(text)}
            ]
        }
    )


def test_reworded_twin_is_caught_under_another_id():
    twin = "Source: https://codeforces.com/contest/1/problem/A\n" + HELD_OUT.replace("Vasya", "Petya").replace(
        "print -1", "output -1"
    )
    hit = _guard(HELD_OUT).match(twin)
    assert hit and hit[0] == "cf999z"


def test_unrelated_statement_passes():
    other = (
        "Given an undirected weighted graph with n vertices and m edges, find the length "
        "of the shortest path from vertex 1 to vertex n using Dijkstra or report -1."
    )
    assert _guard(HELD_OUT).match(other) is None


def test_repo_fingerprints_cover_every_eval50_v4_problem():
    prints = json.loads(iso.FINGERPRINTS_PATH.read_text(encoding="utf-8"))
    selection = json.loads(
        (ROOT / "data" / "problem-sets" / "ch2-eval50-v4-selection.json").read_text(encoding="utf-8")
    )
    have = {row["problem_id"] for row in prints["problems"]}
    assert {row["problem_id"] for row in selection["primary"]} <= have
    assert prints["threshold"] == iso.NEAR_DUPLICATE_THRESHOLD
