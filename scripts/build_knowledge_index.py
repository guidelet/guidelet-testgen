"""Build the local RAG index: cp-algorithms articles and the Codeforces problem catalogue.

python scripts/build_knowledge_index.py            # default output/knowledge/knowledge.db
python scripts/build_knowledge_index.py --no-codeforces
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from testgen.knowledge import KnowledgeBase, KnowledgeStore  # noqa: E402
from testgen.project_paths import PROJECT_ROOT  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(PROJECT_ROOT / "output" / "knowledge" / "knowledge.db"))
    parser.add_argument("--no-cp-algorithms", action="store_true")
    parser.add_argument("--no-codeforces", action="store_true")
    args = parser.parse_args()
    store = KnowledgeStore(args.db)
    KnowledgeBase(store).seed(cp_algorithms=not args.no_cp_algorithms, codeforces=not args.no_codeforces)
    print(f"done: {store.count('algorithm')} algorithm articles, {store.count()} documents in {args.db}")


if __name__ == "__main__":
    main()
