"""Create and retrieve Current Chat aggregates without transport dependencies."""

from __future__ import annotations

from dataclasses import replace
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import re
import uuid

from ..entities import Chat, ChatStatus, ProblemVersion
from ..entities import GenerationJobStatus
from ..policies import normalize_statement, statement_title
from ..repositories import ChatRepository


SAFE_PROBLEM_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
request_owner: ContextVar[str] = ContextVar("request_owner", default="legacy")


class ChatNotFoundError(LookupError):
    pass


class ChatService:
    def __init__(self, repository: ChatRepository):
        self.repository = repository

    def create(self, *, problem_id: str, statement: str, title: str | None = None,
               owner_id: str | None = None) -> Chat:
        if not SAFE_PROBLEM_ID.fullmatch(problem_id):
            raise ValueError("problem_id contains unsupported characters")
        normalized = normalize_statement(statement)
        now = datetime.now(timezone.utc)
        problem_version = ProblemVersion(
            id=f"prv_{uuid.uuid4().hex}",
            problem_id=problem_id,
            statement=normalized,
            statement_sha256=hashlib.sha256(normalized.encode("utf-8")).hexdigest(),
            created_at=now,
        )
        resolved_title = (title or statement_title(normalized, problem_id)).strip()
        if not resolved_title or len(resolved_title) > 160:
            raise ValueError("title must contain 1..160 characters")
        chat = Chat(
            id=f"cht_{uuid.uuid4().hex}",
            title=resolved_title,
            status=ChatStatus.STATEMENT_READY,
            problem_version=problem_version,
            generation_job_id=None,
            active_suite_id=None,
            created_at=now,
            updated_at=now,
            owner_id=owner_id or request_owner.get(),
        )
        self.repository.add(chat)
        return chat

    def get(self, chat_id: str) -> Chat:
        chat = self.repository.get(chat_id)
        owner = request_owner.get()
        if chat is None or (owner != "legacy" and chat.owner_id != owner):
            raise ChatNotFoundError(chat_id)
        return chat

    def list_recent(self, limit: int = 20, *, owner_id: str | None = None,
                    archived: bool = False, deleted: bool = False) -> list[Chat]:
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        return self.repository.list_recent(limit, owner_id=owner_id or request_owner.get(),
                                           archived=archived, deleted=deleted)

    def rename(self, chat_id: str, title: str) -> Chat:
        title = title.strip()
        if not 1 <= len(title) <= 160:
            raise ValueError("title must contain 1..160 characters")
        chat = self.get(chat_id)
        updated = replace(chat, title=title, updated_at=datetime.now(timezone.utc))
        self.repository.replace(updated)
        return updated

    def archive(self, chat_id: str, archived: bool = True) -> Chat:
        chat = self.get(chat_id)
        now = datetime.now(timezone.utc)
        updated = replace(chat, archived_at=now if archived else None, updated_at=now)
        self.repository.replace(updated)
        return updated

    def delete(self, chat_id: str) -> Chat:
        chat = self.get(chat_id)
        now = datetime.now(timezone.utc)
        updated = replace(chat, deleted_at=now, updated_at=now)
        self.repository.replace(updated)
        return updated

    def restore(self, chat_id: str) -> Chat:
        chat = self.get(chat_id)
        updated = replace(chat, deleted_at=None, updated_at=datetime.now(timezone.utc))
        self.repository.replace(updated)
        return updated

    def revise_statement(self, chat_id: str, statement: str) -> Chat:
        chat = self.get(chat_id)
        if chat.deleted_at:
            raise ValueError("deleted chat cannot be revised")
        normalized = normalize_statement(statement)
        now = datetime.now(timezone.utc)
        version = ProblemVersion(
            id=f"prv_{uuid.uuid4().hex}",
            problem_id=chat.problem_version.problem_id,
            statement=normalized,
            statement_sha256=hashlib.sha256(normalized.encode("utf-8")).hexdigest(),
            created_at=now,
        )
        self.repository.add_problem_version(version, chat_id)
        updated = replace(chat, problem_version=version,
                          status=ChatStatus.STATEMENT_READY,
                          generation_job_id=None, active_suite_id=None,
                          updated_at=now)
        self.repository.replace(updated)
        return updated

    def statement_versions(self, chat_id: str) -> list[ProblemVersion]:
        chat = self.get(chat_id)
        return self.repository.list_problem_versions(chat.id)

    def attach_generation_job(self, chat_id: str, job_id: str) -> Chat:
        chat = self.get(chat_id)
        updated = replace(
            chat,
            status=ChatStatus.GENERATION_QUEUED,
            generation_job_id=job_id,
            updated_at=datetime.now(timezone.utc),
        )
        self.repository.replace(updated)
        return updated

    def mark_generating(self, chat_id: str) -> Chat:
        chat = self.get(chat_id)
        if chat.status in {ChatStatus.FAILED, ChatStatus.CANCELED}:
            return chat
        updated = replace(
            chat,
            status=ChatStatus.GENERATING,
            updated_at=datetime.now(timezone.utc),
        )
        self.repository.replace(updated)
        return updated

    def reflect_generation_terminal(
        self, chat_id: str, status: GenerationJobStatus,
    ) -> Chat:
        """Reflect job completion without prematurely publishing a test suite."""
        chat = self.get(chat_id)
        mapped = {
            GenerationJobStatus.SUCCEEDED: ChatStatus.CERTIFYING,
            GenerationJobStatus.FAILED: ChatStatus.FAILED,
            GenerationJobStatus.CANCELED: ChatStatus.CANCELED,
        }.get(status)
        if mapped is None:
            raise ValueError("generation status is not terminal")
        updated = replace(chat, status=mapped, updated_at=datetime.now(timezone.utc))
        self.repository.replace(updated)
        return updated
