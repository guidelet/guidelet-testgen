from __future__ import annotations

import json
import os
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from pydantic import ValidationError

from testgen.api.app import create_app
from testgen.api.jobs import JobManager, cli_options
from testgen.api.models import CreateBatchRequest, CreateJobRequest, GenerationOptions
from testgen.controller.http import format_sse_event
from testgen.domain import Case, Result
from testgen.infrastructure.persistence import SqliteChatRepository
from testgen.infrastructure.submissions import SubmissionManager
from testgen.model.entities import ChatStatus
from testgen.model.policies import SuiteNotReadyError
from testgen.model.use_cases import (
    ChatService,
    GenerationProgressService,
    SubmissionService,
    SuiteNotReadyForSubmissionError,
    SuitePublicationService,
)
from testgen.suite import suite_lock

STATEMENT = """# Sum

## Problem
Given two integers, print their sum.

## Input
Two integers `a b`.

## Output
Print `a + b`.

## Sample Input
```text
1 2
```

## Sample Output
```text
3
```
"""


class ApiModelTests(unittest.TestCase):
    def test_single_request_contains_full_statement(self) -> None:
        request = CreateJobRequest(problem_id="sum-001", statement=STATEMENT)
        batch = request.as_batch()
        self.assertEqual(batch.problems[0].statement, STATEMENT)
        self.assertEqual(batch.problems[0].problem_id, "sum-001")

    def test_rejects_unknown_options_and_unsafe_id(self) -> None:
        with self.assertRaises(ValidationError):
            CreateJobRequest.model_validate(
                {
                    "problem_id": "../escape",
                    "statement": STATEMENT,
                    "options": {"shell_command": "whoami"},
                }
            )

    def test_oracle_requires_codenet_id(self) -> None:
        with self.assertRaises(ValidationError):
            CreateJobRequest(
                problem_id="custom",
                statement=STATEMENT,
                options=GenerationOptions(oracle=True),
            ).as_batch()

    def test_cli_options_are_whitelisted(self) -> None:
        args = cli_options(GenerationOptions(iterations=3, oracle=True))
        self.assertIn("ollama", args)
        self.assertIn("--oracle", args)
        self.assertIn("--auto-checker", args)
        self.assertNotIn("--statement", args)

    def test_cli_options_accept_deployment_managed_ollama_coordinates(self) -> None:
        managed = {
            "TESTGEN_OLLAMA_URL": "http://127.0.0.1:11434",
            "TESTGEN_OLLAMA_MODEL": "gemma4:31b-cloud",
            "TESTGEN_OLLAMA_TIMEOUT": "300",
            "TESTGEN_OLLAMA_MAX_TOKENS": "16384",
        }
        old_values = {name: os.environ.get(name) for name in managed}
        try:
            os.environ.update(managed)
            args = cli_options(GenerationOptions())
            self.assertEqual(args[args.index("--ollama-url") + 1], managed["TESTGEN_OLLAMA_URL"])
            self.assertEqual(args[args.index("--ollama-model") + 1], managed["TESTGEN_OLLAMA_MODEL"])
            self.assertEqual(args[args.index("--ollama-timeout") + 1], "300")
            self.assertEqual(args[args.index("--ollama-max-tokens") + 1], "16384")
        finally:
            for name, old_value in old_values.items():
                if old_value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = old_value

    def test_api_is_locked_to_ollama(self) -> None:
        self.assertEqual(GenerationOptions().model, "ollama")
        with self.assertRaises(ValidationError):
            GenerationOptions(model="task-router")

    def test_openapi_exposes_single_and_batch_submission(self) -> None:
        workspace = Path(__file__).resolve().parents[2]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            app = create_app(
                project_root=workspace,
                jobs_root=Path(temp) / "jobs",
                max_workers=1,
            )
            schema = app.openapi()
            self.assertIn("/v1/jobs", schema["paths"])
            self.assertIn("/v1/batches", schema["paths"])
            self.assertIn("/v1/jobs/{job_id}/testcases", schema["paths"])
            self.assertIn("/v1/chats/{chat_id}/suite", schema["paths"])
            self.assertIn("/v1/chats/{chat_id}/submissions", schema["paths"])
            self.assertIn("/v1/submissions/{submission_id}", schema["paths"])
            self.assertIn("TestGenApiKey", schema["components"]["securitySchemes"])
            create_security = schema["paths"]["/v1/jobs"]["post"]["security"]
            self.assertIn({"TestGenApiKey": []}, create_security)
            unauthorized = schema["paths"]["/v1/jobs"]["post"]["responses"]["401"]
            self.assertEqual(
                unauthorized["description"],
                "Missing or invalid X-API-Key header.",
            )
            self.assertEqual(
                unauthorized["content"]["application/json"]["example"],
                {"detail": "invalid or missing API key"},
            )
            self.assertEqual(app.docs_url, "/docs")
            self.assertEqual(app.redoc_url, "/redoc")
            self.assertEqual(app.openapi_url, "/openapi.json")
            request_schema = schema["components"]["schemas"]["CreateJobRequest"]
            self.assertEqual(set(request_schema["required"]), {"problem_id", "statement"})
            app.state.jobs.shutdown()
            # Stop the operations thread before the temp directory holding its SQLite file is removed.
            app.state.judge_operations.shutdown()


