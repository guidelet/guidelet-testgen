"""FastAPI application exposing testcase generation as durable jobs."""

from __future__ import annotations

from contextlib import asynccontextmanager
import hmac
import json
import os
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, Security, status
from fastapi.responses import FileResponse, PlainTextResponse, RedirectResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel

from ..controller.http import (
    create_chat_router,
    create_generation_router,
    create_submission_router,
    create_suite_router,
)
from ..infrastructure.persistence import SqliteChatRepository
from ..infrastructure.llm.ollama import OllamaClient
from ..infrastructure.statements import OllamaStatementComposer
from ..infrastructure.submissions import SubmissionManager
from ..infrastructure.online_judge import DockerOnlineJudge
from ..controller.http.online_judge import create_online_judge_router
from ..model.entities import Chat
from ..model.use_cases import (
    ChatService,
    ConversationService,
    GenerationProgressService,
    SuitePublicationService,
    SubmissionService,
)
from .jobs import JobManager
from .models import (
    CreateBatchRequest,
    CreateJobRequest,
    GenerationOptions,
    JobStatus,
    ProblemSubmission,
)


ROOT = Path(__file__).resolve().parents[2]

TAGS_METADATA = [
    {
        "name": "system",
        "description": "Service health and dependency-independent diagnostics.",
    },
    {
        "name": "jobs",
        "description": (
            "Submit asynchronous testcase-generation work, follow progress, "
            "download certified testcases and retrieve full evidence artifacts."
        ),
    },
    {
        "name": "chats",
        "description": "Create Current Chat sessions and list recent problem chats.",
    },
    {
        "name": "generation",
        "description": "Durable typed progress for Current Chat testcase generation.",
    },
    {
        "name": "suites",
        "description": "Immutable published suite metadata without hidden testcase bodies.",
    },
    {
        "name": "submissions",
        "description": "Sandboxed code judging pinned to one immutable published suite.",
    },
]


class ErrorResponse(BaseModel):
    """Standard API error envelope."""

    detail: str


AUTH_RESPONSES = {
    401: {
        "model": ErrorResponse,
        "description": "Missing or invalid X-API-Key header.",
        "content": {
            "application/json": {
                "example": {"detail": "invalid or missing API key"},
            },
        },
    },
}


