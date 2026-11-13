"""Start a product chat from natural language rather than a statement form."""

from __future__ import annotations

import logging
import os
import uuid
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from testgen.model.entities import Chat, ChatMessage, ChatRole
from testgen.model.repositories import ConversationRepository, StatementComposer
from testgen.model.use_cases.chats import ChatService

LOG = logging.getLogger(__name__)

CODE_ATTACHMENT_MARKER = "[📎 AI đã đọc code đang viết"
CODE_ATTACHMENT_MAX_CHARS = 20_000
CODE_REVIEW_COOLDOWN_SECONDS = 300


@dataclass(frozen=True)
class CodeAttachment:
    """Editor code sent with a chat message. `code` is None while the review cooldown runs."""

    language: str
    code: str | None
    wait_seconds: int


class ConversationService:
    def __init__(
        self,
        chats: ChatService,
        repository: ConversationRepository,
        composer: StatementComposer,
        responder=None,
    ):
        self.chats = chats
        self.repository = repository
        self.composer = composer
        self.responder = responder
        self.executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="chat-run")

    def start(self, user_message: str) -> tuple[Chat, list[ChatMessage]]:
        message = user_message.strip()
        if not 1 <= len(message) <= 2_000_000:
            raise ValueError("message must contain 1..2000000 characters")
        draft = self.composer.compose(message)
        chat = self.chats.create(
            problem_id=draft.problem_id,
            statement=draft.statement,
            title=draft.title,
        )
        now = datetime.now(UTC)
        messages = [
            ChatMessage(
                id=f"msg_{uuid.uuid4().hex}",
                chat_id=chat.id,
                role=ChatRole.USER,
                content=message,
                created_at=now,
            ),
            ChatMessage(
                id=f"msg_{uuid.uuid4().hex}",
                chat_id=chat.id,
                role=ChatRole.ASSISTANT,
                content=draft.assistant_message.strip(),
                created_at=now,
            ),
        ]
        self.repository.add_messages(messages)
        return chat, messages

    def messages(self, chat_id: str) -> list[ChatMessage]:
        self.chats.get(chat_id)
        return self.repository.list_messages(chat_id)

    def send(self, chat_id: str, content: str, code: str | None = None, language: str | None = None) -> ChatMessage:
        chat = self.chats.get(chat_id)
        if chat.deleted_at:
            raise ValueError("deleted chat cannot receive messages")
        content = content.strip()
        if not 1 <= len(content) <= 100_000:
            raise ValueError("content must contain 1..100000 characters")
        attachment = None
        if code is not None and code.strip():
            if len(code) > CODE_ATTACHMENT_MAX_CHARS:
                raise ValueError(f"attached code must be at most {CODE_ATTACHMENT_MAX_CHARS} characters")
            language = (language or "code").strip()[:20] or "code"
            wait = self._code_review_wait(chat_id)
            if wait > 0:
                # Asking again right after a review: the AI gets no code and is told
                # to send the learner back to trying, so it cannot coach line by line.
                attachment = CodeAttachment(language, None, wait)
            else:
                attachment = CodeAttachment(language, code, 0)
                lines = code.count("\n") + 1
                # The visible marker records in the transcript that the AI read the
                # editor code, and lets the cooldown survive restarts.
                content = f"{content}\n\n{CODE_ATTACHMENT_MARKER} · {language} · {lines} dòng]"
        message = ChatMessage(
            id=f"msg_{uuid.uuid4().hex}",
            chat_id=chat_id,
            role=ChatRole.USER,
            content=content,
            created_at=datetime.now(UTC),
        )
        self.repository.add_messages([message])
        run_id = f"run_{uuid.uuid4().hex}"
        self.repository.add_run(run_id, chat_id, message.id)
        self.executor.submit(self._answer, run_id, chat_id, chat.owner_id, attachment)
        return message

    def _code_review_wait(self, chat_id: str) -> int:
        """Seconds until this chat may attach editor code again."""
        cooldown = int(os.environ.get("TESTGEN_CODE_REVIEW_COOLDOWN_SECONDS", CODE_REVIEW_COOLDOWN_SECONDS))
        last = None
        for item in self.repository.list_messages(chat_id):
            if item.role == ChatRole.USER and CODE_ATTACHMENT_MARKER in item.content:
                last = item.created_at
        if last is None:
            return 0
        if last.tzinfo is None:
            last = last.replace(tzinfo=UTC)
        elapsed = (datetime.now(UTC) - last).total_seconds()
        return max(0, int(cooldown - elapsed + 0.999))

    def _answer(self, run_id: str, chat_id: str, owner_id: str, attachment=None) -> None:
        if not self.repository.transition_run(run_id, "queued", "running"):
            return
        try:
            chat = self.repository.get(chat_id)
            messages = self.repository.list_messages(chat_id)[-20:]
            recent = self.repository.recent_owner_messages(owner_id, chat_id, 12)
            relevant = self.repository.relevant_owner_messages(
                owner_id,
                chat_id,
                messages[-1].content,
                8,
            )
            memory = list({item.id: item for item in [*relevant, *recent]}.values())
            prior_chats = self.chats.repository.list_recent(10, owner_id=owner_id)
            if self.responder is None:
                raise RuntimeError("chat responder is not configured")
            parts = []
            total_chars = 0
            if hasattr(self.responder, "stream_reply"):
                if attachment:
                    chunks = self.responder.stream_reply(
                        chat, messages, memory, prior_chats, learner_code=attachment
                    )
                else:
                    chunks = self.responder.stream_reply(chat, messages, memory, prior_chats)
            else:
                chunks = [self.responder.reply(chat, messages, memory, prior_chats)]
            for chunk in chunks:
                if not isinstance(chunk, str):
                    raise TypeError("AI reply chunks must be text")
                if not self.repository.append_run_delta(run_id, chunk):
                    return  # The user canceled this run.
                parts.append(chunk)
                total_chars += len(chunk)
                if total_chars > 200_000:
                    raise ValueError("AI reply exceeded the size limit")
            reply = "".join(parts).strip()
            if not reply:
                raise ValueError("AI returned an empty reply")
            self.repository.complete_run(
                run_id,
                ChatMessage(
                    id=f"msg_{uuid.uuid4().hex}",
                    chat_id=chat_id,
                    role=ChatRole.ASSISTANT,
                    content=reply,
                    created_at=datetime.now(UTC),
                ),
            )
        except Exception as error:
            LOG.exception("conversation run id=%s failed", run_id)
            self.repository.transition_run(run_id, "running", "failed", str(error)[:500])

    def runs(self, chat_id: str) -> list[dict]:
        self.chats.get(chat_id)
        return self.repository.list_runs(chat_id)

    def run(self, chat_id: str, run_id: str) -> dict:
        self.chats.get(chat_id)
        run = self.repository.get_run(run_id)
        if run is None or run["chat_id"] != chat_id:
            raise LookupError(run_id)
        return run

    def run_events(self, chat_id: str, run_id: str, after_id: int = 0) -> list[dict]:
        self.run(chat_id, run_id)
        return self.repository.list_run_events(run_id, after_id)

    def cancel(self, chat_id: str, run_id: str) -> dict:
        self.run(chat_id, run_id)  # raises when the run does not belong to the chat
        for state in ("queued", "running"):
            if self.repository.transition_run(run_id, state, "canceled"):
                break
        return self.run(chat_id, run_id)

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
