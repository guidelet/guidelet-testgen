"""Persistent asynchronous job manager backed by the existing CLI."""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from testgen.api.models import CreateBatchRequest, GenerationOptions
from testgen.infrastructure.file_run_store import FileRunStore
from testgen.model.entities import GenerationJobStatus
from testgen.model.repositories import ProgressEventPort

LOG = logging.getLogger(__name__)

FINAL_STATES = {"succeeded", "failed", "canceled"}
SAFE_JOB_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{10}")


def now() -> str:
    return datetime.now().astimezone().isoformat()


def cli_options(options: GenerationOptions) -> list[str]:
    args = [
        "--auto-checker",
        "--model",
        options.model,
        "--judge",
        options.judge,
        "--oracle-limit",
        str(options.oracle_limit),
        "--iterations",
        str(options.iterations),
        "--ac",
        str(options.ac_candidates),
        "--wa",
        str(options.wa_candidates),
        "--cases-per-round",
        str(options.cases_per_round),
        "--min-total-cases",
        str(options.min_total_cases),
        "--top-up-rounds",
        str(options.top_up_rounds),
    ]
    if options.oracle:
        args.append("--oracle")
    # Container deployments keep provider coordinates outside the public API
    # payload.  This also prevents callers from redirecting the service to an
    # arbitrary URL while allowing Docker Compose to use its internal Ollama
    # hostname instead of the CLI's localhost defaults.
    managed_options = {
        "TESTGEN_OLLAMA_URL": "--ollama-url",
        "TESTGEN_OLLAMA_MODEL": "--ollama-model",
        "TESTGEN_OLLAMA_TIMEOUT": "--ollama-timeout",
        "TESTGEN_OLLAMA_MAX_TOKENS": "--ollama-max-tokens",
    }
    for environment_name, flag in managed_options.items():
        value = os.environ.get(environment_name)
        if value:
            args.extend([flag, value])
    return args


