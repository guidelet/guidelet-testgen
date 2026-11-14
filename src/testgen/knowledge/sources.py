"""Fetch documents from an allowlist of trusted competitive-programming sources.

Only hosts in ``SOURCES`` are ever contacted, redirects are re-checked against the
allowlist, and responses are size-capped. Problem sources (Codeforces, LeetCode,
CSES, VNOJ) give statements; algorithm sources (cp-algorithms) give explanations.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urlsplit

USER_AGENT = "KtoxzJudge-RAG/1.0 (educational judge; low-volume)"
MAX_BYTES = 3 * 1024 * 1024
TIMEOUT_SECONDS = 20

# host -> source name. Anything else is refused before a socket is opened.
SOURCES = {
    "codeforces.com": "codeforces",
    "www.codeforces.com": "codeforces",
    "leetcode.com": "leetcode",
    "cses.fi": "cses",
    "oj.vnoj.info": "vnoj",
    "vnoj.info": "vnoj",
    "cp-algorithms.com": "cp-algorithms",
    "raw.githubusercontent.com": "cp-algorithms",
    "api.github.com": "cp-algorithms",
}
# Shared hosts are only trusted for the cp-algorithms repository.
_SHARED_HOST_PREFIX = {
    "raw.githubusercontent.com": "/cp-algorithms/cp-algorithms/",
    "api.github.com": "/repos/cp-algorithms/cp-algorithms/",
}

CP_ALGORITHMS_RAW = "https://raw.githubusercontent.com/cp-algorithms/cp-algorithms/main/src/"
CP_ALGORITHMS_TREE = "https://api.github.com/repos/cp-algorithms/cp-algorithms/git/trees/main?recursive=1"


class SourceError(RuntimeError):
    """A trusted source could not be read (blocked, offline, not found)."""


@dataclass
class Document:
    url: str
    source: str
    kind: str  # "problem" | "algorithm"
    title: str
    text: str
    meta: dict = field(default_factory=dict)


def source_of(url: str) -> str | None:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.username or parts.password:
        return None
    host = (parts.hostname or "").lower()
    if host not in SOURCES:
        return None
    prefix = _SHARED_HOST_PREFIX.get(host)
    if prefix and not parts.path.startswith(prefix):
        return None
    return SOURCES[host]


class _AllowlistRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if source_of(newurl) is None:
            raise SourceError(f"redirect to an untrusted host refused: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class HttpFetcher:
    def __init__(self, timeout: float = TIMEOUT_SECONDS):
        self.timeout = timeout
        self.opener = urllib.request.build_opener(_AllowlistRedirects())

    def get(self, url: str, *, data: bytes | None = None, headers: dict | None = None) -> str:
        if source_of(url) is None:
            raise SourceError(f"not a trusted source: {url}")
        request = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, **(headers or {})})
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                body = response.read(MAX_BYTES + 1)
        except urllib.error.HTTPError as error:
            raise SourceError(f"{url} answered HTTP {error.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise SourceError(f"{url} is unreachable: {error}") from None
        if len(body) > MAX_BYTES:
            raise SourceError(f"{url} is larger than {MAX_BYTES} bytes")
        return body.decode("utf-8", errors="replace")


class _HtmlToText(HTMLParser):
    """Keep the text inside the first element matching (tag, class or id); format lightly."""

    BLOCK = {"p", "div", "li", "br", "tr", "section", "ul", "ol", "table"}
    SKIP = {"script", "style", "noscript", "svg", "head"}

    def __init__(self, tag: str | None, marker: str | None):
        super().__init__(convert_charrefs=True)
        self.tag, self.marker = tag, marker
        self.depth = 0 if marker else 1  # >0 while inside the wanted region
        self.done = False
        self.skip = 0
        self.pre = 0
        self.out: list[str] = []

    def _matches(self, tag, attrs) -> bool:
        if self.tag and tag != self.tag:
            return False
        values = " ".join(f"{v}" for k, v in attrs if k in {"class", "id"} and v)
        return self.marker in values.split() or self.marker == dict(attrs).get("id")

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        if self.depth == 0:
            if self._matches(tag, attrs):
                self.depth = 1
            return
        if tag not in {"br", "img", "hr", "input", "meta", "link"}:
            self.depth += 1
        if tag in self.SKIP:
            self.skip += 1
        elif tag == "pre":
            self.pre += 1
            self.out.append("\n```text\n")
        elif tag in {"h1", "h2", "h3", "h4"}:
            self.out.append("\n\n## ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if self.done or self.depth == 0:
            return
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag == "pre" and self.pre:
            self.pre -= 1
            if self.out:
                self.out[-1] = self.out[-1].rstrip("\n")
            self.out.append("\n```\n")
        elif tag in {"h1", "h2", "h3", "h4", "p"}:
            self.out.append("\n")
        self.depth -= 1
        if self.depth == 0 and self.marker:
            self.done = True

    def handle_data(self, data):
        if self.depth and not self.done and not self.skip:
            self.out.append(data if self.pre else re.sub(r"\s+", " ", data))

    def text(self) -> str:
        value = "".join(self.out)
        value = re.sub(r"[ \t]+\n", "\n", value)
        return re.sub(r"\n{3,}", "\n\n", value).strip()


def html_text(html: str, *, tag: str | None = None, marker: str | None = None) -> str:
    parser = _HtmlToText(tag, marker)
    parser.feed(html)
    return parser.text()


def html_title(html: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
    return re.sub(r"\s+", " ", match.group(1)).strip() if match else ""


# ---------------------------------------------------------------------------
# Problem sources
# ---------------------------------------------------------------------------

_CF_LINK = re.compile(
    r"https://(?:www\.)?codeforces\.com/(?:problemset/problem/(\d+)/([A-Za-z]\d?)"
    r"|(?:contest|gym)/(\d+)/problem/([A-Za-z]\d?))"
)
_CSES_LINK = re.compile(r"https://cses\.fi/problemset/task/(\d+)")
_VNOJ_LINK = re.compile(r"https://(?:oj\.)?vnoj\.info/problem/([\w-]+)")
_LEETCODE_LINK = re.compile(r"https://leetcode\.com/problems/([a-z0-9-]+)")
_CPALGO_LINK = re.compile(r"https://cp-algorithms\.com/([\w/-]+)\.html")
LINK_PATTERN = re.compile(
    r"https://(?:www\.)?(?:codeforces\.com|cses\.fi|(?:oj\.)?vnoj\.info|leetcode\.com|cp-algorithms\.com)/[^\s)\]>\"']+"
)


def find_links(text: str) -> list[str]:
    return list(dict.fromkeys(match.rstrip(".,;") for match in LINK_PATTERN.findall(text or "")))


class Sources:
    """Turn a trusted URL into a Document. Network failures raise SourceError."""

    def __init__(self, fetcher: HttpFetcher | None = None):
        self.fetcher = fetcher or HttpFetcher()
        self._cf_index: dict | None = None

    def fetch(self, url: str) -> Document:
        if match := _CF_LINK.match(url):
            contest, index = match.group(1) or match.group(3), (match.group(2) or match.group(4)).upper()
            return self.codeforces(contest, index)
        if match := _CSES_LINK.match(url):
            return self.cses(match.group(1))
        if match := _VNOJ_LINK.match(url):
            return self.vnoj(match.group(1))
        if match := _LEETCODE_LINK.match(url):
            return self.leetcode(match.group(1))
        if match := _CPALGO_LINK.match(url):
            return self.cp_algorithms(match.group(1) + ".md")
        raise SourceError(f"unsupported link: {url}")

    # Codeforces ---------------------------------------------------------
    def codeforces_problems(self) -> list[dict]:
        """Official API: every problem with name, tags and rating (no statements)."""
        payload = json.loads(self.fetcher.get("https://codeforces.com/api/problemset.problems"))
        if payload.get("status") != "OK":
            raise SourceError(f"Codeforces API: {payload.get('comment', 'failed')}")
        return payload["result"]["problems"]

    def codeforces(self, contest: str, index: str) -> Document:
        url = f"https://codeforces.com/problemset/problem/{contest}/{index}"
        meta = {"contest": contest, "index": index}
        try:
            html = self.fetcher.get(url)
        except SourceError as error:
            # Problem pages sit behind bot protection; the API still gives metadata,
            # and the caller must ask the user to paste the statement.
            if self._cf_index is None:
                try:
                    self._cf_index = {f"{p['contestId']}{p['index']}": p for p in self.codeforces_problems()}
                except SourceError:
                    self._cf_index = {}
            problem = self._cf_index.get(f"{contest}{index}")
            if problem is None:
                raise
            meta |= {"tags": problem.get("tags", []), "rating": problem.get("rating"), "statement_blocked": str(error)}
            return Document(url, "codeforces", "problem", f"{contest}{index}. {problem['name']}", "", meta)
        text = html_text(html, tag="div", marker="problem-statement")
        if not text:
            raise SourceError(f"{url}: statement not found in page")
        title = html_text(html, tag="div", marker="title") or f"Codeforces {contest}{index}"
        return Document(url, "codeforces", "problem", title, text, meta)

    # CSES ---------------------------------------------------------------
    def cses(self, task: str) -> Document:
        url = f"https://cses.fi/problemset/task/{task}"
        html = self.fetcher.get(url)
        text = html_text(html, tag="div", marker="md")
        if not text:
            raise SourceError(f"{url}: statement not found in page")
        limits = html_text(html, tag="ul", marker="task-constraints")
        title = html_title(html).split(" - ")[-1] or f"CSES {task}"
        return Document(url, "cses", "problem", title, f"{limits}\n\n{text}".strip(), {"task": task})

    # VNOJ ---------------------------------------------------------------
    def vnoj(self, code: str) -> Document:
        url = f"https://oj.vnoj.info/problem/{code}"
        html = self.fetcher.get(url)
        text = html_text(html, tag="div", marker="content-description")
        if not text:
            raise SourceError(f"{url}: statement not found in page")
        return Document(url, "vnoj", "problem", html_title(html).split(" - ")[0] or code, text, {"code": code})

    # LeetCode -----------------------------------------------------------
    def leetcode(self, slug: str) -> Document:
        """Read one problem the user linked through LeetCode's public question query."""
        query = {
            "query": "query q($s: String!) { question(titleSlug: $s) "
            "{ title content difficulty isPaidOnly topicTags { name } } }",
            "variables": {"s": slug},
        }
        body = self.fetcher.get(
            "https://leetcode.com/graphql",
            data=json.dumps(query).encode(),
            headers={"Content-Type": "application/json", "Referer": f"https://leetcode.com/problems/{slug}/"},
        )
        question = (json.loads(body).get("data") or {}).get("question")
        if not question or not question.get("content"):
            raise SourceError(f"LeetCode problem {slug} is unavailable or premium-only")
        tags = [tag["name"] for tag in question.get("topicTags") or []]
        return Document(
            f"https://leetcode.com/problems/{slug}/",
            "leetcode",
            "problem",
            question["title"],
            html_text(question["content"]),
            {"tags": tags, "difficulty": question.get("difficulty")},
        )

    # cp-algorithms ------------------------------------------------------
    def cp_algorithms_paths(self) -> list[str]:
        tree = json.loads(self.fetcher.get(CP_ALGORITHMS_TREE)).get("tree", [])
        return [
            item["path"][len("src/") :]
            for item in tree
            if item.get("type") == "blob"
            and item["path"].startswith("src/")
            and item["path"].endswith(".md")
            and not item["path"].endswith(("index.md", "README.md"))
            and "/" in item["path"][len("src/") :]
        ]

    def cp_algorithms(self, path: str) -> Document:
        markdown = self.fetcher.get(CP_ALGORITHMS_RAW + path)
        markdown = re.sub(r"^---\n.*?\n---\n", "", markdown, flags=re.S)  # front matter
        heading = re.search(r"^#\s+(.+)$", markdown, re.M)
        title = heading.group(1).strip() if heading else path.rsplit("/", 1)[-1][:-3].replace("_", " ")
        url = "https://cp-algorithms.com/" + path[:-3] + ".html"
        return Document(url, "cp-algorithms", "algorithm", title, markdown, {"path": path})
