"""Declarative language/runtime selection shared by generation and judging."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .domain import Solution


DEFAULT_CATALOG = Path(__file__).resolve().parents[1] / "config" / "runtimes.json"


_CPP_STANDARD = re.compile(r"^(?:gnu )?c\+\+(0x|11|14|17|20)\b")


def atcoder_dialect(language: str, dialect: str) -> str:
    """Map a raw AtCoder submission language to a ``config/runtimes.json`` dialect.

    ``C++14 (GCC 5.4.1)`` -> ``C++14``; unversioned ``C++ (GCC 9.2.1)``/``(Clang ...)``
    was gnu++17 on AtCoder (2020 update), ``C++ (GCC 5.4.1)`` was gnu++14;
    ``Python (3.4.3)``/``PyPy3 (...)`` -> ``Python3``, Python 2/PyPy2 -> ``Python``;
    any Java/C version -> ``Java``/``C``. Unknown values are returned unchanged.
    """
    text = dialect.strip().lower()
    if language == "C++":
        match = _CPP_STANDARD.match(text)
        if match:
            return "C++11" if match.group(1) == "0x" else f"C++{match.group(1)}"
        if text.startswith("c++ ("):
            return "C++14" if "gcc 5." in text else "C++17"
    elif language == "Python":
        if re.match(r"^(python \(2\.|python ?2\b|pypy ?2\b)", text):
            return "Python"
        if re.match(r"^(python|pypy)", text):
            return "Python3"
    elif language == "Java" and text.startswith("java"):
        return "Java"
    elif language == "C" and re.match(r"^c \(", text):
        return "C"
    return dialect


@dataclass(frozen=True)
class RuntimeSpec:
    id: str
    language: str
    dialects: tuple[str, ...]
    extension: str
    source_file: str
    image: str
    compile: str
    execute: str
    llm: bool = False


class RuntimeCatalog:
    def __init__(self, path: Path = DEFAULT_CATALOG):
        self.path = path
        data = json.loads(path.read_text(encoding="utf-8"))
        self.images: dict[str, dict] = data["images"]
        self.prompt_notes: tuple[str, ...] = tuple(data.get("prompt_notes", []))
        self.runtimes = [RuntimeSpec(**{**row, "dialects": tuple(row["dialects"])})
                         for row in data["runtimes"]]
        self._by_language_dialect: dict[tuple[str, str], RuntimeSpec] = {}
        self.extensions: dict[str, str] = {}
        for runtime in self.runtimes:
            if runtime.image not in self.images:
                raise ValueError(f"Unknown image {runtime.image} for {runtime.id}")
            if runtime.language in self.extensions and self.extensions[runtime.language] != runtime.extension:
                raise ValueError(f"Inconsistent extension for {runtime.language}")
            self.extensions[runtime.language] = runtime.extension
            for dialect in runtime.dialects:
                key = (runtime.language, dialect)
                if key in self._by_language_dialect:
                    raise ValueError(f"Duplicate runtime for {key}")
                self._by_language_dialect[key] = runtime

    def resolve(self, solution: Solution) -> RuntimeSpec:
        key = (solution.language, solution.dialect)
        if key in self._by_language_dialect:
            return self._by_language_dialect[key]
        # A raw AtCoder label (e.g. from a live CodeNet fetch) is mapped only when
        # the exact catalog name is absent, so cached dialects never change meaning.
        normalized = (solution.language, atcoder_dialect(solution.language, solution.dialect))
        if normalized in self._by_language_dialect:
            return self._by_language_dialect[normalized]
        raise ValueError(f"No runtime for language/dialect {key}")

    def llm_languages(self) -> list[str]:
        return list(dict.fromkeys(runtime.language for runtime in self.runtimes if runtime.llm))

    def images_to_build(self, include_oracle: bool) -> list[dict]:
        return [image for image in self.images.values()
                if include_oracle or not image.get("oracle_only", False)]
