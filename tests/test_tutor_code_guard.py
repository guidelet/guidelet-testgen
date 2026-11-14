from testgen.infrastructure.conversation_responder import CODE_BLOCKED_NOTICE, CodeGuard, looks_like_code


def run(chunks):
    guard = CodeGuard()
    out = []
    for chunk in chunks:
        out.extend(guard.feed(chunk))
        if guard.blocked:
            break
    out.extend(guard.flush())
    return "".join(out), guard.blocked


def test_prose_passes_through_unchanged():
    text = "## Gợi ý\n- Hãy nghĩ xem nếu dãy rỗng thì sao.\n- Độ phức tạp O(n) là đủ.\nThử tự làm nhé."
    out, blocked = run([text[i : i + 7] for i in range(0, len(text), 7)])
    assert out == text and not blocked


def test_code_fence_stops_stream_and_keeps_prior_prose():
    out, blocked = run(["Ý tưởng: đếm từng phần tử.\n", "```py", "thon\nn = int(input())\n```\n"])
    assert blocked
    assert out == "Ý tưởng: đếm từng phần tử.\n" + CODE_BLOCKED_NOTICE
    assert "input" not in out


def test_unfenced_code_lines_are_blocked():
    for line in [
        "def solve(a):",
        "for x in a:",
        "for (int i = 0; i < n; i++) {",
        "#include <bits/stdc++.h>",
        "n = int(input())",
        "    print(ans)",
        "cout << ans << endl;",
        "dp[i] = dp[i - 1] + a[i];",
        "Hãy dùng `dp[i] = max(dp[i-1], a[i])` nhé.",
        "if x % 2 == 0:",
    ]:
        assert looks_like_code(line), line


def test_prose_is_not_mistaken_for_code():
    for line in [
        "Nếu n = 0 thì đáp án là bao nhiêu?",
        "Thử với ví dụ nhỏ: dãy 1 2 3.",
        "Bạn có thể dùng một biến đếm.",
        "Độ phức tạp O(n log n).",
        "Hãy để ý biến `count`.",
    ]:
        assert not looks_like_code(line), line


def test_short_hidden_block_is_withheld_and_reply_continues():
    text = "Ví dụ:\n```text\ncha: 1 1 3\n```\nSau đó gộp hai nhóm lại.\n"
    out, blocked = run([text])
    assert blocked and "cha: 1 1 3" not in out
    assert "Sau đó gộp hai nhóm lại." in out and out.endswith(CODE_BLOCKED_NOTICE)


def test_long_implementation_stops_the_reply():
    code = "".join(f"x{i} = int(input())\n" for i in range(10))
    out, blocked = run(["Ý tưởng.\n", code, "Phần sau.\n"])
    assert blocked and "input" not in out and "Phần sau" not in out
    assert out == "Ý tưởng.\n" + CODE_BLOCKED_NOTICE
