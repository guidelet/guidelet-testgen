"""Persistent, idempotent operations for the public online judge."""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

LOG = logging.getLogger("uvicorn.error")
TERMINAL = {"completed", "failed", "canceled"}


class IdempotencyConflict(Exception):
    """An existing key was used with a different canonical request."""


class JudgeCanceled(Exception):
    """The current operation was canceled between judge phases."""


class JudgeOperationManager:
    def __init__(self, database: Path, service, *, retention_seconds: int = 7 * 86400, workers: int = 1):
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.service = service
        self.retention_seconds = retention_seconds
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._init_database()
        # Each worker claims one queued operation under the lock; Docker runs are independent.
        self._threads = [
            threading.Thread(target=self._work, name=f"judge-operations-{index}", daemon=True)
            for index in range(max(1, workers))
        ]
        for thread in self._threads:
            thread.start()
        self._wake.set()

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.database, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=30000")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _init_database(self):
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS judge_operations (
                id TEXT PRIMARY KEY,
                idempotency_key TEXT UNIQUE,
                request_hash TEXT NOT NULL,
                request_json TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at REAL NOT NULL,
                started_at REAL,
                finished_at REAL,
                cancel_requested INTEGER NOT NULL DEFAULT 0,
                result_json TEXT,
                error TEXT,
                progress_json TEXT NOT NULL DEFAULT '[]'
            )""")
            columns = {row["name"] for row in db.execute("PRAGMA table_info(judge_operations)")}
            if "progress_json" not in columns:
                db.execute("ALTER TABLE judge_operations ADD COLUMN progress_json TEXT NOT NULL DEFAULT '[]'")
            # A process crash can interrupt a Docker execution. Retry it under the
            # same operation ID; clients must never create a second operation.
            db.execute(
                "UPDATE judge_operations SET status='queued', started_at=NULL, progress_json='[]' "
                "WHERE status='running' AND cancel_requested=0"
            )
            db.execute(
                "UPDATE judge_operations SET status='canceled', finished_at=? "
                "WHERE status='running' AND cancel_requested=1",
                (time.time(),),
            )

    @staticmethod
    def canonicalize(request: dict) -> tuple[str, str]:
        raw = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return raw, hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def submit(self, request: dict, key: str | None = None) -> dict:
        raw, digest = self.canonicalize(request)
        now = time.time()
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "DELETE FROM judge_operations WHERE status IN ('completed','failed','canceled') AND finished_at < ?",
                (now - self.retention_seconds,),
            )
            if key:
                existing = db.execute("SELECT * FROM judge_operations WHERE idempotency_key=?", (key,)).fetchone()
                if existing:
                    if existing["request_hash"] != digest:
                        raise IdempotencyConflict()
                    return self._public(existing)
            operation_id = uuid4().hex
            db.execute(
                """INSERT INTO judge_operations
                (id,idempotency_key,request_hash,request_json,status,created_at)
                VALUES (?,?,?,?,?,?)""",
                (operation_id, key, digest, raw, "queued", now),
            )
            row = db.execute("SELECT * FROM judge_operations WHERE id=?", (operation_id,)).fetchone()
        LOG.info("judge_operation id=%s status=queued request_hash=%s", operation_id, digest)
        self._wake.set()
        return self._public(row)

    def get(self, operation_id: str) -> dict:
        with self._connect() as db:
            row = db.execute("SELECT * FROM judge_operations WHERE id=?", (operation_id,)).fetchone()
        if row is None:
            raise KeyError(operation_id)
        return self._public(row)

    def cancel(self, operation_id: str) -> dict:
        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM judge_operations WHERE id=?", (operation_id,)).fetchone()
            if row is None:
                raise KeyError(operation_id)
            if row["status"] not in TERMINAL:
                if row["status"] == "queued":
                    db.execute(
                        "UPDATE judge_operations SET status='canceled', cancel_requested=1, finished_at=? WHERE id=?",
                        (time.time(), operation_id),
                    )
                else:
                    db.execute("UPDATE judge_operations SET cancel_requested=1 WHERE id=?", (operation_id,))
            row = db.execute("SELECT * FROM judge_operations WHERE id=?", (operation_id,)).fetchone()
        LOG.info(
            "judge_operation id=%s cancel_requested=%s status=%s", operation_id, row["cancel_requested"], row["status"]
        )
        return self._public(row)

    def _is_canceled(self, operation_id: str) -> bool:
        with self._connect() as db:
            row = db.execute("SELECT cancel_requested FROM judge_operations WHERE id=?", (operation_id,)).fetchone()
        return row is None or bool(row["cancel_requested"])

    def _record_progress(self, operation_id: str, event: dict) -> None:
        """Append one compile/case event (no program output) for pollers."""
        LOG.info(
            "judge_operation id=%s phase=%s elapsed_ms=%s verdict=%s memory_kb=%s case_id=%s",
            operation_id,
            event.get("phase"),
            event.get("elapsed_ms"),
            event.get("verdict"),
            event.get("memory_kb"),
            event.get("case_id"),
        )
        public = {key: event.get(key) for key in ("phase", "case_id", "verdict", "elapsed_ms", "memory_kb")}
        with self._lock, self._connect() as db:
            row = db.execute("SELECT progress_json FROM judge_operations WHERE id=?", (operation_id,)).fetchone()
            if row is None:
                return
            events = json.loads(row["progress_json"] or "[]")
            events.append(public)
            db.execute("UPDATE judge_operations SET progress_json=? WHERE id=?", (json.dumps(events), operation_id))

    def _work(self):
        while not self._stop.is_set():
            with self._lock, self._connect() as db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute(
                    "SELECT * FROM judge_operations WHERE status='queued' ORDER BY created_at, id LIMIT 1"
                ).fetchone()
                if row:
                    db.execute(
                        "UPDATE judge_operations SET status='running', started_at=? WHERE id=?",
                        (time.time(), row["id"]),
                    )
            if row is None:
                self._wake.wait(1)
                self._wake.clear()
                continue
            operation_id = row["id"]
            LOG.info("judge_operation id=%s status=running request_hash=%s", operation_id, row["request_hash"])
            try:
                request = json.loads(row["request_json"])
                if self._is_canceled(operation_id):
                    raise JudgeCanceled()
                result = self.service.judge(
                    request,
                    should_cancel=lambda operation_id=operation_id: self._is_canceled(operation_id),
                    progress=lambda event, operation_id=operation_id: self._record_progress(operation_id, event),
                )
                if self._is_canceled(operation_id):
                    raise JudgeCanceled()
                status, result_json, error = "completed", json.dumps(result), None
            except JudgeCanceled:
                status, result_json, error = "canceled", None, None
            except Exception as exc:
                LOG.exception("judge_operation id=%s failed", operation_id)
                status, result_json, error = "failed", None, f"judge infrastructure unavailable ({type(exc).__name__})"
            with self._lock, self._connect() as db:
                db.execute(
                    "UPDATE judge_operations SET status=?, result_json=?, error=?, finished_at=? WHERE id=?",
                    (status, result_json, error, time.time(), operation_id),
                )
            LOG.info("judge_operation id=%s status=%s", operation_id, status)

    @staticmethod
    def _public(row: sqlite3.Row) -> dict:
        return {
            "operation_id": row["id"],
            "request_hash": row["request_hash"],
            "status": row["status"],
            "created_at": row["created_at"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "cancel_requested": bool(row["cancel_requested"]),
            "result": json.loads(row["result_json"]) if row["result_json"] else None,
            "error": row["error"],
            "progress": json.loads(row["progress_json"] or "[]"),
        }

    def shutdown(self, timeout: float = 5.0):
        self._stop.set()
        self._wake.set()
        # Join so callers may delete the database directory afterwards (Windows locks open files).
        deadline = time.monotonic() + timeout
        for thread in self._threads:
            if thread.is_alive() and thread is not threading.current_thread():
                thread.join(max(0.0, deadline - time.monotonic()))
