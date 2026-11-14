"""Retrieval-augmented context for the statement composer, solver and tutor."""

from __future__ import annotations

import logging
import os
import re
import unicodedata
from pathlib import Path

from testgen.knowledge.sources import Document, SourceError, Sources, find_links
from testgen.knowledge.store import KnowledgeStore, Passage
from testgen.project_paths import PROJECT_ROOT

LOG = logging.getLogger(__name__)

LINK_CACHE_SECONDS = 30 * 24 * 3600

# Vietnamese / shorthand phrases -> English search terms (and the Codeforces tag).
GLOSSARY: dict[str, tuple[list[str], str | None]] = {
    "dsu": (["disjoint set union", "union find"], "dsu"),
    "disjoint set": (["disjoint set union"], "dsu"),
    "union find": (["disjoint set union"], "dsu"),
    "hop roi": (["disjoint set union"], "dsu"),
    "quy hoach dong": (["dynamic programming"], "dp"),
    "qhd": (["dynamic programming"], "dp"),
    "dp": (["dynamic programming"], "dp"),
    "knapsack": (["knapsack"], "dp"),
    "cai tui": (["knapsack"], "dp"),
    "tham lam": (["greedy"], "greedy"),
    "greedy": (["greedy"], "greedy"),
    "chat nhi phan": (["binary search"], "binary search"),
    "tim kiem nhi phan": (["binary search"], "binary search"),
    "binary search": (["binary search"], "binary search"),
    "hai con tro": (["two pointers"], "two pointers"),
    "two pointer": (["two pointers"], "two pointers"),
    "do thi": (["graph", "breadth first search", "depth first search"], "graphs"),
    "bfs": (["breadth first search"], "graphs"),
    "dfs": (["depth first search"], "dfs and similar"),
    "duong di ngan nhat": (["shortest path", "dijkstra"], "shortest paths"),
    "dijkstra": (["dijkstra"], "shortest paths"),
    "bellman": (["bellman ford"], "shortest paths"),
    "floyd": (["floyd warshall"], "shortest paths"),
    "cay khung": (["minimum spanning tree", "kruskal"], "graphs"),
    "kruskal": (["kruskal"], "graphs"),
    "prim": (["prim"], "graphs"),
    "cay phan doan": (["segment tree"], "data structures"),
    "segment tree": (["segment tree"], "data structures"),
    "segtree": (["segment tree"], "data structures"),
    "fenwick": (["fenwick tree"], "data structures"),
    "sparse table": (["sparse table"], "data structures"),
    "rmq": (["range minimum query", "sparse table"], "data structures"),
    "lca": (["lowest common ancestor", "binary lifting"], "trees"),
    "to tien chung": (["lowest common ancestor"], "trees"),
    "cay": (["tree"], "trees"),
    "topo": (["topological sort"], "graphs"),
    "sap xep topo": (["topological sort"], "graphs"),
    "thanh phan lien thong": (["connected components", "strongly connected components"], "graphs"),
    "scc": (["strongly connected components"], "graphs"),
    "canh cau": (["bridges"], "graphs"),
    "diem khop": (["articulation points"], "graphs"),
    "luong cuc dai": (["maximum flow"], "flows"),
    "max flow": (["maximum flow"], "flows"),
    "cap ghep": (["bipartite matching", "kuhn"], "graph matchings"),
    "matching": (["bipartite matching"], "graph matchings"),
    "so nguyen to": (["sieve of eratosthenes", "prime"], "number theory"),
    "sang nguyen to": (["sieve of eratosthenes"], "number theory"),
    "sieve": (["sieve of eratosthenes"], "number theory"),
    "ucln": (["greatest common divisor", "euclidean algorithm"], "number theory"),
    "gcd": (["greatest common divisor"], "number theory"),
    "modulo": (["modular arithmetic", "modular inverse"], "number theory"),
    "nghich dao": (["modular inverse"], "number theory"),
    "luy thua": (["binary exponentiation"], "math"),
    "to hop": (["binomial coefficients", "combinatorics"], "combinatorics"),
    "hash": (["string hashing"], "hashing"),
    "ham bam": (["string hashing"], "hashing"),
    "kmp": (["prefix function", "knuth morris pratt"], "strings"),
    "z function": (["z function"], "strings"),
    "xau": (["string"], "strings"),
    "chuoi": (["string"], "strings"),
    "trie": (["trie"], "strings"),
    "suffix array": (["suffix array"], "string suffix structures"),
    "tong tien to": (["prefix sums"], None),
    "prefix sum": (["prefix sums"], None),
    "mang hieu": (["difference array", "prefix sums"], None),
    "bitmask": (["bitmask", "submask"], "bitmasks"),
    "hinh hoc": (["geometry", "convex hull"], "geometry"),
    "bao loi": (["convex hull"], "geometry"),
    "convex hull": (["convex hull"], "geometry"),
    "deque": (["minimum stack queue", "sliding window"], None),
    "cua so truot": (["sliding window"], None),
    "stack": (["stack"], "data structures"),
    "ngan xep": (["stack"], "data structures"),
    "heap": (["priority queue", "heap"], "data structures"),
    "hang doi uu tien": (["priority queue"], "data structures"),
    "sqrt": (["sqrt decomposition", "mo's algorithm"], "data structures"),
    "chia can": (["sqrt decomposition"], "data structures"),
    "game": (["sprague grundy", "games"], "games"),
    "tro choi": (["sprague grundy", "games"], "games"),
    "ma tran": (["matrix exponentiation"], "matrices"),
    "trong so am": (["bellman ford", "negative cycle"], "shortest paths"),
    "chu trinh am": (["negative cycle", "bellman ford"], "shortest paths"),
    "connected component": (["connected components", "disjoint set union"], "dsu"),
    "thanh phan": (["connected components"], None),
    "shortest path": (["shortest path", "dijkstra"], "shortest paths"),
    "negative weight": (["bellman ford"], "shortest paths"),
    "spanning tree": (["minimum spanning tree"], "graphs"),
    "longest increasing": (["longest increasing subsequence"], "dp"),
    "day con tang": (["longest increasing subsequence"], "dp"),
    "tong doan": (["fenwick tree", "segment tree", "prefix sums"], "data structures"),
    "range sum": (["fenwick tree", "segment tree", "prefix sums"], "data structures"),
    "range minimum": (["sparse table", "segment tree"], "data structures"),
    "palindrome": (["palindrome", "manacher"], "strings"),
    "doi xung": (["palindrome", "manacher"], "strings"),
    "substring": (["prefix function", "string hashing"], "strings"),
    "xau con": (["prefix function", "string hashing"], "strings"),
}
STOPWORDS = set(
    """the and for with that this from into each line lines input output integer integers number numbers
    first second next print given contains test tests case cases example examples sample note constraints
    problem task you your are not all one two must will can value values which their there then than
    only when where while such have has given following single separated space time limit memory""".split()
)


