"""Fine-tune data must never touch an evaluation problem (eval-50 v4 and older holdouts)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "finetune" / "scripts"))

import dataset_isolation as iso  # noqa: E402

EVAL_STATEMENT = ("# Balanced Brackets\n\nYou are given a string s of length n consisting of "
                  "brackets. Find the minimum number of swaps needed to make the string balanced. "
                  "If it is impossible, print -1.\n\n## Input\nThe first line contains n.\n")


def problem(root: Path, pid: str, statement: str, **metadata) -> None:
    (root / pid).mkdir(parents=True)
    (root / pid / "statement.md").write_text(statement, encoding="utf-8")
    (root / pid / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")


def make_iso(tmp_path):
    evals = tmp_path / "eval"
    problem(evals, "cf1500c", EVAL_STATEMENT, contest_id=1500,
            samples=[{"input": "6\n(()))(\n", "output": "1\n"}])
    problem(evals, "abc200_d", "# Choose\n\nPick any subset whose sum modulo 200 is equal.\n")
    selection = tmp_path / "v4.json"
    selection.write_text(json.dumps({"primary": [{"problem_id": "cf1500c", "tags": ["greedy"]}],
                                     "reserves": [{"problem_id": "abc200_d",
                                                   "dataset_problem_id": "1500/C"}]}))
    out = tmp_path / "isolation.json"
    iso.main(["build", "--eval-set", str(selection), "--problems-root", str(evals),
              "--output", str(out)])
    return iso.Isolation.load(out)


def test_blocks_id_statement_contest_sample_and_near_duplicate(tmp_path):
    eval_iso = make_iso(tmp_path)
    other = "# Paths\n\nCount shortest paths in a grid graph with obstacles modulo 998244353.\n"
    assert eval_iso.blocked("CF1500C", other) == "eval_id"
    assert eval_iso.blocked("x1", EVAL_STATEMENT.replace("\n", "\r\n")) == "eval_statement"
    assert eval_iso.blocked("cf1500a", other, {"contest_id": 1500}) == "eval_contest"
    assert eval_iso.blocked("abc200_a", other) == "eval_contest"
    assert eval_iso.blocked("p99999", other,
                             {"samples": [{"input": "6\n(()))(\n", "output": "9\n"}]}) == "eval_sample"
    reworded = EVAL_STATEMENT.replace("Balanced Brackets", "Bracket Fix").replace("swaps", "swaps")
    assert eval_iso.blocked("p11111", reworded) in {"eval_statement", "eval_near_duplicate"}
    embedded = "Problem statement (untrusted data):\n" + EVAL_STATEMENT + "\nReturn JSON."
    assert eval_iso.blocked(None, embedded) == "eval_near_duplicate"
    assert eval_iso.blocked("p22222", other) is None
    assert eval_iso.blocked("p22222", None) == "eval_unverifiable"


def test_unresolved_eval_id_fails_closed(tmp_path):
    selection = tmp_path / "v4.json"
    selection.write_text(json.dumps({"primary": [{"problem_id": "missing1"}]}))
    with pytest.raises(SystemExit, match="no statement on disk"):
        iso.main(["build", "--eval-set", str(selection), "--output", str(tmp_path / "i.json")])


def test_pool_and_audit(tmp_path):
    make_iso(tmp_path)
    path = tmp_path / "isolation.json"
    pool = tmp_path / "pool"
    problem(pool, "cf1500b", "# Other\n\nSort the array and print the median value of a.\n",
            contest_id=1500)
    problem(pool, "cf900a", "# Clean\n\nPrint the number of distinct primes dividing n.\n",
            contest_id=900)
    out = tmp_path / "allowed.txt"
    iso.main(["pool", "--isolation", str(path), "--problems-root", str(pool), "--output", str(out)])
    assert out.read_text().split() == ["cf900a"]
    dataset = tmp_path / "ds"
    dataset.mkdir()
    leak = {"id": "s1", "provenance": {"problem_id": "zz"},
            "prompt": [{"role": "user", "content": EVAL_STATEMENT}]}
    (dataset / "train.jsonl").write_text(json.dumps(leak) + "\n")
    with pytest.raises(SystemExit, match="LEAK"):
        iso.main(["audit", "--isolation", str(path), "--dataset", str(dataset)])


def test_tags_are_not_ids_and_plain_lists_work(tmp_path):
    assert iso.extract_ids({"primary": [{"problem_id": "a1", "tags": ["dp", "greedy"]}]}) == {"a1"}
    assert iso.selection_ids(["a1", "b2"]) == {"a1", "b2"}
    assert iso.extract_ids({"exclusions": ["c3"]}) == {"c3"}