class JobManagerTests(unittest.TestCase):
    def test_pipeline_total_start_does_not_jump_progress_near_completion(self) -> None:
        self.assertEqual(JobManager._stage_percent("pipeline.total", False), 1)
        self.assertEqual(JobManager._stage_percent("pipeline.total", True), 94)
        self.assertEqual(JobManager._stage_percent("generation.testcases", False), 68)

    def test_job_snapshots_statement_and_collects_report(self) -> None:
        workspace = Path(__file__).resolve().parents[2]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            root = Path(temp)
            # A tiny stand-in for main.py verifies the adapter without invoking an LLM.
            (root / "main.py").write_text(
                """import json, pathlib, sys
args=sys.argv[1:]
def value(flag): return args[args.index(flag)+1]
out=pathlib.Path(value('--output')); out.mkdir(parents=True, exist_ok=True)
statement=pathlib.Path(value('--statement')).read_text(encoding='utf-8')
(out/'report.json').write_text(json.dumps({'problem_id':value('--problem'),'cases':[{'input':'1 2\\n','expected':'3\\n'}],'statement_bytes':len(statement)}),encoding='utf-8')
""",
                encoding="utf-8",
            )
            manager = JobManager(root, root / "jobs", max_workers=1)
            try:
                request = CreateBatchRequest.model_validate(
                    {
                        "problems": [{"problem_id": "sum-001", "statement": STATEMENT}],
                        "options": {"judge": "local"},
                    }
                )
                record = manager.submit(request)
                deadline = time.time() + 10
                while time.time() < deadline:
                    current = manager.get(record["job_id"])
                    if current["status"] in {"succeeded", "failed", "canceled"}:
                        break
                    time.sleep(0.02)
                self.assertEqual(current["status"], "succeeded")
                result = manager.result(record["job_id"])
                self.assertEqual(result["reports"]["sum-001"]["cases"][0]["expected"], "3\n")
                saved = root / "jobs" / record["job_id"] / "inputs" / "sum-001" / "statement.md"
                self.assertEqual(saved.read_text(encoding="utf-8"), STATEMENT)
                self.assertTrue(manager.artifact(record["job_id"]).is_file())
            finally:
                manager.shutdown()

    def test_suite_publication_failure_fails_product_job_instead_of_stalling(self) -> None:
        workspace = Path(__file__).resolve().parents[2]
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
            repository = SqliteChatRepository(root / "product.db")
            chats = ChatService(repository)
            progress = GenerationProgressService(repository, chats)
            chat = chats.create(problem_id="sum-001", statement=STATEMENT)

            def reject_publication(**_kwargs):
                raise SuiteNotReadyError("suite has 1 testcase(s); requires at least 18")

            manager = JobManager(
                root,
                root / "jobs",
                max_workers=1,
                progress=progress,
                suite_publisher=reject_publication,
            )
            try:
                record = manager.submit(
                    CreateJobRequest(problem_id="sum-001", statement=STATEMENT).as_batch(),
                    chat_id=chat.id,
                    problem_version_id=chat.problem_version.id,
                )
                deadline = time.time() + 10
                while time.time() < deadline:
                    job = progress.get(record["job_id"])
                    if job.terminal:
                        break
                    time.sleep(0.02)
                self.assertEqual(job.status.value, "failed")
                self.assertIn("requires at least 18", job.error)
                self.assertEqual(chats.get(chat.id).status, ChatStatus.FAILED)
                snapshot = manager.get(record["job_id"])
                self.assertEqual(snapshot["status"], "failed")
                self.assertIn("suite_publication_error", snapshot)
            finally:
                manager.shutdown()