def fold(text: str) -> str:
    """Lower-case and drop Vietnamese diacritics so glossary keys match."""
    text = unicodedata.normalize("NFD", text.lower()).replace("đ", "d")
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def search_terms(text: str, limit: int = 20, *, glossary_only: bool = False) -> tuple[list[str], list[str]]:
    """Return (FTS terms, Codeforces tags) for free text in English or Vietnamese."""
    folded = fold(text)
    terms, tags = [], []
    for phrase, (english, tag) in GLOSSARY.items():
        key = fold(phrase)
        if re.search(rf"(?<![a-z]){re.escape(key)}s?(?![a-z])", folded):
            terms.extend(english)
            if tag:
                tags.append(tag)
    if glossary_only:
        return list(dict.fromkeys(terms))[:limit], list(dict.fromkeys(tags))
    counts: dict[str, int] = {}
    for word in re.findall(r"[a-z][a-z']{3,}", folded):
        if word not in STOPWORDS:
            counts[word] = counts.get(word, 0) + 1
    terms.extend(sorted(counts, key=lambda word: -counts[word])[:limit])
    return list(dict.fromkeys(terms))[:limit], list(dict.fromkeys(tags))


_FENCE = re.compile(r"(```|~~~).*?(\1|\Z)", re.S)


def strip_code(text: str) -> str:
    """Remove code blocks so the tutor can never relay an implementation."""
    text = _FENCE.sub(" [code omitted] ", text)
    return re.sub(r"`[^`\n]*[=();{}\[\]][^`\n]*`", "[code omitted]", text)


