"""Regression coverage for account-scoped, nonblocking product conversations."""

from __future__ import annotations

import io
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from testgen.api.app import create_app
from testgen.infrastructure.conversation_responder import OllamaConversationResponder
from testgen.model.use_cases.chats import ChatNotFoundError, request_owner

STATEMENT = """# Sum

## Problem
Read two integers and print their sum. Each integer fits in 64 bits.

## Input
One line containing two integers a and b.

## Output
Print a + b.

## Sample Input 1
```text
1 2
```

## Sample Output 1
```text
3
```
"""


class FakeResponder:
    def stream_reply(self, chat, messages, memory, prior_chats):
        assert chat.problem_version.statement == STATEMENT
        assert messages[-1].content == "Giải thích cách cộng"
        assert prior_chats[0].id == chat.id
        yield "## Cách làm\n\n"
        yield "Cộng hai số rồi in kết quả."


def test_chat_lifecycle_is_account_scoped_and_generation_is_explicit():
    root = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(dir=root / ".test-tmp") as temp:
        app = create_app(project_root=root, jobs_root=Path(temp) / "jobs", chat_db_path=Path(temp) / "product.db")
        app.state.conversations.responder = FakeResponder()
        owner_token = request_owner.set("usr_alice")
        try:
            chats = app.state.chats
            conversations = app.state.conversations
            chat = chats.create(problem_id="sum", statement=STATEMENT)
            assert chat.generation_job_id is None
            assert chats.list_recent()[0].id == chat.id

            sent = conversations.send(chat.id, "Giải thích cách cộng")
            assert sent.content == "Giải thích cách cộng"
            run_id = conversations.runs(chat.id)[0]["id"]
            for _ in range(100):
                run = conversations.run(chat.id, run_id)
                if run["status"] == "succeeded":
                    break
                time.sleep(0.01)
            assert run["status"] == "succeeded"
            assert [event["status"] for event in conversations.run_events(chat.id, run_id)] == [
                "queued",
                "running",
                "delta",
                "delta",
                "succeeded",
            ]
            assert (
                "".join(
                    event["delta"] for event in conversations.run_events(chat.id, run_id) if event["status"] == "delta"
                )
                == "## Cách làm\n\nCộng hai số rồi in kết quả."
            )
            assert [item.content for item in conversations.messages(chat.id)] == [
                "Giải thích cách cộng",
                "## Cách làm\n\nCộng hai số rồi in kết quả.",
            ]
            assert chats.get(chat.id).generation_job_id is None

            revised = chats.revise_statement(chat.id, STATEMENT + "\nExtra note.\n")
            assert revised.problem_version.id != chat.problem_version.id
            assert len(chats.statement_versions(chat.id)) == 2

            chats.archive(chat.id)
            assert chats.list_recent(archived=True)[0].id == chat.id
            chats.delete(chat.id)
            assert chats.list_recent(deleted=True)[0].id == chat.id
            chats.restore(chat.id)

            other_token = request_owner.set("usr_bob")
            try:
                assert chats.list_recent() == []
                try:
                    chats.get(chat.id)
                except ChatNotFoundError:
                    pass
                else:
                    raise AssertionError("another account accessed the chat")
            finally:
                request_owner.reset(other_token)
        finally:
            request_owner.reset(owner_token)
            app.state.conversations.shutdown()
            app.state.jobs.shutdown()
            app.state.submission_manager.shutdown()


def test_ollama_reply_stream_emits_markdown_chunks():
    client = SimpleNamespace(
        url="http://127.0.0.1:11434",
        api_style="ollama",
        model="local",
        max_output_tokens=4096,
        timeout_seconds=5,
    )
    chat = SimpleNamespace(problem_version=SimpleNamespace(statement=STATEMENT), title="Sum")
    user = SimpleNamespace(role=SimpleNamespace(value="user"), content="Help")
    frames = (
        b"\n".join(
            json.dumps(item).encode()
            for item in [
                {"message": {"content": "## Steps\n"}, "done": False},
                {"message": {"content": "Add two values."}, "done": False},
                {"message": {"content": ""}, "done": True},
            ]
        )
        + b"\n"
    )
    opener = SimpleNamespace(open=MagicMock(return_value=io.BytesIO(frames)))
    with patch("urllib.request.build_opener", return_value=opener):
        chunks = list(OllamaConversationResponder(client).stream_reply(chat, [user], [], []))
    assert chunks == ["## Steps\n", "Add two values."]
    request = opener.open.call_args.args[0]
    assert json.loads(request.data)["stream"] is True


class CodeAwareResponder:
    def __init__(self):
        self.seen = []

    def stream_reply(self, chat, messages, memory, prior_chats, learner_code=None):
        self.seen.append(learner_code)
        yield "Xem lại điều kiện dừng của vòng lặp."


def _wait_run(conversations, chat_id):
    run_id = conversations.runs(chat_id)[0]["id"]
    for _ in range(200):
        if conversations.run(chat_id, run_id)["status"] in {"succeeded", "failed"}:
            return
        time.sleep(0.01)


def test_editor_code_is_read_once_then_cooldown_withholds_it():
    root = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(dir=root / ".test-tmp") as temp:
        app = create_app(project_root=root, jobs_root=Path(temp) / "jobs", chat_db_path=Path(temp) / "product.db")
        responder = CodeAwareResponder()
        app.state.conversations.responder = responder
        owner_token = request_owner.set("usr_alice")
        try:
            conversations = app.state.conversations
            chat = app.state.chats.create(problem_id="sum", statement=STATEMENT)

            plain = conversations.send(chat.id, "Ý tưởng là gì?")
            _wait_run(conversations, chat.id)
            assert responder.seen[-1] is None and "📎" not in plain.content

            first = conversations.send(chat.id, "Code mình sai đâu?", code="a, b = 1\nprint(a+b)", language="python3")
            _wait_run(conversations, chat.id)
            assert responder.seen[-1].code == "a, b = 1\nprint(a+b)"
            assert "AI đã đọc code đang viết · python3 · 2 dòng" in first.content

            again = conversations.send(chat.id, "Thế giờ sao?", code="a, b = 1, 2\nprint(a+b)", language="python3")
            _wait_run(conversations, chat.id)
            assert responder.seen[-1].code is None and responder.seen[-1].wait_seconds > 0
            assert "📎" not in again.content
        finally:
            request_owner.reset(owner_token)
            app.state.conversations.shutdown()
            app.state.jobs.shutdown()
            app.state.submission_manager.shutdown()


def test_prompt_carries_code_rules_and_cooldown_rules():
    from testgen.infrastructure.conversation_responder import _code_rules
    from testgen.model.use_cases.conversations import CodeAttachment

    context: dict = {}
    rules = _code_rules(CodeAttachment("python3", "print(1)", 0), context)
    assert context["learner_editor_code"]["code"] == "print(1)"
    assert "at most ONE" in rules and "Do not rewrite" in rules
    context = {}
    rules = _code_rules(CodeAttachment("python3", None, 240), context)
    assert "learner_editor_code" not in context and "4 minute" in rules
