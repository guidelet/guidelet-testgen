from __future__ import annotations

import ast
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from testgen.api.app import create_app
from testgen.controller.schemas import (
    CreateChatRequest,
    ProductGenerationOptions,
    StartChatRequest,
)
from testgen.infrastructure.persistence import SqliteChatRepository
from testgen.infrastructure.statements import OllamaStatementComposer
from testgen.model.entities import ChatStatus, StatementDraft
from testgen.model.entities import TestSuiteStatus as SuiteStatus
from testgen.model.policies import SuiteNotReadyError
from testgen.model.use_cases import ChatService, GenerationProgressService, SuitePublicationService

STATEMENT = """# Sum two integers

Given two signed integers, print their sum. Both values fit in 64-bit integers.

## Input

One line containing two integers `a` and `b`.

## Output

Print the value `a + b` followed by a newline.
"""


class FakeStatementComposer:
    def compose(self, user_message: str) -> StatementDraft:
        return StatementDraft(
            problem_id="sum-chat",
            title="Sum from chat",
            statement=STATEMENT,
            assistant_message="Mình đã dựng statement và bắt đầu sinh testcase.",
        )


class SequencedStatementClient:
    def __init__(self):
        self.calls = 0

    def ask_json(self, *args, **kwargs):
        self.calls += 1
        base = {
            "problem_id": "sum-chat",
            "title": "Sum from chat",
            "assistant_message": "Mình đã chuẩn bị statement.",
        }
        if self.calls == 1:
            return {
                **base,
                "statement": STATEMENT + "\n## Ví dụ\n\n| Input | Output |\n|---|---|\n| 1 2 | 3 |\n",
            }
        return {
            **base,
            "statement": STATEMENT
            + ("\n## Sample Input 1\n\n```text\n1 2\n```\n\n## Sample Output 1\n\n```text\n3\n```\n"),
        }


class ProductModelDependencyTests(unittest.TestCase):
    def test_model_has_no_transport_or_process_imports(self) -> None:
        root = Path(__file__).resolve().parents[1] / "src" / "testgen" / "model"
        forbidden = {"fastapi", "starlette", "subprocess", "urllib", "requests"}
        violations: list[str] = []
        for path in root.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = {alias.name.split(".", 1)[0] for alias in node.names}
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = {node.module.split(".", 1)[0]}
                else:
                    continue
                blocked = names & forbidden
                if blocked:
                    violations.append(f"{path.name}: {sorted(blocked)}")
        self.assertEqual(violations, [])


