"""SQLite/WAL implementation of the Current Chat repository."""

from __future__ import annotations

import re
import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path

from testgen.model.entities import (
    TERMINAL_JOB_STATUSES,
    Chat,
    ChatMessage,
    ChatRole,
    ChatStatus,
    GenerationJob,
    GenerationJobStatus,
    ProblemVersion,
    ProgressEvent,
    ProgressEventType,
    Submission,
    SubmissionCaseResult,
    SubmissionStatus,
    SubmissionVerdict,
    TestSuite,
    TestSuiteStatus,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_migrations (
  version INTEGER PRIMARY KEY,
  applied_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS problem_versions (
  id TEXT PRIMARY KEY,
  problem_id TEXT NOT NULL,
  statement TEXT NOT NULL,
  statement_sha256 TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chats (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  status TEXT NOT NULL,
  problem_version_id TEXT NOT NULL REFERENCES problem_versions(id),
  generation_job_id TEXT,
  active_suite_id TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chats_updated_at ON chats(updated_at DESC);
CREATE TABLE IF NOT EXISTS chat_messages (
  id TEXT PRIMARY KEY,
  chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_runs (
  id TEXT PRIMARY KEY,
  chat_id TEXT NOT NULL REFERENCES chats(id),
  user_message_id TEXT NOT NULL REFERENCES chat_messages(id),
  status TEXT NOT NULL,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_runs_chat ON chat_runs(chat_id, created_at DESC);
CREATE TABLE IF NOT EXISTS chat_run_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL REFERENCES chat_runs(id) ON DELETE CASCADE,
  status TEXT NOT NULL,
  error TEXT,
  delta TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_run_events_run ON chat_run_events(run_id, id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_chat
  ON chat_messages(chat_id, created_at ASC);
CREATE TABLE IF NOT EXISTS generation_jobs (
  id TEXT PRIMARY KEY,
  chat_id TEXT REFERENCES chats(id),
  problem_version_id TEXT REFERENCES problem_versions(id),
  status TEXT NOT NULL,
  stage TEXT NOT NULL,
  completed_units INTEGER NOT NULL,
  total_units INTEGER NOT NULL,
  percent INTEGER NOT NULL CHECK(percent BETWEEN 0 AND 100),
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT,
  error TEXT
);
CREATE INDEX IF NOT EXISTS idx_generation_jobs_chat
  ON generation_jobs(chat_id, created_at DESC);
CREATE TABLE IF NOT EXISTS job_events (
  job_id TEXT NOT NULL REFERENCES generation_jobs(id) ON DELETE CASCADE,
  sequence INTEGER NOT NULL,
  event_type TEXT NOT NULL,
  stage TEXT NOT NULL,
  completed_units INTEGER NOT NULL,
  total_units INTEGER NOT NULL,
  percent INTEGER NOT NULL CHECK(percent BETWEEN 0 AND 100),
  message TEXT NOT NULL,
  timestamp TEXT NOT NULL,
  PRIMARY KEY(job_id, sequence)
);
CREATE TABLE IF NOT EXISTS test_suites (
  id TEXT PRIMARY KEY,
  problem_version_id TEXT NOT NULL REFERENCES problem_versions(id),
  generation_job_id TEXT NOT NULL UNIQUE REFERENCES generation_jobs(id),
  status TEXT NOT NULL,
  case_count INTEGER NOT NULL CHECK(case_count > 0),
  quality_label TEXT NOT NULL,
  suite_sha256 TEXT NOT NULL,
  artifact_path TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS submissions (
  id TEXT PRIMARY KEY,
  chat_id TEXT NOT NULL REFERENCES chats(id),
  suite_id TEXT NOT NULL REFERENCES test_suites(id),
  language TEXT NOT NULL,
  source_path TEXT NOT NULL,
  source_sha256 TEXT NOT NULL,
  status TEXT NOT NULL,
  verdict TEXT,
  passed_cases INTEGER NOT NULL,
  total_cases INTEGER NOT NULL,
  error TEXT,
  created_at TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT
);
CREATE TABLE IF NOT EXISTS submission_results (
  submission_id TEXT NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
  ordinal INTEGER NOT NULL,
  verdict TEXT NOT NULL,
  PRIMARY KEY(submission_id, ordinal)
);
DROP INDEX IF EXISTS idx_problem_version_identity;
"""


class SqliteChatRepository:
    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._migration_lock = threading.Lock()
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA journal_mode = WAL")
        return connection

    def _migrate(self) -> None:
        with self._migration_lock, closing(self._connect()) as connection, connection:
            connection.executescript(SCHEMA)
            columns = {row[1] for row in connection.execute("PRAGMA table_info(chats)")}
            for name, definition in (
                ("owner_id", "TEXT NOT NULL DEFAULT 'legacy'"),
                ("archived_at", "TEXT"),
                ("deleted_at", "TEXT"),
            ):
                if name not in columns:
                    connection.execute(f"ALTER TABLE chats ADD COLUMN {name} {definition}")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_chats_owner ON chats(owner_id, updated_at DESC)")
            version_columns = {row[1] for row in connection.execute("PRAGMA table_info(problem_versions)")}
            if "chat_id" not in version_columns:
                connection.execute("ALTER TABLE problem_versions ADD COLUMN chat_id TEXT")
            connection.execute("""UPDATE problem_versions SET chat_id = (
                SELECT id FROM chats WHERE chats.problem_version_id = problem_versions.id
            ) WHERE chat_id IS NULL""")
            event_columns = {row[1] for row in connection.execute("PRAGMA table_info(chat_run_events)")}
            if "delta" not in event_columns:
                connection.execute("ALTER TABLE chat_run_events ADD COLUMN delta TEXT")
            interrupted = connection.execute(
                "SELECT id FROM chat_runs WHERE status IN ('queued', 'running')"
            ).fetchall()
            if interrupted:
                interrupted_at = datetime.now().astimezone().isoformat()
                connection.execute(
                    """UPDATE chat_runs SET status = 'failed',
                    error = 'Chat response interrupted by API restart', updated_at = ?
                    WHERE status IN ('queued', 'running')""",
                    (interrupted_at,),
                )
                connection.executemany(
                    """INSERT INTO chat_run_events(run_id, status, error, created_at)
                    VALUES(?, 'failed', 'Chat response interrupted by API restart', ?)""",
                    [(row["id"], interrupted_at) for row in interrupted],
                )
            connection.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES(1, ?)",
                (datetime.now().astimezone().isoformat(),),
            )
            connection.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES(2, ?)",
                (datetime.now().astimezone().isoformat(),),
            )
            connection.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES(3, ?)",
                (datetime.now().astimezone().isoformat(),),
            )
            connection.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES(4, ?)",
                (datetime.now().astimezone().isoformat(),),
            )
            connection.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES(5, ?)",
                (datetime.now().astimezone().isoformat(),),
            )

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Chat:
        version = ProblemVersion(
            id=row["problem_version_id"],
            problem_id=row["problem_id"],
            statement=row["statement"],
            statement_sha256=row["statement_sha256"],
            created_at=datetime.fromisoformat(row["problem_created_at"]),
        )
        return Chat(
            id=row["id"],
            title=row["title"],
            status=ChatStatus(row["status"]),
            problem_version=version,
            generation_job_id=row["generation_job_id"],
            active_suite_id=row["active_suite_id"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            owner_id=row["owner_id"],
            archived_at=datetime.fromisoformat(row["archived_at"]) if row["archived_at"] else None,
            deleted_at=datetime.fromisoformat(row["deleted_at"]) if row["deleted_at"] else None,
        )

    @staticmethod
    def _select_sql(where: str = "") -> str:
        return f"""
        SELECT c.*, p.problem_id, p.statement, p.statement_sha256,
               p.created_at AS problem_created_at
        FROM chats c JOIN problem_versions p ON p.id = c.problem_version_id
        {where}
        """

    def add(self, chat: Chat) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """INSERT INTO problem_versions
                (id, problem_id, statement, statement_sha256, created_at, chat_id)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    chat.problem_version.id,
                    chat.problem_version.problem_id,
                    chat.problem_version.statement,
                    chat.problem_version.statement_sha256,
                    chat.problem_version.created_at.isoformat(),
                    chat.id,
                ),
            )
            connection.execute(
                """INSERT INTO chats
                (id, title, status, problem_version_id, generation_job_id,
                 active_suite_id, created_at, updated_at, owner_id, archived_at, deleted_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    chat.id,
                    chat.title,
                    chat.status.value,
                    chat.problem_version.id,
                    chat.generation_job_id,
                    chat.active_suite_id,
                    chat.created_at.isoformat(),
                    chat.updated_at.isoformat(),
                    chat.owner_id,
                    chat.archived_at.isoformat() if chat.archived_at else None,
                    chat.deleted_at.isoformat() if chat.deleted_at else None,
                ),
            )

    def get(self, chat_id: str) -> Chat | None:
        with closing(self._connect()) as connection:
            row = connection.execute(self._select_sql("WHERE c.id = ?"), (chat_id,)).fetchone()
        return self._from_row(row) if row else None

    def list_recent(
        self, limit: int, *, owner_id: str = "legacy", archived: bool = False, deleted: bool = False
    ) -> list[Chat]:
        visibility = (
            "c.deleted_at IS NOT NULL" if deleted else "c.deleted_at IS NULL AND (c.archived_at IS NOT NULL) = ?"
        )
        parameters = (owner_id, limit) if deleted else (owner_id, int(archived), limit)
        with closing(self._connect()) as connection:
            rows = connection.execute(
                self._select_sql(f"""WHERE c.owner_id = ? AND {visibility}
                ORDER BY c.updated_at DESC LIMIT ?"""),
                parameters,
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def list_all_for_admin(self, limit: int = 500, offset: int = 0) -> list[Chat]:
        """Read-only inventory across owners, including archived and soft-deleted chats."""
        with closing(self._connect()) as connection:
            rows = connection.execute(
                self._select_sql("ORDER BY c.updated_at DESC LIMIT ? OFFSET ?"),
                (limit, offset),
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def replace(self, chat: Chat) -> None:
        with closing(self._connect()) as connection, connection:
            result = connection.execute(
                """UPDATE chats SET title = ?, status = ?, generation_job_id = ?,
                active_suite_id = ?, updated_at = ?, owner_id = ?, archived_at = ?,
                deleted_at = ?, problem_version_id = ? WHERE id = ?""",
                (
                    chat.title,
                    chat.status.value,
                    chat.generation_job_id,
                    chat.active_suite_id,
                    chat.updated_at.isoformat(),
                    chat.owner_id,
                    chat.archived_at.isoformat() if chat.archived_at else None,
                    chat.deleted_at.isoformat() if chat.deleted_at else None,
                    chat.problem_version.id,
                    chat.id,
                ),
            )
            if result.rowcount != 1:
                raise KeyError(chat.id)

    def add_problem_version(self, version: ProblemVersion, chat_id: str) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """INSERT INTO problem_versions
                (id, problem_id, statement, statement_sha256, created_at, chat_id)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    version.id,
                    version.problem_id,
                    version.statement,
                    version.statement_sha256,
                    version.created_at.isoformat(),
                    chat_id,
                ),
            )

    def list_problem_versions(self, chat_id: str) -> list[ProblemVersion]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                """SELECT * FROM problem_versions WHERE chat_id = ?
                ORDER BY created_at DESC""",
                (chat_id,),
            ).fetchall()
        return [
            ProblemVersion(
                id=row["id"],
                problem_id=row["problem_id"],
                statement=row["statement"],
                statement_sha256=row["statement_sha256"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]

    def add_messages(self, messages: list[ChatMessage]) -> None:
        if not messages:
            return
        with closing(self._connect()) as connection, connection:
            connection.executemany(
                """INSERT INTO chat_messages(id, chat_id, role, content, created_at)
                VALUES (?, ?, ?, ?, ?)""",
                [
                    (
                        message.id,
                        message.chat_id,
                        message.role.value,
                        message.content,
                        message.created_at.isoformat(),
                    )
                    for message in messages
                ],
            )

    def list_messages(self, chat_id: str) -> list[ChatMessage]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                """SELECT * FROM chat_messages WHERE chat_id = ?
                ORDER BY created_at ASC, rowid ASC""",
                (chat_id,),
            ).fetchall()
        return [
            ChatMessage(
                id=row["id"],
                chat_id=row["chat_id"],
                role=ChatRole(row["role"]),
                content=row["content"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]

    def recent_owner_messages(self, owner_id: str, exclude_chat_id: str, limit: int = 20) -> list[ChatMessage]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                """SELECT m.* FROM chat_messages m JOIN chats c ON c.id = m.chat_id
                WHERE c.owner_id = ? AND c.id != ? AND c.deleted_at IS NULL
                ORDER BY m.created_at DESC, m.rowid DESC LIMIT ?""",
                (owner_id, exclude_chat_id, limit),
            ).fetchall()
        return [
            ChatMessage(
                id=row["id"],
                chat_id=row["chat_id"],
                role=ChatRole(row["role"]),
                content=row["content"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in reversed(rows)
        ]

    def relevant_owner_messages(
        self, owner_id: str, exclude_chat_id: str, query: str, limit: int = 8
    ) -> list[ChatMessage]:
        terms = list(dict.fromkeys(term.casefold() for term in re.findall(r"\w{4,}", query)))[:8]
        if not terms:
            return []
        # Search persisted account history beyond the short recent window.
        conditions = " OR ".join("LOWER(m.content) LIKE ?" for _ in terms)
        with closing(self._connect()) as connection:
            rows = connection.execute(
                f"""SELECT m.* FROM chat_messages m JOIN chats c ON c.id = m.chat_id
                WHERE c.owner_id = ? AND c.id != ? AND c.deleted_at IS NULL
                  AND m.role = 'user' AND ({conditions})
                ORDER BY m.created_at DESC, m.rowid DESC LIMIT ?""",
                (owner_id, exclude_chat_id, *(f"%{term}%" for term in terms), limit),
            ).fetchall()
        return [
            ChatMessage(
                id=row["id"],
                chat_id=row["chat_id"],
                role=ChatRole(row["role"]),
                content=row["content"],
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in reversed(rows)
        ]

    def add_run(self, run_id: str, chat_id: str, message_id: str) -> None:
        now = datetime.now().astimezone().isoformat()
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """INSERT INTO chat_runs(id, chat_id, user_message_id, status,
                created_at, updated_at) VALUES(?, ?, ?, 'queued', ?, ?)""",
                (run_id, chat_id, message_id, now, now),
            )
            connection.execute(
                "INSERT INTO chat_run_events(run_id, status, created_at) VALUES(?, 'queued', ?)",
                (run_id, now),
            )

    def get_run(self, run_id: str) -> dict | None:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT * FROM chat_runs WHERE id = ?", (run_id,)).fetchone()
        return dict(row) if row else None

    def list_runs(self, chat_id: str) -> list[dict]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT * FROM chat_runs WHERE chat_id = ? ORDER BY created_at DESC", (chat_id,)
            ).fetchall()
        return [dict(row) for row in rows]

    def list_run_events(self, run_id: str, after_id: int = 0) -> list[dict]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                """SELECT * FROM chat_run_events WHERE run_id = ? AND id > ?
                ORDER BY id""",
                (run_id, after_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def append_run_delta(self, run_id: str, delta: str) -> bool:
        if not delta:
            return True
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            active = connection.execute(
                "SELECT 1 FROM chat_runs WHERE id = ? AND status = 'running'",
                (run_id,),
            ).fetchone()
            if active is None:
                return False
            connection.execute(
                """INSERT INTO chat_run_events(run_id, status, delta, created_at)
                VALUES(?, 'delta', ?, ?)""",
                (run_id, delta, datetime.now().astimezone().isoformat()),
            )
        return True

    def transition_run(self, run_id: str, from_status: str, to_status: str, error: str | None = None) -> bool:
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            now = datetime.now().astimezone().isoformat()
            result = connection.execute(
                """UPDATE chat_runs SET status = ?, error = ?, updated_at = ?
                WHERE id = ? AND status = ?""",
                (to_status, error, now, run_id, from_status),
            )
            if result.rowcount == 1:
                connection.execute(
                    """INSERT INTO chat_run_events(run_id, status, error, created_at)
                    VALUES(?, ?, ?, ?)""",
                    (run_id, to_status, error, now),
                )
        return result.rowcount == 1

    def complete_run(self, run_id: str, message: ChatMessage) -> bool:
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            result = connection.execute(
                """UPDATE chat_runs SET status = 'succeeded', updated_at = ?
                WHERE id = ? AND status = 'running'""",
                (message.created_at.isoformat(), run_id),
            )
            if result.rowcount != 1:
                return False
            connection.execute(
                """INSERT INTO chat_messages(id, chat_id, role, content, created_at)
                VALUES (?, ?, ?, ?, ?)""",
                (message.id, message.chat_id, message.role.value, message.content, message.created_at.isoformat()),
            )
            connection.execute(
                """INSERT INTO chat_run_events(run_id, status, created_at)
                VALUES(?, 'succeeded', ?)""",
                (run_id, message.created_at.isoformat()),
            )
        return True

    @staticmethod
    def _job_from_row(row: sqlite3.Row) -> GenerationJob:
        return GenerationJob(
            id=row["id"],
            chat_id=row["chat_id"],
            problem_version_id=row["problem_version_id"],
            status=GenerationJobStatus(row["status"]),
            stage=row["stage"],
            completed_units=row["completed_units"],
            total_units=row["total_units"],
            percent=row["percent"],
            created_at=datetime.fromisoformat(row["created_at"]),
            started_at=(datetime.fromisoformat(row["started_at"]) if row["started_at"] else None),
            finished_at=(datetime.fromisoformat(row["finished_at"]) if row["finished_at"] else None),
            error=row["error"],
        )

    @staticmethod
    def _event_from_row(row: sqlite3.Row) -> ProgressEvent:
        return ProgressEvent(
            job_id=row["job_id"],
            sequence=row["sequence"],
            type=ProgressEventType(row["event_type"]),
            stage=row["stage"],
            completed_units=row["completed_units"],
            total_units=row["total_units"],
            percent=row["percent"],
            message=row["message"],
            timestamp=datetime.fromisoformat(row["timestamp"]),
        )

    def add_job(self, job: GenerationJob, event: ProgressEvent) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """INSERT INTO generation_jobs
                (id, chat_id, problem_version_id, status, stage, completed_units,
                 total_units, percent, created_at, started_at, finished_at, error)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    job.id,
                    job.chat_id,
                    job.problem_version_id,
                    job.status.value,
                    job.stage,
                    job.completed_units,
                    job.total_units,
                    job.percent,
                    job.created_at.isoformat(),
                    None,
                    None,
                    job.error,
                ),
            )
            self._insert_event(connection, event)

    def get_job(self, job_id: str) -> GenerationJob | None:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT * FROM generation_jobs WHERE id = ?", (job_id,)).fetchone()
        return self._job_from_row(row) if row else None

    @staticmethod
    def _insert_event(connection: sqlite3.Connection, event: ProgressEvent) -> None:
        connection.execute(
            """INSERT INTO job_events
            (job_id, sequence, event_type, stage, completed_units, total_units,
             percent, message, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                event.job_id,
                event.sequence,
                event.type.value,
                event.stage,
                event.completed_units,
                event.total_units,
                event.percent,
                event.message,
                event.timestamp.isoformat(),
            ),
        )

    def record_transition(
        self,
        job_id: str,
        *,
        event_type: ProgressEventType,
        stage: str,
        completed_units: int,
        total_units: int,
        percent: int,
        message: str,
        status: str | None = None,
        error: str | None = None,
        chat_status: str | None = None,
    ) -> ProgressEvent | None:
        now = datetime.now().astimezone()
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM generation_jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                raise KeyError(job_id)
            current = self._job_from_row(row)
            if current.status in TERMINAL_JOB_STATUSES:
                return None
            next_status = GenerationJobStatus(status or current.status.value)
            bounded_total = max(1, total_units)
            bounded_completed = min(max(0, completed_units), bounded_total)
            monotonic_percent = max(current.percent, min(100, max(0, percent)))
            sequence = connection.execute(
                "SELECT COALESCE(MAX(sequence), 0) + 1 FROM job_events WHERE job_id = ?",
                (job_id,),
            ).fetchone()[0]
            event = ProgressEvent(
                job_id=job_id,
                sequence=sequence,
                type=event_type,
                stage=stage,
                completed_units=bounded_completed,
                total_units=bounded_total,
                percent=monotonic_percent,
                message=message,
                timestamp=now,
            )
            started_at = row["started_at"]
            if next_status == GenerationJobStatus.RUNNING and not started_at:
                started_at = now.isoformat()
            finished_at = row["finished_at"]
            if next_status in TERMINAL_JOB_STATUSES:
                finished_at = now.isoformat()
            connection.execute(
                """UPDATE generation_jobs SET status = ?, stage = ?,
                completed_units = ?, total_units = ?, percent = ?, started_at = ?,
                finished_at = ?, error = ? WHERE id = ?""",
                (
                    next_status.value,
                    stage,
                    bounded_completed,
                    bounded_total,
                    monotonic_percent,
                    started_at,
                    finished_at,
                    error,
                    job_id,
                ),
            )
            if chat_status is not None and row["chat_id"]:
                ChatStatus(chat_status)
                connection.execute(
                    """UPDATE chats SET status = ?, updated_at = ?
                    WHERE id = ? AND generation_job_id = ?
                    AND status NOT IN ('ready', 'degraded_ready')""",
                    (chat_status, now.isoformat(), row["chat_id"], job_id),
                )
            if next_status in TERMINAL_JOB_STATUSES and row["chat_id"]:
                active = connection.execute(
                    "SELECT 1 FROM chats WHERE id = ? AND generation_job_id = ?",
                    (row["chat_id"], job_id),
                ).fetchone()
                if active:
                    notice = {
                        GenerationJobStatus.SUCCEEDED: "Testcase đã hoàn thành. Bạn có thể tiếp tục hỏi hoặc nộp bài.",
                        GenerationJobStatus.FAILED: "Sinh testcase thất bại. Bạn vẫn có thể tiếp tục trò chuyện và thử tạo lại.",
                        GenerationJobStatus.CANCELED: "Đã dừng sinh testcase. Cuộc trò chuyện vẫn tiếp tục.",
                    }[next_status]
                    connection.execute(
                        """INSERT INTO chat_messages(id, chat_id, role, content, created_at)
                        VALUES (?, ?, 'assistant', ?, ?)""",
                        (f"msg_{uuid.uuid4().hex}", row["chat_id"], notice, now.isoformat()),
                    )
            self._insert_event(connection, event)
        return event

    def list_events(self, job_id: str, after_sequence: int = 0) -> list[ProgressEvent]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                """SELECT * FROM job_events WHERE job_id = ? AND sequence > ?
                ORDER BY sequence ASC""",
                (job_id, after_sequence),
            ).fetchall()
        return [self._event_from_row(row) for row in rows]

    @staticmethod
    def _suite_from_row(row: sqlite3.Row) -> TestSuite:
        return TestSuite(
            id=row["id"],
            problem_version_id=row["problem_version_id"],
            generation_job_id=row["generation_job_id"],
            status=TestSuiteStatus(row["status"]),
            case_count=row["case_count"],
            quality_label=row["quality_label"],
            suite_sha256=row["suite_sha256"],
            artifact_path=row["artifact_path"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    def publish_suite(self, chat_id: str, suite: TestSuite) -> None:
        """Atomically publish a suite and switch the Current Chat readiness."""
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            chat = connection.execute("SELECT problem_version_id FROM chats WHERE id = ?", (chat_id,)).fetchone()
            if chat is None:
                raise KeyError(chat_id)
            if chat["problem_version_id"] != suite.problem_version_id:
                raise ValueError("suite problem version does not match chat")
            connection.execute(
                """INSERT INTO test_suites
                (id, problem_version_id, generation_job_id, status, case_count,
                 quality_label, suite_sha256, artifact_path, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    suite.id,
                    suite.problem_version_id,
                    suite.generation_job_id,
                    suite.status.value,
                    suite.case_count,
                    suite.quality_label,
                    suite.suite_sha256,
                    suite.artifact_path,
                    suite.created_at.isoformat(),
                ),
            )
            connection.execute(
                """UPDATE chats SET status = ?, active_suite_id = ?, updated_at = ?
                WHERE id = ?""",
                (
                    suite.status.value,
                    suite.id,
                    suite.created_at.isoformat(),
                    chat_id,
                ),
            )

    def get_suite(self, suite_id: str) -> TestSuite | None:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT * FROM test_suites WHERE id = ?", (suite_id,)).fetchone()
        return self._suite_from_row(row) if row else None

    def get_chat_suite(self, chat_id: str) -> TestSuite | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                """SELECT s.* FROM chats c
                JOIN test_suites s ON s.id = c.active_suite_id
                WHERE c.id = ?""",
                (chat_id,),
            ).fetchone()
        return self._suite_from_row(row) if row else None

    @staticmethod
    def _submission_from_row(
        row: sqlite3.Row,
        results: list[sqlite3.Row],
    ) -> Submission:
        return Submission(
            id=row["id"],
            chat_id=row["chat_id"],
            suite_id=row["suite_id"],
            language=row["language"],
            source_path=row["source_path"],
            source_sha256=row["source_sha256"],
            status=SubmissionStatus(row["status"]),
            verdict=SubmissionVerdict(row["verdict"]) if row["verdict"] else None,
            passed_cases=row["passed_cases"],
            total_cases=row["total_cases"],
            error=row["error"],
            created_at=datetime.fromisoformat(row["created_at"]),
            started_at=(datetime.fromisoformat(row["started_at"]) if row["started_at"] else None),
            finished_at=(datetime.fromisoformat(row["finished_at"]) if row["finished_at"] else None),
            results=tuple(
                SubmissionCaseResult(
                    ordinal=result["ordinal"],
                    verdict=SubmissionVerdict(result["verdict"]),
                )
                for result in results
            ),
        )

    def add_submission(self, submission: Submission) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """INSERT INTO submissions
                (id, chat_id, suite_id, language, source_path, source_sha256,
                 status, verdict, passed_cases, total_cases, error, created_at,
                 started_at, finished_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    submission.id,
                    submission.chat_id,
                    submission.suite_id,
                    submission.language,
                    submission.source_path,
                    submission.source_sha256,
                    submission.status.value,
                    submission.verdict.value if submission.verdict else None,
                    submission.passed_cases,
                    submission.total_cases,
                    submission.error,
                    submission.created_at.isoformat(),
                    submission.started_at.isoformat() if submission.started_at else None,
                    submission.finished_at.isoformat() if submission.finished_at else None,
                ),
            )

    def replace_submission(self, submission: Submission) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            result = connection.execute(
                """UPDATE submissions SET status = ?, verdict = ?, passed_cases = ?,
                total_cases = ?, error = ?, started_at = ?, finished_at = ?
                WHERE id = ?""",
                (
                    submission.status.value,
                    submission.verdict.value if submission.verdict else None,
                    submission.passed_cases,
                    submission.total_cases,
                    submission.error,
                    submission.started_at.isoformat() if submission.started_at else None,
                    submission.finished_at.isoformat() if submission.finished_at else None,
                    submission.id,
                ),
            )
            if result.rowcount != 1:
                raise KeyError(submission.id)
            connection.execute(
                "DELETE FROM submission_results WHERE submission_id = ?",
                (submission.id,),
            )
            connection.executemany(
                """INSERT INTO submission_results(submission_id, ordinal, verdict)
                VALUES (?, ?, ?)""",
                [(submission.id, item.ordinal, item.verdict.value) for item in submission.results],
            )

    def get_submission(self, submission_id: str) -> Submission | None:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
            if row is None:
                return None
            results = connection.execute(
                """SELECT * FROM submission_results WHERE submission_id = ?
                ORDER BY ordinal""",
                (submission_id,),
            ).fetchall()
        return self._submission_from_row(row, results)