class KnowledgeBase:
    def __init__(self, store: KnowledgeStore, sources: Sources | None = None, *, online: bool = True):
        self.store = store
        self.sources = sources or Sources()
        self.online = online

    # Linked problems ---------------------------------------------------
    def resolve_links(self, text: str, limit: int = 2) -> tuple[list[Document], list[str]]:
        """Fetch (or reuse) trusted links found in the text. Returns (documents, errors)."""
        documents, errors = [], []
        for url in find_links(text)[:limit]:
            cached = self.store.get(url, LINK_CACHE_SECONDS)
            if cached is not None:
                documents.append(cached)
                continue
            if not self.online:
                errors.append(f"{url}: offline mode")
                continue
            try:
                doc = self.sources.fetch(url)
            except SourceError as error:
                errors.append(str(error))
                continue
            if doc.text:
                self.store.put(doc)
            documents.append(doc)
        return documents, errors

    # Retrieval ---------------------------------------------------------
    def search(self, text: str, *, kind: str | None = "algorithm", limit: int = 4) -> list[Passage]:
        # Named techniques are the strongest signal; plain words are the fallback.
        named, _ = search_terms(text, glossary_only=True)
        found = self.store.search(named, kind=kind, limit=limit) if named else []
        if len(found) < limit:
            terms, _ = search_terms(text)
            seen = {(item.url, item.heading) for item in found}
            found += [
                item
                for item in self.store.search(terms, kind=kind, limit=limit)
                if (item.url, item.heading) not in seen
            ]
        return found[:limit]

    def practice(self, text: str, max_rating: int = 1600, limit: int = 3) -> list[dict]:
        _, tags = search_terms(text)
        for size in (2, 1):
            found = self.store.cf_practice(tags[:size], max_rating, limit)
            if found:
                return found
        return []

    @staticmethod
    def as_context(passages: list[Passage], *, code: bool, chars: int = 1500) -> list[dict]:
        rows = []
        for item in passages:
            text = item.text if code else strip_code(item.text)
            rows.append(
                {
                    "source": item.source,
                    "title": item.title + (f" — {item.heading}" if item.heading else ""),
                    "url": item.url,
                    "excerpt": text[:chars],
                }
            )
        return rows

    # Seeding -----------------------------------------------------------
    def seed(self, *, cp_algorithms: bool = True, codeforces: bool = True, log=print) -> None:
        if codeforces:
            try:
                count = self.store.put_cf_problems(self.sources.codeforces_problems())
                log(f"codeforces catalogue: {count} problems")
            except SourceError as error:
                log(f"codeforces catalogue skipped: {error}")
        if cp_algorithms:
            paths = self.sources.cp_algorithms_paths()
            log(f"cp-algorithms: {len(paths)} articles")
            for number, path in enumerate(paths, 1):
                url = "https://cp-algorithms.com/" + path[:-3] + ".html"
                if self.store.get(url) is not None:
                    continue
                try:
                    self.store.put(self.sources.cp_algorithms(path))
                except SourceError as error:
                    log(f"  skip {path}: {error}")
                if number % 25 == 0:
                    log(f"  {number}/{len(paths)}")


def default_knowledge_base() -> KnowledgeBase | None:
    """The shared index, or None when RAG is turned off (TESTGEN_KNOWLEDGE=off)."""
    if os.environ.get("TESTGEN_KNOWLEDGE", "on").lower() in {"0", "off", "false", "no"}:
        return None
    path = Path(os.environ.get("TESTGEN_KNOWLEDGE_DB", PROJECT_ROOT / "output" / "knowledge" / "knowledge.db"))
    try:
        return KnowledgeBase(KnowledgeStore(path), online=os.environ.get("TESTGEN_KNOWLEDGE_ONLINE", "on") != "off")
    except Exception:  # A broken index must never take the product down.
        LOG.exception("knowledge base unavailable at %s", path)
        return None
