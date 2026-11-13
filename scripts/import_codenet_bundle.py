"""Turn an ``export_codenet.py`` bundle into ``data/problems/<id>`` directories.

Each bundle problem has ``statement.html`` (AtCoder/AIZU markup), ``manifest.json``
and ``sources/``. This writes ``statement.md`` in the same layout as the existing
CodeNet problems and a ``metadata.json``. Problem names come from a selection file
(``data/codenet-exact100-selection.json``). Time and memory limits are written only
when passed explicitly; they are never guessed. Existing problem directories and
holdout problems are refused.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
from html.parser import HTMLParser
from pathlib import Path


class _StatementParser(HTMLParser):
    """Collect (kind, text) blocks from the English part of a CodeNet statement."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[tuple[str, str]] = []
        self._buffer: list[str] = []
        self._kind: str | None = None
        self._skip_depth = 0
        self._lang_stack: list[bool] = []

    def handle_starttag(self, tag, attrs):
        classes = dict(attrs).get("class", "") or ""
        if tag == "span":
            skip = "lang-ja" in classes.split()
            self._lang_stack.append(skip)
            if skip:
                self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag in ("h2", "h3", "h4"):
            self._open("heading")
        elif tag == "pre":
            self._open("pre")
        elif tag == "li":
            self._open("li")
        elif tag == "p":
            self._open("p")
        elif tag == "br" and self._kind is not None:
            self._buffer.append("\n")

    def handle_endtag(self, tag):
        if tag == "span":
            if self._lang_stack and self._lang_stack.pop():
                self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag in ("h2", "h3", "h4", "pre", "li", "p"):
            self._close()

    def handle_data(self, data):
        if self._skip_depth:
            return
        if self._kind is None:
            if data.strip():
                self._open("p")
            else:
                return
        self._buffer.append(data)

    def _open(self, kind):
        self._close()
        self._kind = kind
        self._buffer = []

    def _close(self):
        if self._kind is None:
            return
        text = "".join(self._buffer)
        if self._kind != "pre":
            text = re.sub(r"[ \t\r\f\v]*\n[ \t\r\f\v]*", "\n", text)
            text = re.sub(r"[ \t]+", " ", text).strip()
        else:
            text = text.strip("\n")
        if text:
            self.blocks.append((self._kind, text))
        self._kind = None
        self._buffer = []

    def close(self):
        super().close()
        self._close()


def statement_markdown(statement_html: str, problem_id: str, name: str, dataset: str,
                       time_limit_ms: int | None, memory_limit_kb: int | None) -> str:
    parser = _StatementParser()
    parser.feed(statement_html)
    parser.close()
    lines = [f"# {name}", "", f"- CodeNet ID: `{problem_id}`", f"- Dataset: `{dataset}`"]
    if time_limit_ms:
        lines.append(f"- Time limit: `{time_limit_ms} ms`")
    if memory_limit_kb:
        lines.append(f"- Memory limit: `{memory_limit_kb} KB`")
    lines.append("")
    for kind, text in parser.blocks:
        if kind == "heading":
            lines += [f"## {text}", ""]
        elif kind == "pre":
            if lines and lines[-1] == "":
                lines.pop()
            lines += ["```text", text, "```", ""]
        elif kind == "li":
            lines += [f"- {line}" for line in text.split("\n")] + [""]
        else:
            lines += [text, ""]
    return html.unescape("\n".join(lines).rstrip() + "\n")


def judge_dialect(language: str, dialect: str) -> str:
    """Map an AtCoder submission language to a ``config/runtimes.json`` dialect.

    Existing oracle caches use ``C++17``/``Python3`` (see ``testgen.codenet``); Python 2
    submissions go to the ``Python`` (python2) runtime instead of failing under Python 3.
    Unknown values are returned unchanged so the judge reports them as unsupported.
    """
    text = dialect.lower()
    if language == "C++":
        return "C++17"
    if language == "Python":
        return "Python" if re.search(r"python \(2\.|pypy2", text) else "Python3"
    return dialect


def oracle_manifest(manifest: list[dict]) -> list[dict]:
    return [{**row, "dialect": judge_dialect(row["language"], row.get("dialect", "")),
             "original_dialect": row.get("dialect", "")} for row in manifest]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bundle", type=Path, required=True, help="extracted bundle root")
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--problems-root", type=Path, default=Path("data/problems"))
    parser.add_argument("--holdout", type=Path, default=Path("config/evaluation_holdout_50.json"))
    parser.add_argument("--collection", default="Project CodeNet exact-output bundle")
    parser.add_argument("--time-limit-ms", type=int, default=None)
    parser.add_argument("--memory-limit-kb", type=int, default=None)
    parser.add_argument("--with-oracle", action="store_true",
                        help="also copy manifest.json + sources/ into <problem>/oracle "
                             "so oracle runs use the frozen bundle (evaluation sets)")
    args = parser.parse_args()

    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    # exact100-style files list "problems"; eval-set selections split primary/reserves.
    rows = selection.get("problems") or (
        [{**row, "selection_role": "primary"} for row in selection.get("primary", [])]
        + [{**row, "selection_role": "reserve"} for row in selection.get("reserves", [])])
    names = {row["problem_id"]: row for row in rows}
    holdout = {row["problem_id"] for row in
               json.loads(args.holdout.read_text(encoding="utf-8"))["problems"]}
    written = []
    for problem_dir in sorted(path for path in args.bundle.iterdir() if path.is_dir()):
        problem_id = problem_dir.name
        if problem_id in holdout:
            raise SystemExit(f"{problem_id} is in the evaluation holdout; refusing to import")
        target = args.problems_root / problem_id
        if target.exists():
            raise SystemExit(f"{target} already exists; refusing to overwrite")
        row = names.get(problem_id)
        if row is None:
            raise SystemExit(f"{problem_id} has no entry in {args.selection}")
        manifest = json.loads((problem_dir / "manifest.json").read_text(encoding="utf-8"))
        # Per-problem limits recorded by the selection win; the CLI value is a fallback.
        time_limit_ms = row.get("time_limit_ms") or args.time_limit_ms
        memory_limit_kb = row.get("memory_limit_kb") or args.memory_limit_kb
        markdown = statement_markdown((problem_dir / "statement.html").read_text(encoding="utf-8"),
                                      problem_id, row["name"], row.get("dataset", "AtCoder"),
                                      time_limit_ms, memory_limit_kb)
        metadata = {"problem_id": problem_id, "name": row["name"],
                    "dataset": row.get("dataset", "AtCoder"),
                    "curation": {"collection": args.collection, "exact_output": True,
                                 "official_output_requirement": row.get("official_output_requirement"),
                                 "bundle_sources": len(manifest)}}
        if time_limit_ms:
            metadata["time_limit_ms"] = time_limit_ms
        if memory_limit_kb:
            metadata["memory_limit_kb"] = memory_limit_kb
        for key in ("selection_role", "difficulty", "category", "contest"):
            if row.get(key):
                metadata["curation"][key] = row[key]
        target.mkdir(parents=True)
        if args.with_oracle:
            (target / "oracle").mkdir()
            (target / "oracle" / "manifest.json").write_text(
                json.dumps(oracle_manifest(manifest), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8", newline="\n")
            shutil.copytree(problem_dir / "sources", target / "oracle" / "sources")
        (target / "statement.md").write_text(markdown, encoding="utf-8", newline="\n")
        (target / "metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf-8", newline="\n")
        written.append(problem_id)
    print(json.dumps({"imported": len(written), "problem_ids": written}, indent=2))


if __name__ == "__main__":
    main()