class ChatModelTests(unittest.TestCase):
    def test_statement_composer_repairs_unparseable_sample_before_chat_creation(self) -> None:
        client = SequencedStatementClient()
        draft = OllamaStatementComposer(client).compose("Tạo bài cộng hai số")
        self.assertEqual(client.calls, 2)
        self.assertIn("## Sample Input 1", draft.statement)

    def test_chat_first_turn_persists_messages_and_statement_artifact(self) -> None:
        workspace = Path(__file__).resolve().parents[1]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            root = Path(temp)
            app = create_app(
                project_root=workspace,
                jobs_root=root / "jobs",
                chat_db_path=root / "product.db",
                max_workers=1,
                statement_composer=FakeStatementComposer(),
            )
            try:
                start_route = next(
                    route
                    for route in app.state.chat_router.routes
                    if getattr(route, "path", None) == "/v1/chats/from-message"
                )
                created = start_route.endpoint(
                    StartChatRequest(
                        message="Tạo bài cộng hai số nguyên.",
                        generate_testcases=False,
                    )
                )
                self.assertEqual(created.problem_version.statement, STATEMENT)
                self.assertEqual(created.problem_version.problem_id, "sum-chat")
                self.assertEqual(
                    [message.role for message in created.messages],
                    ["user", "assistant"],
                )
                self.assertEqual(
                    created.messages[0].content,
                    "Tạo bài cộng hai số nguyên.",
                )

                restored = app.state.conversations.messages(created.id)
                self.assertEqual(
                    [message.content for message in restored],
                    [
                        "Tạo bài cộng hai số nguyên.",
                        "Mình đã dựng statement và bắt đầu sinh testcase.",
                    ],
                )
                schema = app.openapi()
                self.assertIn("/v1/chats/from-message", schema["paths"])
                self.assertIn("/v1/chats/{chat_id}/messages", schema["paths"])
            finally:
                app.state.jobs.shutdown()
                app.state.submission_manager.shutdown()

    def test_sqlite_repository_round_trip_and_recent_order(self) -> None:
        workspace = Path(__file__).resolve().parents[1]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            service = ChatService(SqliteChatRepository(Path(temp) / "product.db"))
            first = service.create(problem_id="sum-001", statement=STATEMENT)
            second = service.create(problem_id="sum-002", statement=STATEMENT, title="Second chat")

            restored = service.get(first.id)
            self.assertEqual(restored.problem_version.statement, STATEMENT)
            self.assertEqual(restored.status, ChatStatus.STATEMENT_READY)
            self.assertFalse(restored.submission_enabled)
            self.assertEqual(restored.submission_block_reason, "SUITE_NOT_READY")
            self.assertEqual([chat.id for chat in service.list_recent()], [second.id, first.id])

    def test_http_controller_returns_statement_immediately(self) -> None:
        workspace = Path(__file__).resolve().parents[1]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            root = Path(temp)
            app = create_app(
                project_root=workspace,
                jobs_root=root / "jobs",
                chat_db_path=root / "product.db",
                max_workers=1,
            )
            try:
                create_route = next(
                    route
                    for route in app.state.chat_router.routes
                    if getattr(route, "path", None) == "/v1/chats" and "POST" in getattr(route, "methods", set())
                )
                list_route = next(
                    route
                    for route in app.state.chat_router.routes
                    if getattr(route, "path", None) == "/v1/chats" and "GET" in getattr(route, "methods", set())
                )
                get_route = next(
                    route
                    for route in app.state.chat_router.routes
                    if getattr(route, "path", None) == "/v1/chats/{chat_id}"
                )
                created = create_route.endpoint(
                    CreateChatRequest(
                        problem_id="sum-001",
                        statement=STATEMENT,
                        generate_testcases=False,
                    )
                )
                payload = created.model_dump(mode="json")
                self.assertEqual(payload["title"], "Sum two integers")
                self.assertEqual(payload["problem_version"]["statement"], STATEMENT)
                self.assertEqual(payload["status"], "statement_ready")
                self.assertFalse(payload["submission_enabled"])

                recent = list_route.endpoint(20)
                self.assertEqual([item.id for item in recent], [payload["id"]])
                fetched = get_route.endpoint(payload["id"])
                self.assertEqual(
                    fetched.problem_version.statement_sha256,
                    payload["problem_version"]["statement_sha256"],
                )
                schema = app.openapi()
                self.assertIn("/v1/chats", schema["paths"])
                self.assertIn("/v1/chats/{chat_id}", schema["paths"])
                self.assertIn("/v1/generation-jobs/{job_id}/events", schema["paths"])
            finally:
                app.state.jobs.shutdown()

    def test_suite_publication_atomically_unlocks_submission(self) -> None:
        workspace = Path(__file__).resolve().parents[1]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            repository = SqliteChatRepository(Path(temp) / "product.db")
            chats = ChatService(repository)
            progress = GenerationProgressService(repository, chats)
            suites = SuitePublicationService(repository)
            chat = chats.create(problem_id="sum-001", statement=STATEMENT)
            job_id = "20261023-120000-0123456789"
            progress.queued(
                job_id,
                chat_id=chat.id,
                problem_version_id=chat.problem_version.id,
                total_units=1,
            )
            suites.publish(
                chat_id=chat.id,
                problem_version_id=chat.problem_version.id,
                generation_job_id=job_id,
                report={
                    "quality_status": "degraded",
                    "cases": [{"id": "case-1", "input": "1 2\n", "expected": "3\n"}],
                    "test_suite_lock": {
                        "sha256": "a" * 64,
                        "cases": [{"id": "case-1"}],
                    },
                },
                artifact_path=str(Path(temp) / "run"),
                minimum_cases=1,
            )
            current = chats.get(chat.id)
            self.assertEqual(current.status, ChatStatus.DEGRADED_READY)
            self.assertTrue(current.submission_enabled)
            self.assertIsNone(current.submission_block_reason)
            restored = suites.for_chat(chat.id)
            self.assertEqual(restored.case_count, 1)
            self.assertEqual(restored.quality_label, "degraded")

    def test_suite_publication_rejects_too_few_or_uncertified_cases(self) -> None:
        workspace = Path(__file__).resolve().parents[1]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            repository = SqliteChatRepository(Path(temp) / "product.db")
            chats = ChatService(repository)
            progress = GenerationProgressService(repository, chats)
            suites = SuitePublicationService(repository)
            chat = chats.create(problem_id="sum-001", statement=STATEMENT)
            job_id = "20261023-120000-0123456789"
            progress.queued(
                job_id,
                chat_id=chat.id,
                problem_version_id=chat.problem_version.id,
                total_units=1,
            )
            with self.assertRaisesRegex(SuiteNotReadyError, "requires at least 2"):
                suites.publish(
                    chat_id=chat.id,
                    problem_version_id=chat.problem_version.id,
                    generation_job_id=job_id,
                    report={
                        "quality_status": "qualified",
                        "cases": [{"id": "case-1"}],
                        "test_suite_lock": {"sha256": "b" * 64, "cases": [{"id": "case-1"}]},
                        "output_checker": {"status": "rejected"},
                    },
                    artifact_path=str(Path(temp) / "run"),
                    minimum_cases=2,
                )
            self.assertFalse(chats.get(chat.id).submission_enabled)

    def test_empty_input_problem_can_publish_its_single_distinct_case(self) -> None:
        workspace = Path(__file__).resolve().parents[1]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            repository = SqliteChatRepository(Path(temp) / "product.db")
            chats = ChatService(repository)
            progress = GenerationProgressService(repository, chats)
            suites = SuitePublicationService(repository)
            chat = chats.create(problem_id="hello-world", statement=STATEMENT)
            job_id = "20261024-120000-0123456789"
            progress.queued(
                job_id,
                chat_id=chat.id,
                problem_version_id=chat.problem_version.id,
                total_units=1,
            )
            suite = suites.publish(
                chat_id=chat.id,
                problem_version_id=chat.problem_version.id,
                generation_job_id=job_id,
                report={
                    "quality_status": "degraded",
                    "cases": [{"id": "official-1", "input": "\n", "expected": "Hello\n"}],
                    "test_model": {"input_grammar": "EMPTY"},
                    "test_suite_lock": {
                        "sha256": "c" * 64,
                        "cases": [{"id": "official-1"}],
                    },
                },
                artifact_path=str(Path(temp) / "run"),
                minimum_cases=18,
            )
            self.assertEqual(suite.case_count, 1)
            self.assertEqual(suite.status, SuiteStatus.DEGRADED_READY)
            self.assertTrue(chats.get(chat.id).submission_enabled)

    def test_create_chat_starts_background_generation_and_keeps_statement(self) -> None:
        workspace = Path(__file__).resolve().parents[1]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            root = Path(temp)
            (root / "main.py").write_text(
                """import json, pathlib, sys
args=sys.argv[1:]
def value(flag): return args[args.index(flag)+1]
out=pathlib.Path(value('--output')); out.mkdir(parents=True, exist_ok=True)
(out/'report.json').write_text(json.dumps({'cases':[{'input':'1 2\\n','expected':'3\\n'}]}), encoding='utf-8')
""",
                encoding="utf-8",
            )
            app = create_app(
                project_root=root,
                jobs_root=root / "jobs",
                chat_db_path=root / "product.db",
                max_workers=1,
            )
            try:
                create_route = next(
                    route
                    for route in app.state.chat_router.routes
                    if getattr(route, "path", None) == "/v1/chats" and "POST" in getattr(route, "methods", set())
                )
                created = create_route.endpoint(
                    CreateChatRequest(
                        problem_id="sum-001",
                        statement=STATEMENT,
                    )
                )
                self.assertEqual(created.problem_version.statement, STATEMENT)
                self.assertIsNotNone(created.generation_job_id)
                self.assertFalse(created.submission_enabled)

                deadline = time.time() + 10
                while time.time() < deadline:
                    job = app.state.generation_progress.get(created.generation_job_id)
                    if job.terminal:
                        break
                    time.sleep(0.02)
                self.assertTrue(job.terminal)
                self.assertEqual(job.status.value, "failed")
                events = app.state.generation_progress.events(job.id)
                self.assertEqual(
                    [event.percent for event in events],
                    sorted(event.percent for event in events),
                )
                resumed = app.state.generation_progress.events(
                    job.id,
                    after_sequence=events[1].sequence,
                )
                self.assertTrue(resumed)
                self.assertGreater(resumed[0].sequence, events[1].sequence)
                current = app.state.chats.get(created.id)
                self.assertEqual(current.status, ChatStatus.FAILED)
                self.assertFalse(current.submission_enabled)
            finally:
                app.state.jobs.shutdown()

    def test_valid_locked_suite_is_published_without_exposing_cases(self) -> None:
        workspace = Path(__file__).resolve().parents[1]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            root = Path(temp)
            (root / "main.py").write_text(
                """import json, pathlib, sys
args=sys.argv[1:]
def value(flag): return args[args.index(flag)+1]
out=pathlib.Path(value('--output')); out.mkdir(parents=True, exist_ok=True)
case={'id':'case-1','input':'1 2\\n','expected':'3\\n'}
report={'quality_status':'qualified','cases':[case],'test_suite_lock':{'sha256':'a'*64,'cases':[{'id':'case-1'}]}}
(out/'report.json').write_text(json.dumps(report), encoding='utf-8')
""",
                encoding="utf-8",
            )
            app = create_app(
                project_root=root,
                jobs_root=root / "jobs",
                chat_db_path=root / "product.db",
                max_workers=1,
            )
            try:
                create_route = next(
                    route
                    for route in app.state.chat_router.routes
                    if getattr(route, "path", None) == "/v1/chats" and "POST" in getattr(route, "methods", set())
                )
                suite_route = next(
                    route
                    for route in app.state.suite_router.routes
                    if getattr(route, "path", None) == "/v1/chats/{chat_id}/suite"
                )
                created = create_route.endpoint(
                    CreateChatRequest(
                        problem_id="sum-001",
                        statement=STATEMENT,
                        options=ProductGenerationOptions(min_total_cases=1),
                    )
                )
                deadline = time.time() + 10
                while time.time() < deadline:
                    current = app.state.chats.get(created.id)
                    if current.submission_enabled:
                        break
                    time.sleep(0.02)
                self.assertEqual(current.status, ChatStatus.READY)
                self.assertTrue(current.submission_enabled)
                suite = suite_route.endpoint(created.id).model_dump(mode="json")
                self.assertEqual(suite["case_count"], 1)
                self.assertEqual(suite["quality_label"], "qualified")
                self.assertNotIn("cases", suite)
                self.assertNotIn("artifact_path", suite)
            finally:
                app.state.jobs.shutdown()


if __name__ == "__main__":
    unittest.main()