def create_app(
    *,
    project_root: Path = ROOT,
    jobs_root: Path | None = None,
    chat_db_path: Path | None = None,
    max_workers: int | None = None,
    statement_composer: object | None = None,
) -> FastAPI:
    project_root = Path(project_root).resolve()
    resolved_jobs_root = (
        Path(jobs_root).resolve()
        if jobs_root is not None
        else project_root / "output" / "api" / "jobs"
    )
    chat_repository = SqliteChatRepository(
        chat_db_path or resolved_jobs_root.parent / "product.db"
    )
    chat_service = ChatService(chat_repository)
    if statement_composer is None:
        config_path = project_root / "config" / "pipeline.json"
        try:
            pipeline_config = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pipeline_config = {}
        statement_composer = OllamaStatementComposer(OllamaClient(
            os.environ.get(
                "TESTGEN_OLLAMA_URL",
                str(pipeline_config.get("ollama_url", "http://127.0.0.1:11434")),
            ),
            os.environ.get(
                "TESTGEN_OLLAMA_MODEL",
                str(pipeline_config.get("ollama_model", "gemma4:31b-cloud")),
            ),
            timeout_seconds=int(os.environ.get(
                "TESTGEN_OLLAMA_TIMEOUT",
                pipeline_config.get("ollama_timeout_seconds", 120),
            )),
            max_output_tokens=int(os.environ.get(
                "TESTGEN_OLLAMA_MAX_TOKENS",
                pipeline_config.get("ollama_max_tokens", 32768),
            )),
            post_request_cooldown_seconds=float(
                pipeline_config.get("ollama_post_request_cooldown_seconds", 1)
            ),
            timeout_cooldown_seconds=float(
                pipeline_config.get("ollama_timeout_cooldown_seconds", 10)
            ),
        ))
    conversation_service = ConversationService(
        chat_service, chat_repository, statement_composer,
    )
    generation_progress = GenerationProgressService(chat_repository, chat_service)
    suite_publication = SuitePublicationService(chat_repository)
    submission_service = SubmissionService(
        chat_repository, chat_repository, chat_repository,
    )
    submission_manager = SubmissionManager(
        resolved_jobs_root.parent / "submissions",
        submission_service,
        chat_repository,
        max_workers=max_workers or int(os.environ.get("TESTGEN_API_WORKERS", "1")),
    )
    manager = JobManager(
        project_root,
        resolved_jobs_root,
        max_workers=max_workers or int(os.environ.get("TESTGEN_API_WORKERS", "1")),
        progress=generation_progress,
        suite_publisher=suite_publication.publish,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        manager.shutdown()
        submission_manager.shutdown()

    app = FastAPI(
        title="Testcase Generator API",
        version="1.0.0",
        description=(
            "Generate and certify programming-contest test suites asynchronously. "
            "All LLM tasks in this deployment use Ollama. Submit a complete problem "
            "statement, retain the returned job ID, then poll the status or logs. "
            "Protected endpoints require `X-API-Key`."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        openapi_tags=TAGS_METADATA,
        lifespan=lifespan,
    )
    app.state.jobs = manager
    app.state.chats = chat_service
    app.state.conversations = conversation_service
    app.state.generation_progress = generation_progress
    app.state.suite_publication = suite_publication
    app.state.submissions = submission_service
    app.state.submission_manager = submission_manager
    api_key_header = APIKeyHeader(
        name="X-API-Key",
        scheme_name="TestGenApiKey",
        description="API key configured through the TESTGEN_API_KEY environment variable.",
        auto_error=False,
    )

    def authenticate(x_api_key: str | None = Security(api_key_header)) -> None:
        expected = os.environ.get("TESTGEN_API_KEY")
        if expected and (x_api_key is None or not hmac.compare_digest(x_api_key, expected)):
            raise HTTPException(status_code=401, detail="invalid or missing API key")

    def links(request: Request, job_id: str) -> dict[str, str]:
        base = str(request.base_url).rstrip("/")
        resource = f"{base}/v1/jobs/{job_id}"
        return {
            "self": resource,
            "logs": resource + "/logs",
            "result": resource + "/result",
            "testcases": resource + "/testcases",
            "artifacts": resource + "/artifacts",
        }

    def status_payload(request: Request, record: dict) -> dict:
        return {**{key: value for key, value in record.items() if key != "error"}, "links": links(request, record["job_id"])}

    def get_record(job_id: str) -> dict:
        try:
            return manager.get(job_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="job not found") from None

    def start_chat_generation(chat: Chat, raw_options: object) -> str:
        payload = (
            raw_options.model_dump(mode="python")
            if hasattr(raw_options, "model_dump") else raw_options
        )
        options = GenerationOptions.model_validate(payload)
        request = CreateBatchRequest(
            problems=[ProblemSubmission(
                problem_id=chat.problem_version.problem_id,
                statement=chat.problem_version.statement,
            )],
            options=options,
        )
        record = manager.submit(
            request,
            chat_id=chat.id,
            problem_version_id=chat.problem_version.id,
        )
        return record["job_id"]

    chat_router = create_chat_router(
        chat_service, authenticate, start_chat_generation, conversation_service,
    )
    generation_router = create_generation_router(
        generation_progress,
        chat_service,
        authenticate,
        start_chat_generation,
        manager.cancel,
    )
    suite_router = create_suite_router(suite_publication, authenticate)
    submission_router = create_submission_router(
        submission_service, authenticate, submission_manager.submit,
    )
    app.state.chat_router = chat_router
    app.state.generation_router = generation_router
    app.state.suite_router = suite_router
    app.state.submission_router = submission_router
    app.include_router(chat_router)
    app.include_router(generation_router)
    app.include_router(suite_router)
    app.include_router(submission_router)
    app.include_router(create_online_judge_router(
        DockerOnlineJudge(resolved_jobs_root.parent / "online-judge"), authenticate,
    ))

    @app.get("/", include_in_schema=False)
    def swagger() -> RedirectResponse:
        return RedirectResponse(url="/docs")

    @app.get("/healthz", tags=["system"])
    def health() -> dict[str, str]:
        """Return API process health without starting an LLM or judge operation."""
        return {"status": "ok"}

    @app.post(
        "/v1/jobs", response_model=JobStatus, status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(authenticate)], tags=["jobs"], responses=AUTH_RESPONSES,
    )
    def create_job(body: CreateJobRequest, request: Request, response: Response) -> dict:
        """Queue one complete programming problem and return its durable job ID."""
        record = manager.submit(body.as_batch())
        response.headers["Location"] = links(request, record["job_id"])["self"]
        return status_payload(request, record)

    @app.post(
        "/v1/batches", response_model=JobStatus, status_code=status.HTTP_202_ACCEPTED,
        dependencies=[Depends(authenticate)], tags=["jobs"], responses=AUTH_RESPONSES,
    )
    def create_batch(body: CreateBatchRequest, request: Request, response: Response) -> dict:
        """Queue a sequential batch of programming problems under one job ID."""
        record = manager.submit(body)
        response.headers["Location"] = links(request, record["job_id"])["self"]
        return status_payload(request, record)

    @app.get("/v1/jobs", dependencies=[Depends(authenticate)], tags=["jobs"], responses=AUTH_RESPONSES)
    def list_jobs(request: Request, limit: int = Query(default=50, ge=1, le=200)) -> list[dict]:
        """List the most recently created jobs."""
        return [status_payload(request, record) for record in manager.list(limit)]

    @app.get(
        "/v1/jobs/{job_id}", response_model=JobStatus,
        dependencies=[Depends(authenticate)], tags=["jobs"], responses=AUTH_RESPONSES,
    )
    def get_job(job_id: str, request: Request) -> dict:
        """Read aggregate and per-problem job status."""
        return status_payload(request, get_record(job_id))

    @app.delete(
        "/v1/jobs/{job_id}", response_model=JobStatus,
        dependencies=[Depends(authenticate)], tags=["jobs"], responses=AUTH_RESPONSES,
    )
    def cancel_job(job_id: str, request: Request) -> dict:
        """Cancel queued work and terminate the currently running pipeline process."""
        get_record(job_id)
        return status_payload(request, manager.cancel(job_id))

    @app.get(
        "/v1/jobs/{job_id}/logs", response_class=PlainTextResponse,
        dependencies=[Depends(authenticate)], tags=["jobs"], responses=AUTH_RESPONSES,
    )
    def get_logs(job_id: str, tail: int = Query(default=200, ge=1, le=10_000)) -> str:
        """Return the latest pipeline log lines for every problem in the job."""
        get_record(job_id)
        return manager.logs(job_id, tail)

    @app.get(
        "/v1/jobs/{job_id}/result", dependencies=[Depends(authenticate)],
        tags=["jobs"], responses=AUTH_RESPONSES,
    )
    def get_result(job_id: str) -> dict:
        """Return complete pipeline reports after a job reaches a final state."""
        record = get_record(job_id)
        if record["status"] not in {"succeeded", "failed", "canceled"}:
            raise HTTPException(status_code=409, detail="job is not finished")
        return manager.result(job_id)

    @app.get(
        "/v1/jobs/{job_id}/testcases", dependencies=[Depends(authenticate)],
        tags=["jobs"], responses=AUTH_RESPONSES,
    )
    def get_testcases(job_id: str) -> dict:
        """Return only the certified testcase records from finished reports."""
        record = get_record(job_id)
        if record["status"] not in {"succeeded", "failed", "canceled"}:
            raise HTTPException(status_code=409, detail="job is not finished")
        result = manager.result(job_id)
        return {
            "job_id": job_id,
            "problems": {
                problem_id: report.get("cases", [])
                for problem_id, report in result["reports"].items()
            },
        }

    @app.get(
        "/v1/jobs/{job_id}/artifacts", dependencies=[Depends(authenticate)],
        tags=["jobs"], responses=AUTH_RESPONSES,
    )
    def get_artifacts(job_id: str) -> FileResponse:
        """Download a ZIP containing inputs, logs, reports and generation evidence."""
        get_record(job_id)
        try:
            path = manager.artifact(job_id)
        except RuntimeError as error:
            raise HTTPException(status_code=409, detail=str(error)) from None
        return FileResponse(path, media_type="application/zip", filename=path.name)

    return app


app = create_app()
