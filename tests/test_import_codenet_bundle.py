import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("import_codenet_bundle",
                                              ROOT / "scripts" / "import_codenet_bundle.py")
importer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(importer)

HTML = """<span class="lang-ja"><p>日本語</p></span><span class="lang-en">
<p>Score : <var>300</var> points</p>
<h3>Problem Statement</h3><p>Given <var>N</var>, print <var>2N</var>.</p>
<h3>Constraints</h3><ul><li><var>1 \\leq N &lt; 10</var></li></ul>
<h3>Input</h3><p>Input is given in the following format:</p><pre><var>N</var>
</pre>
<h3>Sample Input 1</h3><pre>3
</pre>
<h3>Sample Output 1</h3><pre>6
</pre></span>"""


def test_statement_markdown_matches_repo_layout_and_drops_japanese():
    text = importer.statement_markdown(HTML, "p1", "ABC - Double", "AtCoder", None, None)
    assert text.startswith("# ABC - Double\n\n- CodeNet ID: `p1`\n- Dataset: `AtCoder`\n")
    assert "日本語" not in text
    assert "- 1 \\leq N < 10" in text
    assert "## Sample Input 1\n```text\n3\n```" in text
    assert "## Sample Output 1\n```text\n6\n```" in text
    assert "Time limit" not in text


def test_samples_are_parsed_by_pipeline():
    spec = importlib.util.spec_from_file_location("problem", ROOT / "testgen" / "problem.py")
    problem = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(problem)
    text = importer.statement_markdown(HTML, "p1", "ABC - Double", "AtCoder", 2000, 1048576)
    assert problem.samples(text) == [("3\n", "6\n")]
    assert "- Time limit: `2000 ms`" in text
