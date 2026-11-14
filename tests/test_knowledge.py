import io
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from testgen.infrastructure.conversation_responder import OllamaConversationResponder
from testgen.infrastructure.statements import OllamaStatementComposer
from testgen.knowledge import (
    Document,
    KnowledgeBase,
    KnowledgeStore,
    SourceError,
    Sources,
    find_links,
    search_terms,
    source_of,
    strip_code,
)
from testgen.knowledge.sources import HttpFetcher, html_text

DSU_ARTICLE = """# Disjoint Set Union

DSU keeps a forest; every set is a tree whose root is the representative.

## Union by size

Always attach the smaller tree below the root of the larger one. First find both roots.

```cpp
void union_sets(int a, int b) { a = find_set(a); b = find_set(b); if (a != b) parent[b] = a; }
```

## Path compression

find_set makes every visited vertex point at the root.
"""

SEGTREE_ARTICLE = "# Segment Tree\n\nA segment tree answers range sum queries with point updates in O(log n).\n"

CSES_HTML = """<html><head><title>CSES - Road Construction</title></head><body>
<ul class="task-constraints"><li><b>Time limit:</b> 1.00 s</li></ul>
<div class="md"><p>There are <span class="math">n</span> cities.</p>
<h1 id="input">Input</h1><p>Two integers.</p>
<h1>Example</h1><p>Input:</p><pre>5 3
1 2
</pre></div><script>var x = 1;</script></body></html>"""


class FakeFetcher:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def get(self, url, *, data=None, headers=None):
        self.calls.append(url)
        if url not in self.pages:
            raise SourceError(f"{url} answered HTTP 403")
        return self.pages[url]


def make_kb(pages=None, docs=(DSU_ARTICLE, SEGTREE_ARTICLE)):
    store = KnowledgeStore(":memory:")
    for text in docs:
        title = text.splitlines()[0].lstrip("# ")
        url = "https://cp-algorithms.com/" + title.lower().replace(" ", "_") + ".html"
        store.put(Document(url, "cp-algorithms", "algorithm", title, text))
    store.put_cf_problems(
        [
            {"contestId": 25, "index": "D", "name": "Roads not only in Berland", "rating": 1900, "tags": ["dsu"]},
            {"contestId": 1167, "index": "C", "name": "News Distribution", "rating": 1400, "tags": ["dsu", "graphs"]},
        ]
    )
    fetcher = FakeFetcher(pages or {})
    return KnowledgeBase(store, Sources(fetcher)), fetcher


def test_only_allowlisted_https_hosts_are_trusted():
    assert source_of("https://codeforces.com/problemset/problem/1/A") == "codeforces"
    assert source_of("https://cses.fi/problemset/task/1676") == "cses"
    assert source_of("http://cses.fi/problemset/task/1676") is None
    assert source_of("https://evil.example/codeforces.com") is None
    assert source_of("https://raw.githubusercontent.com/cp-algorithms/cp-algorithms/main/src/a.md") == "cp-algorithms"
    assert source_of("https://raw.githubusercontent.com/someone/else/main/a.md") is None
    with pytest.raises(SourceError):
        HttpFetcher().get("https://example.com/")


def test_find_links_picks_trusted_problem_links_only():
    text = "xem https://cses.fi/problemset/task/1676, và https://codeforces.com/contest/1857/problem/C. https://x.y/z"
    assert find_links(text) == [
        "https://cses.fi/problemset/task/1676",
        "https://codeforces.com/contest/1857/problem/C",
    ]


def test_html_text_keeps_statement_and_samples_drops_scripts():
    text = html_text(CSES_HTML, tag="div", marker="md")
    assert "There are n cities." in text and "## Input" in text
    assert "```text\n5 3\n1 2\n```" in text
    assert "var x" not in text


def test_glossary_maps_vietnamese_to_english_terms_and_tags():
    terms, tags = search_terms("Bài này dùng quy hoạch động hay DSU?")
    assert "dynamic programming" in terms and "disjoint set union" in terms
    assert {"dp", "dsu"} <= set(tags)
    # "yêu cầu" (requirement) must not be read as "cầu" (bridge).
    assert "bridges" not in search_terms("yêu cầu in ra đáp án")[0]


def test_search_ranks_named_technique_and_strip_code_hides_implementation():
    kb, _ = make_kb()
    passages = kb.search("vì sao union trong DSU phải tìm gốc?", limit=2)
    assert passages and passages[0].title == "Disjoint Set Union"
    tutor = kb.as_context(kb.search("dsu union by size", limit=3), code=False)
    assert all("parent[b]" not in row["excerpt"] for row in tutor)
    solver = kb.as_context(kb.search("dsu union by size", limit=3), code=True)
    assert any("parent[b]" in row["excerpt"] for row in solver)
    assert "x = 1" not in strip_code("idea `x = 1;` done") and "idea" in strip_code("idea `x = 1;`")