class FakeSubmissionJudge:
    def __init__(self, _path: Path):
        pass

    def compile(self, solution):
        return Result(solution.id, "PASS")

    def execute(self, solution, case_id, input_text):
        return Result(solution.id, "PASS", case_id, actual="3\n")

    def execute_many(self, solution, cases):
        return [self.execute(solution, case_id, input_text) for case_id, input_text in cases]


class SubmissionManagerTests(unittest.TestCase):
    def test_backend_gate_rejects_submission_before_suite_ready(self) -> None:
        workspace = Path(__file__).resolve().parents[2]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            repository = SqliteChatRepository(Path(temp) / "product.db")
            chats = ChatService(repository)
            chat = chats.create(problem_id="sum-001", statement=STATEMENT)
            service = SubmissionService(repository, repository, repository)
            with self.assertRaisesRegex(SuiteNotReadyForSubmissionError, "SUITE_NOT_READY"):
                service.create(
                    chat_id=chat.id,
                    language="python3",
                    source="print(3)\n",
                    source_path=str(Path(temp) / "main.py"),
                )

    def test_ready_submission_runs_without_exposing_hidden_case_data(self) -> None:
        workspace = Path(__file__).resolve().parents[2]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            root = Path(temp)
            repository = SqliteChatRepository(root / "product.db")
            chats = ChatService(repository)
            progress = GenerationProgressService(repository, chats)
            suites = SuitePublicationService(repository)
            submissions = SubmissionService(repository, repository, repository)
            chat = chats.create(problem_id="sum-001", statement=STATEMENT)
            job_id = "20261023-120000-0123456789"
            progress.queued(
                job_id,
                chat_id=chat.id,
                problem_version_id=chat.problem_version.id,
                total_units=1,
            )
            run = root / "run"
            run.mkdir()
            report = {
                "quality_status": "qualified",
                "cases": [{"id": "hidden-1", "input": "1 2\n", "expected": "3\n"}],
                "test_suite_lock": suite_lock([Case("hidden-1", "1 2\n", "3\n", "test", 0)]),
            }
            (run / "report.json").write_text(json.dumps(report), encoding="utf-8")
            suites.publish(
                chat_id=chat.id,
                problem_version_id=chat.problem_version.id,
                generation_job_id=job_id,
                report=report,
                artifact_path=str(run),
                minimum_cases=1,
            )
            manager = SubmissionManager(
                root / "submissions",
                submissions,
                repository,
                judge_factory=FakeSubmissionJudge,
            )
            try:
                created = manager.submit(
                    chat_id=chat.id,
                    language="python3",
                    source="print(3)\n",
                )
                deadline = time.time() + 10
                while time.time() < deadline:
                    current = submissions.get(created.id)
                    if current.status.value == "completed":
                        break
                    time.sleep(0.02)
                self.assertEqual(current.verdict.value, "AC")
                self.assertEqual(current.passed_cases, 1)
                self.assertEqual(current.results[0].verdict.value, "AC")
                public = current.__dict__ if hasattr(current, "__dict__") else {}
                self.assertNotIn("input", public)
                self.assertNotIn("expected", public)
                exported = manager.export_suite(suites.for_chat(chat.id))
                self.assertEqual(exported["cases"], [{"ordinal": 1, "input": "1 2\n", "expected": "3\n"}])
                self.assertEqual(exported["checker_type"], "TOKEN")
                self.assertEqual(exported["suite_sha256"], report["test_suite_lock"]["sha256"])
                (run / "report.json").write_text(
                    json.dumps({**report, "cases": [{"id": "hidden-1", "input": "1 2\n", "expected": "4\n"}]}),
                    encoding="utf-8",
                )
                with self.assertRaises(RuntimeError):
                    manager.export_suite(suites.for_chat(chat.id))
            finally:
                manager.shutdown()

    def test_submission_exposes_each_verdict_before_next_case_finishes(self) -> None:
        workspace = Path(__file__).resolve().parents[2]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            root = Path(temp)
            repository = SqliteChatRepository(root / "product.db")
            chats = ChatService(repository)
            progress = GenerationProgressService(repository, chats)
            suites = SuitePublicationService(repository)
            submissions = SubmissionService(repository, repository, repository)
            chat = chats.create(problem_id="sum-live", statement=STATEMENT)
            job_id = "20261026-120000-0123456789"
            progress.queued(job_id, chat_id=chat.id, problem_version_id=chat.problem_version.id, total_units=1)
            run = root / "run"
            run.mkdir()
            cases = [Case(f"hidden-{number}", "1 2\n", "3\n", "test", 0) for number in (1, 2)]
            (run / "report.json").write_text(
                json.dumps(
                    {
                        "quality_status": "qualified",
                        "cases": [{"id": case.id, "input": case.input, "expected": case.expected} for case in cases],
                        "test_suite_lock": suite_lock(cases),
                    }
                ),
                encoding="utf-8",
            )
            suites.publish(
                chat_id=chat.id,
                problem_version_id=chat.problem_version.id,
                generation_job_id=job_id,
                report=json.loads((run / "report.json").read_text()),
                artifact_path=str(run),
                minimum_cases=1,
            )
            release_second = Event()

            class BlockingJudge(FakeSubmissionJudge):
                def execute_many(self, solution, batch):
                    if batch[0][0] == "case-2":
                        if not release_second.wait(5):
                            raise TimeoutError("second testcase was not released")
                    return super().execute_many(solution, batch)

            manager = SubmissionManager(root / "submissions", submissions, repository, judge_factory=BlockingJudge)
            try:
                created = manager.submit(chat_id=chat.id, language="python3", source="print(3)\n")
                deadline = time.time() + 5
                while time.time() < deadline:
                    current = submissions.get(created.id)
                    if len(current.results) == 1:
                        break
                    time.sleep(0.02)
                self.assertEqual(current.status.value, "running")
                self.assertEqual(current.passed_cases, 1)
                self.assertEqual([(item.ordinal, item.verdict.value) for item in current.results], [(1, "AC")])
                release_second.set()
                deadline = time.time() + 5
                while time.time() < deadline:
                    current = submissions.get(created.id)
                    if current.status.value == "completed":
                        break
                    time.sleep(0.02)
                self.assertEqual(current.status.value, "completed")
                self.assertEqual(len(current.results), 2)
            finally:
                release_second.set()
                manager.shutdown()

    def test_product_job_persists_monotonic_typed_progress(self) -> None:
        workspace = Path(__file__).resolve().parents[2]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            root = Path(temp)
            (root / "main.py").write_text(
                """import json, os, pathlib, sys
args=sys.argv[1:]
def value(flag): return args[args.index(flag)+1]
events=pathlib.Path(os.environ['TESTGEN_PROGRESS_EVENTS'])
events.parent.mkdir(parents=True, exist_ok=True)
with events.open('a', encoding='utf-8') as stream:
    stream.write(json.dumps({'sequence':1,'type':'stage_started','stage':'generation.test_model','message':'Build model'})+'\\n')
    stream.write(json.dumps({'sequence':2,'type':'stage_completed','stage':'generation.test_model','message':'Build model'})+'\\n')
out=pathlib.Path(value('--output')); out.mkdir(parents=True, exist_ok=True)
(out/'report.json').write_text(json.dumps({'problem_id':value('--problem'),'cases':[{'input':'1 2\\n','expected':'3\\n'}]}),encoding='utf-8')
""",
                encoding="utf-8",
            )
            repository = SqliteChatRepository(root / "product.db")
            chats = ChatService(repository)
            progress = GenerationProgressService(repository, chats)
            chat = chats.create(problem_id="sum-001", statement=STATEMENT)
            manager = JobManager(root, root / "jobs", max_workers=1, progress=progress)
            try:
                request = CreateJobRequest(
                    problem_id="sum-001",
                    statement=STATEMENT,
                ).as_batch()
                record = manager.submit(
                    request,
                    chat_id=chat.id,
                    problem_version_id=chat.problem_version.id,
                )
                deadline = time.time() + 10
                while time.time() < deadline:
                    job = progress.get(record["job_id"])
                    if job.terminal:
                        break
                    time.sleep(0.02)

                self.assertEqual(job.status.value, "succeeded")
                events = progress.events(job.id)
                self.assertEqual(
                    [event.sequence for event in events],
                    list(range(1, len(events) + 1)),
                )
                self.assertEqual(
                    [event.percent for event in events],
                    sorted(event.percent for event in events),
                )
                self.assertIn("stage_started", [event.type.value for event in events])
                self.assertIn("stage_completed", [event.type.value for event in events])
                self.assertEqual(events[-1].type.value, "job_succeeded")
                self.assertEqual(events[-1].percent, 100)
                self.assertIn("id: 1\n", format_sse_event(events[0]))
                updated_chat = chats.get(chat.id)
                self.assertEqual(updated_chat.generation_job_id, job.id)
                self.assertEqual(updated_chat.status, ChatStatus.CERTIFYING)
                self.assertFalse(updated_chat.submission_enabled)
            finally:
                manager.shutdown()

    def test_restart_marks_active_product_job_failed_not_succeeded(self) -> None:
        workspace = Path(__file__).resolve().parents[2]
        with TemporaryDirectory(dir=workspace / ".test-tmp") as temp:
            root = Path(temp)
            jobs = root / "jobs"
            repository = SqliteChatRepository(root / "product.db")
            chats = ChatService(repository)
            progress = GenerationProgressService(repository, chats)
            chat = chats.create(problem_id="sum-001", statement=STATEMENT)
            job_id = "20261023-120000-0123456789"
            progress.queued(
                job_id,
                chat_id=chat.id,
                problem_version_id=chat.problem_version.id,
                total_units=1,
            )
            job_dir = jobs / job_id
            job_dir.mkdir(parents=True)
            (job_dir / "status.json").write_text(
                json.dumps(
                    {
                        "job_id": job_id,
                        "status": "running",
                        "created_at": "2026-10-23T12:00:00+07:00",
                        "started_at": "2026-10-23T12:00:01+07:00",
                        "finished_at": None,
                        "total": 1,
                        "completed": 0,
                        "succeeded": 0,
                        "failed": 0,
                        "canceled": 0,
                        "current_problem": "sum-001",
                        "tasks": [
                            {
                                "problem_id": "sum-001",
                                "status": "running",
                                "exit_code": None,
                                "started_at": None,
                                "finished_at": None,
                                "report_available": False,
                                "error": None,
                            }
                        ],
                        "error": None,
                    }
                ),
                encoding="utf-8",
            )

            manager = JobManager(root, jobs, max_workers=1, progress=progress)
            try:
                self.assertEqual(progress.get(job_id).status.value, "failed")
                self.assertEqual(chats.get(chat.id).status, ChatStatus.FAILED)
                self.assertEqual(progress.events(job_id)[-1].type.value, "job_failed")
            finally:
                manager.shutdown()


if __name__ == "__main__":
    unittest.main()
