"""SQLite cache of trusted documents with an FTS5 (BM25) passage index."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from testgen.knowledge.sources import Document

PASSAGE_CHARS = 1800


@dataclass(frozen=True)
class Passage:
    url: str
    source: str
    kind: str
    title: str
    heading: str
    text: str
    score: float


def split_passages(text: str, limit: int = PASSAGE_CHARS) -> list[tuple[str, str]]:
    """Split Markdown at headings, then at paragraphs, keeping code blocks whole when possible."""
    sections: list[tuple[str, str]] = []
    heading, lines = "", []
    fence = False
    for line in text.splitlines():
        if line.strip().startswith(("```", "~~~")):
            fence = not fence
        if not fence and re.match(r"^#{1,4}\s+\S", line):
            if "".join(lines).strip():
                sections.append((heading, "\n".join(lines).strip()))
            heading, lines = line.lstrip("#").strip(), []
            continue
        lines.append(line)
    if "".join(lines).strip():
        sections.append((heading, "\n".join(lines).strip()))
    passages = []
    for heading, body in sections:
        while len(body) > limit:
            cut = body.rfind("\n\n", 0, limit)
            cut = cut if cut > limit // 3 else limit
            passages.append((heading, body[:cut].strip()))
            body = body[cut:].strip()
        if body:
            passages.append((heading, body))
    return passages


class KnowledgeStore:
    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        with self._lock, self._db:
            self._db.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    url TEXT PRIMARY KEY, source TEXT, kind TEXT, title TEXT,
                    text TEXT, meta TEXT, fetched_at REAL
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(
                    url UNINDEXED, source UNINDEXED, kind UNINDEXED,
                    title, heading, body,
                    tokenize = 'unicode61 remove_diacritics 2'
                );
                CREATE TABLE IF NOT EXISTS cf_problems (
                    pid TEXT PRIMARY KEY, name TEXT, rating INTEGER, tags TEXT
                );
                """
            )

    def put(self, doc: Document) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM passages WHERE url = ?", (doc.url,))
            self._db.execute(
                "INSERT OR REPLACE INTO documents VALUES (?, ?, ?, ?, ?, ?, ?)",
                (doc.url, doc.source, doc.kind, doc.title, doc.text, json.dumps(doc.meta), time.time()),
            )
            self._db.executemany(
                "INSERT INTO passages VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (doc.url, doc.source, doc.kind, doc.title, heading, body)
                    for heading, body in split_passages(doc.text)
                ],
            )

    def get(self, url: str, max_age_seconds: float | None = None) -> Document | None:
        with self._lock:
            row = self._db.execute(
                "SELECT url, source, kind, title, text, meta, fetched_at FROM documents WHERE url = ?", (url,)
            ).fetchone()
        if row is None or (max_age_seconds is not None and time.time() - row[6] > max_age_seconds):
            return None
        return Document(row[0], row[1], row[2], row[3], row[4], json.loads(row[5] or "{}"))

    def count(self, kind: str | None = None) -> int:
        with self._lock:
            if kind:
                return self._db.execute("SELECT COUNT(*) FROM documents WHERE kind = ?", (kind,)).fetchone()[0]
            return self._db.execute("SELECT COUNT(*) FROM documents").fetchone()[0]

    def search(self, terms: list[str], *, kind: str | None = None, limit: int = 4) -> list[Passage]:
        terms = [term.replace('"', "") for term in terms if term.strip()]
        if not terms:
            return []
        query = " OR ".join(f'"{term}"' for term in terms)
        sql = (
            "SELECT url, source, kind, title, heading, body, bm25(passages, 0, 0, 0, 6.0, 3.0, 1.0) AS score "
            "FROM passages WHERE passages MATCH ?"
        )
        params: list = [query]
        if kind:
            sql += " AND kind = ?"
            params.append(kind)
        sql += " ORDER BY score LIMIT ?"
        params.append(limit * 4)
        with self._lock:
            try:
                rows = self._db.execute(sql, params).fetchall()
            except sqlite3.OperationalError:
                return []
        picked, per_doc = [], {}
        for row in rows:  # At most two passages from one document, for variety.
            if per_doc.get(row[0], 0) >= 2:
                continue
            per_doc[row[0]] = per_doc.get(row[0], 0) + 1
            picked.append(Passage(row[0], row[1], row[2], row[3], row[4], row[5], -row[6]))
            if len(picked) == limit:
                break
        return picked

    # Codeforces catalogue (names, tags, ratings) -------------------------
    def put_cf_problems(self, problems: list[dict]) -> int:
        rows = [
            (f"{p['contestId']}{p['index']}", p.get("name", ""), p.get("rating"), json.dumps(p.get("tags", [])))
            for p in problems
            if "contestId" in p
        ]
        with self._lock, self._db:
            self._db.executemany("INSERT OR REPLACE INTO cf_problems VALUES (?, ?, ?, ?)", rows)
        return len(rows)

    def cf_practice(self, tags: list[str], max_rating: int, limit: int = 3) -> list[dict]:
        """Rated Codeforces problems having every tag, focused (fewest tags) and easiest first, under max_rating."""
        if not tags:
            return []
        sql = "SELECT pid, name, rating, tags FROM cf_problems WHERE rating IS NOT NULL AND rating <= ?"
        params: list = [max_rating]
        for tag in tags:
            sql += " AND tags LIKE ?"
            params.append(f'%"{tag}"%')
        sql += " ORDER BY length(tags) ASC, rating ASC, pid DESC LIMIT ?"
        params.append(limit)
        with self._lock:
            rows = self._db.execute(sql, params).fetchall()
        result = []
        for pid, name, rating, tags_json in rows:
            match = re.match(r"(\d+)([A-Z]\d?)$", pid)
            if match:
                result.append(
                    {
                        "title": f"{pid}. {name}",
                        "url": f"https://codeforces.com/problemset/problem/{match.group(1)}/{match.group(2)}",
                        "rating": rating,
                        "tags": json.loads(tags_json),
                    }
                )
        return result