def test_practice_problems_respect_rating_cap():
    kb, _ = make_kb()
    found = kb.practice("tôi bị kẹt ở bài DSU", max_rating=1600)
    assert [item["title"] for item in found] == ["1167C. News Distribution"]
    assert found[0]["url"] == "https://codeforces.com/problemset/problem/1167/C"


def test_linked_problem_is_fetched_once_then_cached():
    kb, fetcher = make_kb({"https://cses.fi/problemset/task/1676": CSES_HTML})
    docs, errors = kb.resolve_links("https://cses.fi/problemset/task/1676")
    assert not errors and docs[0].title == "Road Construction" and "Time limit" in docs[0].text
    kb.resolve_links("lại https://cses.fi/problemset/task/1676")
    assert fetcher.calls.count("https://cses.fi/problemset/task/1676") == 1


def test_blocked_codeforces_page_falls_back_to_api_metadata():
    api = json.dumps(
        {
            "status": "OK",
            "result": {"problems": [{"contestId": 1857, "index": "C", "name": "Assembly", "tags": ["sortings"]}]},
        }
    )
    kb, _ = make_kb({"https://codeforces.com/api/problemset.problems": api})
    docs, _ = kb.resolve_links("https://codeforces.com/problemset/problem/1857/C")
    assert docs[0].text == "" and docs[0].meta["tags"] == ["sortings"]


class RecordingClient:
    def __init__(self):
        self.prompts = []

    def ask_json(self, prompt, **_):
        self.prompts.append(prompt)
        return {
            "problem_id": "road",
            "title": "Road",
            "statement": "# Road\n\nCount the connected components after every new road is built.\n\n"
            "## Sample Input 1\n```text\n1\n```\n## Sample Output 1\n```text\n1\n```\n",
            "assistant_message": "ok",
        }


def test_composer_imports_linked_statement_verbatim():
    kb, _ = make_kb({"https://cses.fi/problemset/task/1676": CSES_HTML})
    client = RecordingClient()
    OllamaStatementComposer(client, knowledge=kb).compose("Lấy bài https://cses.fi/problemset/task/1676")
    assert "<source_problems>" in client.prompts[0] and "There are n cities." in client.prompts[0]
    assert "Source: <url>" in client.prompts[0]


def test_composer_refuses_to_invent_a_problem_from_an_unreadable_link():
    kb, _ = make_kb()
    with pytest.raises(ValueError, match="dán nội dung đề"):
        OllamaStatementComposer(RecordingClient(), knowledge=kb).compose("https://cses.fi/problemset/task/9999")


def test_composer_adds_technique_references_for_new_problems():
    kb, _ = make_kb()
    client = RecordingClient()
    OllamaStatementComposer(client, knowledge=kb).compose("Tạo một bài về DSU cho người mới")
    assert "<technique_references>" in client.prompts[0] and "parent[b]" not in client.prompts[0]


def test_tutor_prompt_carries_code_free_references_and_practice():
    kb, _ = make_kb()
    client = SimpleNamespace(
        url="http://127.0.0.1:11434", api_style="ollama", model="m", max_output_tokens=1024, timeout_seconds=5
    )
    chat = SimpleNamespace(id="c1", problem_version=SimpleNamespace(statement="Cho n đỉnh, nối cạnh, đếm thành phần."))
    user = SimpleNamespace(role=SimpleNamespace(value="user"), content="DSU union là gì vậy?")
    frames = json.dumps({"message": {"content": "Gợi ý"}, "done": True}).encode() + b"\n"
    opener = SimpleNamespace(open=MagicMock(return_value=io.BytesIO(frames)))
    with patch("urllib.request.build_opener", return_value=opener):
        assert list(OllamaConversationResponder(client, knowledge=kb).stream_reply(chat, [user], [], [])) == ["Gợi ý"]
    prompt = json.loads(opener.open.call_args.args[0].data)["messages"][0]["content"]
    assert "trusted_references" in prompt and "Disjoint Set Union" in prompt
    assert "practice_problems" in prompt and "1167C" in prompt
    assert "parent[b]" not in prompt and "Never copy or paraphrase code" in prompt


def test_tutor_survives_a_broken_knowledge_base():
    broken = SimpleNamespace(resolve_links=MagicMock(side_effect=RuntimeError("db gone")))
    chat = SimpleNamespace(id="c1", problem_version=SimpleNamespace(statement="x"))
    user = SimpleNamespace(role=SimpleNamespace(value="user"), content="hi")
    assert OllamaConversationResponder(None, knowledge=broken).references(chat, [user]) == {}


def test_solver_gets_advisory_algorithm_references(tmp_path: Path):
    from testgen.generation.solutions import SolutionGenerationService

    kb, _ = make_kb()
    service = SolutionGenerationService(SimpleNamespace(), knowledge=kb, store=SimpleNamespace(write_json=MagicMock()))
    block = service.algorithm_references("Merge sets with DSU, union by size, then answer queries.", tmp_path)
    assert block.startswith("<algorithm_references>") and "the statement is authoritative" in block
    assert "parent[b]" in block  # Internal solver may read implementations.
    assert SolutionGenerationService(SimpleNamespace()).algorithm_references("dsu", tmp_path) == ""