class JobManager:
    def __init__(
        self,
        project_root: Path,
        jobs_root: Path | None = None,
        max_workers: int = 1,
        progress: ProgressEventPort | None = None,
        suite_publisher: Callable[..., object] | None = None,
    ):
        self.project_root = Path(project_root).resolve()
        self.jobs_root = (jobs_root or self.project_root / "output" / "api" / "jobs").resolve()
        self.artifacts_root = self.jobs_root.parent / "artifacts"
        self.jobs_root.mkdir(parents=True, exist_ok=True)
        self.artifacts_root.mkdir(parents=True, exist_ok=True)
        self.store = FileRunStore()
        self.executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="testgen-api")
        self.lock = threading.RLock()
        self.processes: dict[str, subprocess.Popen] = {}
        self.cancel_requested: set[str] = set()
        self.progress = progress
        self.suite_publisher = suite_publisher
        self._mark_interrupted_jobs()
        self._recover_unpublished_product_suites()

    def _mark_interrupted_jobs(self) -> None:
        for status_path in self.jobs_root.glob("*/status.json"):
            try:
                record = self.store.read_json(status_path)
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            if record.get("status") in {"queued", "running"}:
                record["status"] = "failed"
                record["finished_at"] = now()
                record["error"] = "API server restarted while this job was active"
                for task in record.get("tasks", []):
                    if task.get("status") in {"queued", "running"}:
                        task["status"] = "failed"
                        task["finished_at"] = record["finished_at"]
                        task["error"] = record["error"]
                self.store.write_json(status_path, record)
                if self.progress is not None:
                    try:
                        self.progress.finished(
                            record["job_id"],
                            GenerationJobStatus.FAILED,
                            message="Generation interrupted by API restart",
                            error=record["error"],
                        )
                    except LookupError:
                        # Jobs created before product persistence have no DB snapshot.
                        pass

    def submit(
        self,
        request: CreateBatchRequest,
        *,
        chat_id: str | None = None,
        problem_version_id: str | None = None,
    ) -> dict:
        job_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:10]
        job_dir = self.jobs_root / job_id
        inputs = job_dir / "inputs"
        inputs.mkdir(parents=True)
        tasks = []
        for problem in request.problems:
            problem_dir = inputs / problem.problem_id
            problem_dir.mkdir()
            self.store.write_text(problem_dir / "statement.md", problem.statement)
            tasks.append(
                {
                    "problem_id": problem.problem_id,
                    "status": "queued",
                    "exit_code": None,
                    "started_at": None,
                    "finished_at": None,
                    "report_available": False,
                    "error": None,
                }
            )
        self.store.write_json(job_dir / "request.json", request.model_dump(mode="json"))
        if chat_id and problem_version_id:
            self.store.write_json(
                job_dir / "product-context.json",
                {
                    "chat_id": chat_id,
                    "problem_version_id": problem_version_id,
                },
            )
        record = {
            "job_id": job_id,
            "status": "queued",
            "created_at": now(),
            "started_at": None,
            "finished_at": None,
            "total": len(tasks),
            "completed": 0,
            "succeeded": 0,
            "failed": 0,
            "canceled": 0,
            "current_problem": None,
            "tasks": tasks,
            "error": None,
        }
        self.store.write_json(job_dir / "status.json", record)
        if self.progress is not None:
            self.progress.queued(
                job_id,
                chat_id=chat_id,
                problem_version_id=problem_version_id,
                total_units=len(tasks),
            )
        self.executor.submit(self._run_job, job_id)
        return record

    def _read(self, job_id: str) -> dict:
        if not SAFE_JOB_ID.fullmatch(job_id):
            raise KeyError(job_id)
        path = self.jobs_root / job_id / "status.json"
        if not path.is_file():
            raise KeyError(job_id)
        return self.store.read_json(path)

    def get(self, job_id: str) -> dict:
        with self.lock:
            return self._read(job_id)

    def list(self, limit: int = 50) -> list[dict]:
        paths = sorted(self.jobs_root.glob("*/status.json"), reverse=True)[:limit]
        return [self.store.read_json(path) for path in paths]

    def _write(self, job_id: str, record: dict) -> None:
        self.store.write_json(self.jobs_root / job_id / "status.json", record)

    def _run_job(self, job_id: str) -> None:
        with self.lock:
            record = self._read(job_id)
            if job_id in self.cancel_requested:
                self._finish_canceled(job_id, record)
                return
            record["status"] = "running"
            record["started_at"] = now()
            self._write(job_id, record)
            if self.progress is not None:
                self.progress.started(job_id)
        request = CreateBatchRequest.model_validate(self.store.read_json(self.jobs_root / job_id / "request.json"))
        job_log = self.jobs_root / job_id / "job.log"
        for index, problem in enumerate(request.problems):
            with self.lock:
                record = self._read(job_id)
                if job_id in self.cancel_requested:
                    for remaining in record["tasks"][index:]:
                        if remaining["status"] == "queued":
                            remaining["status"] = "canceled"
                            remaining["finished_at"] = now()
                    self._finish_canceled(job_id, record)
                    return
                task = record["tasks"][index]
                task["status"] = "running"
                task["started_at"] = now()
                record["current_problem"] = problem.problem_id
                self._write(job_id, record)

            task_dir = self.jobs_root / job_id / "tasks" / problem.problem_id
            output_dir = task_dir / "run"
            task_dir.mkdir(parents=True, exist_ok=True)
            statement_path = self.jobs_root / job_id / "inputs" / problem.problem_id / "statement.md"
            command = [
                sys.executable,
                str(self.project_root / "main.py"),
                "--problem",
                problem.problem_id,
                "--statement",
                str(statement_path),
                "--output",
                str(output_dir),
                *cli_options(request.options),
            ]
            task_log = task_dir / "pipeline.log"
            structured_progress = task_dir / "progress.jsonl"
            exit_code = -1
            error = None
            try:
                with task_log.open("w", encoding="utf-8") as stream:
                    child_environment = os.environ.copy()
                    child_environment["TESTGEN_PROGRESS_EVENTS"] = str(structured_progress)
                    process = subprocess.Popen(
                        command,
                        cwd=self.project_root,
                        stdout=stream,
                        stderr=subprocess.STDOUT,
                        text=True,
                        env=child_environment,
                    )
                    with self.lock:
                        self.processes[job_id] = process
                    event_cursor = 0
                    while process.poll() is None:
                        event_cursor = self._forward_structured_progress(
                            job_id,
                            structured_progress,
                            event_cursor,
                            problem_index=index,
                            problem_total=len(request.problems),
                        )
                        time.sleep(0.1)
                    exit_code = process.wait()
                    self._forward_structured_progress(
                        job_id,
                        structured_progress,
                        event_cursor,
                        problem_index=index,
                        problem_total=len(request.problems),
                    )
            except Exception as exc:  # keep worker alive and persist the failure
                LOG.exception("job id=%s problem failed", job_id)
                error = f"{type(exc).__name__}: {exc}"
            finally:
                with self.lock:
                    self.processes.pop(job_id, None)

            report_path = output_dir / "report.json"
            canceled = job_id in self.cancel_requested
            task_status = (
                "canceled" if canceled else ("succeeded" if exit_code == 0 and report_path.is_file() else "failed")
            )
            if task_status == "succeeded" and request.options.min_total_cases >= 18:
                report = self.store.read_json(report_path)
                if len(report.get("cases", [])) < request.options.min_total_cases:
                    task_status = "failed"
                    error = (
                        f"suite below fixed batch floor: {len(report.get('cases', []))} "
                        f"< {request.options.min_total_cases}"
                    )
            if task_status == "failed" and error is None:
                error = self._last_nonempty_line(task_log) or f"pipeline exited with code {exit_code}"
            with self.lock:
                record = self._read(job_id)
                task = record["tasks"][index]
                task.update(
                    {
                        "status": task_status,
                        "exit_code": exit_code,
                        "finished_at": now(),
                        "report_available": report_path.is_file(),
                        "error": error,
                    }
                )
                record["completed"] += 1
                record[task_status] += 1
                self._write(job_id, record)
                if self.progress is not None:
                    self.progress.task_completed(
                        job_id,
                        completed_units=record["completed"],
                        message=f"Problem {problem.problem_id} {task_status}",
                    )
            with job_log.open("a", encoding="utf-8") as stream:
                stream.write(f"{now()} {problem.problem_id} {task_status} exit_code={exit_code}\n")
            if canceled or (task_status == "failed" and request.options.batch_fail_fast):
                break

        with self.lock:
            record = self._read(job_id)
            if job_id in self.cancel_requested:
                self._finish_canceled(job_id, record)
                return
            for task in record["tasks"]:
                if task["status"] == "queued":
                    task["status"] = "canceled"
                    task["finished_at"] = now()
                    record["canceled"] += 1
                    record["completed"] += 1
            record["status"] = "failed" if record["failed"] else "succeeded"
            record["current_problem"] = None
            record["finished_at"] = now()
            self._write(job_id, record)
            if record["status"] == "succeeded" and self.suite_publisher is not None:
                try:
                    self._publish_product_suites(job_id, request, record)
                except Exception as exc:
                    LOG.exception("job id=%s suite publication failed", job_id)
                    publication_error = f"{type(exc).__name__}: {exc}"
                    record["status"] = "failed"
                    record["error"] = publication_error
                    record["suite_publication_error"] = publication_error
                    self._write(job_id, record)
            if self.progress is not None:
                terminal = GenerationJobStatus.FAILED if record["status"] == "failed" else GenerationJobStatus.SUCCEEDED
                first_error = record.get("error") or next(
                    (task.get("error") for task in record["tasks"] if task.get("error")),
                    None,
                )
                self.progress.finished(
                    job_id,
                    terminal,
                    message=(
                        "Testcase generation completed"
                        if terminal == GenerationJobStatus.SUCCEEDED
                        else "Testcase generation failed"
                    ),
                    error=first_error,
                )

    def _finish_canceled(self, job_id: str, record: dict) -> None:
        record["status"] = "canceled"
        record["current_problem"] = None
        record["finished_at"] = now()
        record["canceled"] = sum(task["status"] == "canceled" for task in record["tasks"])
        record["completed"] = sum(task["status"] in FINAL_STATES for task in record["tasks"])
        self._write(job_id, record)
        if self.progress is not None:
            self.progress.finished(
                job_id,
                GenerationJobStatus.CANCELED,
                message="Testcase generation canceled",
            )

    def _publish_product_suites(
        self,
        job_id: str,
        request: CreateBatchRequest,
        record: dict,
    ) -> None:
        publisher = self.suite_publisher
        if publisher is None:
            return
        context_path = self.jobs_root / job_id / "product-context.json"
        if not context_path.is_file() or len(request.problems) != 1:
            return
        context = self.store.read_json(context_path)
        problem = request.problems[0]
        report_path = self.jobs_root / job_id / "tasks" / problem.problem_id / "run" / "report.json"
        if not report_path.is_file():
            return
        publisher(
            chat_id=context["chat_id"],
            problem_version_id=context["problem_version_id"],
            generation_job_id=job_id,
            report=self.store.read_json(report_path),
            artifact_path=str(report_path.parent),
            minimum_cases=request.options.min_total_cases,
        )

    def _recover_unpublished_product_suites(self) -> None:
        """Retry publication after policy fixes or a restart at the publish boundary."""
        if self.suite_publisher is None:
            return
        for status_path in self.jobs_root.glob("*/status.json"):
            try:
                record = self.store.read_json(status_path)
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            if record.get("status") != "succeeded" or not record.get("suite_publication_error"):
                continue
            request_path = status_path.parent / "request.json"
            if not request_path.is_file():
                continue
            try:
                request = CreateBatchRequest.model_validate(self.store.read_json(request_path))
                self._publish_product_suites(record["job_id"], request, record)
            except Exception as exc:
                LOG.exception("job id=%s suite publication retry failed", record["job_id"])
                record["suite_publication_error"] = f"{type(exc).__name__}: {exc}"
                self._write(record["job_id"], record)
                continue
            record.pop("suite_publication_error", None)
            record["error"] = None
            self._write(record["job_id"], record)

    @staticmethod
    def _stage_percent(component: str, completed: bool) -> int:
        if component.startswith("pipeline.total"):
            # The total timer starts before every child stage. Treating its
            # start as the final 94% milestone made progress jump to 89% for a
            # one-problem job and monotonic persistence could never lower it.
            return 94 if completed else 1
        ordered = (
            ("startup.", 5),
            ("generation.output_checker", 12),
            ("generation.test_model", 20),
            ("generation.solutions", 30),
            ("judge.compile_pool", 40),
            ("certification.mutants", 52),
            ("generation.testcases", 68),
            ("generation.testcase_repair", 76),
            ("certification.survivor_audit", 82),
            ("oracle.", 90),
        )
        base = next((value for prefix, value in ordered if component.startswith(prefix)), 45)
        return min(95, base + (2 if completed else 0))

    def _forward_structured_progress(
        self,
        job_id: str,
        path: Path,
        cursor: int,
        *,
        problem_index: int,
        problem_total: int,
    ) -> int:
        if self.progress is None or not path.is_file():
            return cursor
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for raw in lines[cursor:]:
            try:
                event = json.loads(raw)
            except json.JSONDecodeError:
                continue
            event_type = event.get("type")
            component = event.get("stage")
            message = event.get("message")
            if event_type not in {"stage_started", "stage_completed", "stage_failed"}:
                continue
            if not isinstance(component, str) or not isinstance(message, str):
                continue
            local_percent = self._stage_percent(component, event_type == "stage_completed")
            task_span = 95 / max(1, problem_total)
            aggregate_percent = round(task_span * problem_index + task_span * local_percent / 100)
            self.progress.stage(
                job_id,
                stage=component,
                percent=aggregate_percent,
                message=message,
                completed=event_type == "stage_completed",
                failed=event_type == "stage_failed",
            )
        return len(lines)

    @staticmethod
    def _last_nonempty_line(path: Path) -> str | None:
        if not path.is_file():
            return None
        lines = [
            line.strip() for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()
        ]
        return lines[-1][:1000] if lines else None

    def cancel(self, job_id: str) -> dict:
        with self.lock:
            record = self._read(job_id)
            if record["status"] in FINAL_STATES:
                return record
            self.cancel_requested.add(job_id)
            process = self.processes.get(job_id)
            if process is not None and process.poll() is None:
                process.terminate()
            if record["status"] == "queued":
                for task in record["tasks"]:
                    task["status"] = "canceled"
                    task["finished_at"] = now()
                self._finish_canceled(job_id, record)
            return self._read(job_id)

    def logs(self, job_id: str, tail: int = 200) -> str:
        record = self.get(job_id)
        chunks = []
        for task in record["tasks"]:
            path = self.jobs_root / job_id / "tasks" / task["problem_id"] / "pipeline.log"
            if path.is_file():
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                chunks.append(f"===== {task['problem_id']} =====\n" + "\n".join(lines[-tail:]))
        return "\n".join(chunks)

    def result(self, job_id: str) -> dict:
        record = self.get(job_id)
        reports = {}
        for task in record["tasks"]:
            path = self.jobs_root / job_id / "tasks" / task["problem_id"] / "run" / "report.json"
            if path.is_file():
                reports[task["problem_id"]] = self.store.read_json(path)
        return {
            "job": record,
            "reports": reports,
            "provenance": {key: value.get("provenance") for key, value in reports.items()},
            "resource_limits": {key: value.get("resource_limits") for key, value in reports.items()},
        }

    def artifact(self, job_id: str) -> Path:
        record = self.get(job_id)
        if record["status"] not in FINAL_STATES:
            raise RuntimeError("job is not finished")
        output = self.artifacts_root / f"{job_id}.zip"
        if output.is_file():
            return output
        job_dir = self.jobs_root / job_id
        temporary = output.with_suffix(".zip.tmp")
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(job_dir.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(job_dir))
        os.replace(temporary, output)
        return output

    def shutdown(self, *, wait: bool = True) -> None:
        self.executor.shutdown(wait=wait, cancel_futures=True)
